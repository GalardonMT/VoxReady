"""Idempotent UK GDPR video retention purge job for Azure SQL and Azure Blob Storage.

Purges expired or ``metrics_only`` session video blobs under ``recordings/``
and (for resolved or overdue QA cases) sealed evidence blobs under
``labeling-evidence/``, without touching ``microlessons/``, ``reports/``,
transcripts, or aggregate evaluation metrics.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import os
from typing import Optional

import retention_store
import sql_ids

logger = logging.getLogger("voxready.retention_job")

TERMINAL_PURGEABLE_STATUSES = ("completed", "failed", "cancelled")
DEFAULT_BATCH_SIZE = 50
MAX_BATCH_SIZE = 500
DEFAULT_LABELING_EVIDENCE_MAX_DAYS = 90
APPLOCK_RESOURCE = "voxready-retention-job-v1"
ALLOWED_RECORDING_PREFIX = "recordings/"
ALLOWED_EVIDENCE_PREFIX = "labeling-evidence/"
ALLOWED_BASELINE_PREFIX = "baselines/"
DEFAULT_BASELINE_ORPHAN_MAX_MINUTES = 60
FORBIDDEN_PREFIXES = ("microlessons/",)

RETENTION_AUDIT_EVENTS = (
    "retention_job_completed",
    "retention_media_purged",
    "retention_evidence_purged",
)


def get_labeling_evidence_max_days(override: Optional[int] = None) -> int:
    if override is not None:
        return max(1, min(3650, int(override)))
    raw = os.getenv("LABELING_EVIDENCE_MAX_DAYS", str(DEFAULT_LABELING_EVIDENCE_MAX_DAYS))
    try:
        parsed = int(str(raw).strip())
    except ValueError:
        return DEFAULT_LABELING_EVIDENCE_MAX_DAYS
    return max(1, min(3650, parsed))


def _clamp_batch_size(batch_size: int) -> int:
    try:
        parsed = int(batch_size)
    except (TypeError, ValueError):
        return DEFAULT_BATCH_SIZE
    return max(1, min(MAX_BATCH_SIZE, parsed))


def _is_safe_blob_path(blob_path: str, *, required_prefix: str) -> bool:
    cleaned = str(blob_path or "").strip()
    if not cleaned or ".." in cleaned or "\\" in cleaned or cleaned.startswith("/"):
        return False
    lower = cleaned.lower()
    if any(lower.startswith(forbidden) for forbidden in FORBIDDEN_PREFIXES):
        return False
    return lower.startswith(required_prefix) and len(cleaned) > len(required_prefix)


def _candidate_session_blob_paths(
    *,
    internal_session_id: str,
    external_session_id: Optional[str],
    recording_blob_path: Optional[str],
) -> list[str]:
    paths: list[str] = []
    for raw_id in (
        sql_ids.canonical_identifier(external_session_id),
        sql_ids.canonical_identifier(internal_session_id),
    ):
        if raw_id:
            candidate = f"recordings/{raw_id}.webm"
            if candidate not in paths:
                paths.append(candidate)
    if recording_blob_path:
        cleaned = str(recording_blob_path).strip()
        if _is_safe_blob_path(cleaned, required_prefix=ALLOWED_RECORDING_PREFIX) and cleaned not in paths:
            paths.append(cleaned)
    return [p for p in paths if _is_safe_blob_path(p, required_prefix=ALLOWED_RECORDING_PREFIX)]


def _is_blob_not_found(exc: Exception) -> bool:
    name = exc.__class__.__name__
    if name in {"ResourceNotFoundError", "BlobNotFound"}:
        return True
    status = getattr(exc, "status_code", None)
    return status == 404


def _delete_blob_idempotent(
    container_client,
    blob_path: str,
    *,
    required_prefix: str,
    version_id: Optional[str] = None,
) -> str:
    """Delete a blob safely; returns 'deleted' or 'missing'."""
    if not _is_safe_blob_path(blob_path, required_prefix=required_prefix):
        raise ValueError(f"Ruta de blob rechazada por política de seguridad: {blob_path!r}")

    blob_client = container_client.get_blob_client(blob_path)
    deleted_any = False

    if version_id:
        try:
            blob_client.delete_blob(version_id=str(version_id))
            deleted_any = True
        except Exception as exc:
            if not _is_blob_not_found(exc):
                raise

    try:
        blob_client.delete_blob()
        deleted_any = True
    except Exception as exc:
        if not _is_blob_not_found(exc):
            raise

    return "deleted" if deleted_any else "missing"


def _acquire_job_lock(cursor) -> bool:
    cursor.execute(
        """DECLARE @res INT;
           EXEC @res = sys.sp_getapplock
               @Resource = ?,
               @LockMode = 'Exclusive',
               @LockOwner = 'Session',
               @LockTimeout = 0;
           SELECT @res;""",
        APPLOCK_RESOURCE,
    )
    row = cursor.fetchone()
    if not row or row[0] is None:
        return False
    return int(row[0]) >= 0


def _release_job_lock(cursor) -> None:
    try:
        cursor.execute(
            """EXEC sys.sp_releaseapplock
                   @Resource = ?,
                   @LockOwner = 'Session';""",
            APPLOCK_RESOURCE,
        )
    except Exception:
        logger.debug("Aviso liberando sp_releaseapplock de retención.", exc_info=True)


def _record_audit_event(
    cursor,
    *,
    client_id: Optional[str],
    actor_user_id: Optional[str],
    event_type: str,
    entity_type: str,
    entity_id: Optional[str],
    detail: dict,
) -> None:
    cursor.execute(
        """INSERT INTO dbo.audit_event (
               id, client_id, actor_user_id, event_type, entity_type, entity_id,
               detail_json, occurred_at, created_at, updated_at
           )
           VALUES (
               NEWID(), ?, ?, ?, ?, ?,
               ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        str(client_id) if client_id else None,
        str(actor_user_id) if actor_user_id else None,
        event_type,
        entity_type,
        str(entity_id) if entity_id else None,
        json.dumps(detail, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
    )


def _open_container_client(storage_connection_string: str, container_name: str, blob_service_client=None):
    if blob_service_client is not None:
        return blob_service_client.get_container_client(container_name)
    if not storage_connection_string:
        return None
    from azure.storage.blob import BlobServiceClient

    bsc = BlobServiceClient.from_connection_string(storage_connection_string)
    return bsc.get_container_client(container_name)


def run_retention_sweep(
    *,
    sql_connection_string: str,
    storage_connection_string: str = "",
    container_name: str = "recordings",
    dry_run: bool = True,
    batch_size: int = DEFAULT_BATCH_SIZE,
    client_id: Optional[str] = None,
    actor_user_id: Optional[str] = None,
    labeling_evidence_max_days: Optional[int] = None,
    now: Optional[datetime] = None,
    connection_factory=None,
    blob_service_client=None,
) -> dict:
    """Run one idempotent retention purge sweep across expired/metrics_only video blobs."""
    if not sql_connection_string and connection_factory is None:
        raise RuntimeError("SQL_CONNECTION_STRING no está configurado para el job de retención.")

    now_utc = retention_store._as_utc(now) or datetime.now(timezone.utc)
    limit = _clamp_batch_size(batch_size)
    max_evidence_days = get_labeling_evidence_max_days(labeling_evidence_max_days)
    started_at_iso = retention_store._iso_utc(now_utc)

    summary = {
        "status": "completed",
        "dryRun": bool(dry_run),
        "startedAt": started_at_iso,
        "clientId": str(client_id) if client_id else None,
        "batchSize": limit,
        "labelingEvidenceMaxDays": max_evidence_days,
        "sessionsScanned": 0,
        "sessionsEligible": 0,
        "sessionsPurged": 0,
        "blobsDeleted": 0,
        "blobsAlreadyMissing": 0,
        "labelingCasesScanned": 0,
        "labelingEvidenceEligible": 0,
        "labelingEvidencePurged": 0,
        "labelingPendingPreserved": 0,
        "baselineBlobsScanned": 0,
        "baselineBlobsEligible": 0,
        "baselineBlobsPurged": 0,
        "errors": [],
        "items": [],
        "labelingItems": [],
    }

    container_client = _open_container_client(
        storage_connection_string,
        container_name,
        blob_service_client=blob_service_client,
    )
    if not dry_run and container_client is None:
        raise RuntimeError(
            "STORAGE_CONNECTION_STRING no está configurado; no se puede ejecutar una purga real sin Blob Storage."
        )

    if connection_factory is None:
        import sql_ids

        conn_str = sql_connection_string
        if "timeout=" not in conn_str.lower():
            conn_str = conn_str.rstrip(";") + ";Connection Timeout=30;"
        conn = sql_ids.connect_sql(conn_str, timeout=30, autocommit=False)
    else:
        conn = connection_factory()

    lock_acquired = False
    try:
        cursor = conn.cursor()
        lock_acquired = _acquire_job_lock(cursor)
        if not lock_acquired:
            summary["status"] = "skipped_locked"
            return summary

        # --- Phase A: User recordings in recordings/ ---
        session_sql = f"""
            SELECT TOP ({limit})
                s.id,
                s.client_id,
                s.external_session_id,
                s.status,
                s.recording_blob_path
            FROM dbo.session s
            WHERE s.is_deleted = 0
              AND s.media_purged_at IS NULL
              AND LOWER(s.status) IN ('completed', 'failed', 'cancelled')
        """
        session_params = []
        if client_id:
            session_sql += " AND s.client_id = ?"
            session_params.append(str(client_id))
        session_sql += " ORDER BY COALESCE(s.finished_at, s.recording_uploaded_at, s.created_at) ASC"

        cursor.execute(session_sql, *session_params)
        session_rows = cursor.fetchall()
        summary["sessionsScanned"] = len(session_rows)

        for row in session_rows:
            internal_id = str(row[0])
            row_client_id = str(row[1])
            external_id = str(row[2]) if row[2] else None
            row_status = str(row[3] or "").lower()
            blob_path = str(row[4]) if row[4] else None

            if row_status not in TERMINAL_PURGEABLE_STATUSES:
                continue

            try:
                evaluation = retention_store.evaluate_recording_access(
                    cursor,
                    internal_id,
                    now=now_utc,
                )
            except Exception as exc:
                summary["errors"].append(
                    {"scope": "session", "sessionId": internal_id, "error": str(exc)}
                )
                continue

            if evaluation["allowed"]:
                continue

            reason = str(evaluation["reason"])
            if reason not in ("metrics_only", "expired"):
                continue

            summary["sessionsEligible"] += 1
            candidate_blobs = _candidate_session_blob_paths(
                internal_session_id=internal_id,
                external_session_id=external_id,
                recording_blob_path=blob_path,
            )
            item_info = {
                "sessionId": external_id or internal_id,
                "internalSessionId": internal_id,
                "clientId": row_client_id,
                "reason": reason,
                "expiresAt": evaluation["expiresAt"],
                "policyVersion": evaluation["effectivePolicy"]["version"],
                "blobPaths": candidate_blobs,
            }

            if dry_run:
                item_info["action"] = "would_purge_media"
                summary["items"].append(item_info)
                continue

            try:
                deleted_count = 0
                missing_count = 0
                for path in candidate_blobs:
                    outcome = _delete_blob_idempotent(
                        container_client,
                        path,
                        required_prefix=ALLOWED_RECORDING_PREFIX,
                    )
                    if outcome == "deleted":
                        deleted_count += 1
                    else:
                        missing_count += 1

                cursor.execute(
                    """UPDATE dbo.session
                       SET media_purged_at = SYSUTCDATETIME(),
                           media_purge_reason = ?,
                           updated_at = SYSUTCDATETIME()
                       WHERE id = ? AND media_purged_at IS NULL""",
                    reason,
                    internal_id,
                )
                _record_audit_event(
                    cursor,
                    client_id=row_client_id,
                    actor_user_id=actor_user_id,
                    event_type="retention_media_purged",
                    entity_type="session",
                    entity_id=internal_id,
                    detail={
                        "blobsDeleted": deleted_count,
                        "blobsMissing": missing_count,
                        "policyVersion": evaluation["effectivePolicy"]["version"],
                        "reason": reason,
                        "retentionKeep": evaluation["effectivePolicy"]["keep"],
                        "retentionTermDays": evaluation["effectivePolicy"]["termDays"],
                    },
                )
                conn.commit()
                summary["sessionsPurged"] += 1
                summary["blobsDeleted"] += deleted_count
                summary["blobsAlreadyMissing"] += missing_count
                item_info["action"] = "purged_media"
                item_info["blobsDeleted"] = deleted_count
                item_info["blobsMissing"] = missing_count
                summary["items"].append(item_info)
            except Exception as exc:
                conn.rollback()
                logger.warning("Fallo purgando media de sesión %s: %s", internal_id, exc)
                summary["errors"].append(
                    {"scope": "session", "sessionId": internal_id, "error": str(exc)}
                )

        # --- Phase B: Sealed labeling evidence (Option A: reviewed or > max_evidence_days) ---
        cursor.execute("SELECT OBJECT_ID(N'dbo.labeling_case', N'U')")
        has_labeling_table = cursor.fetchone()
        if has_labeling_table and has_labeling_table[0] is not None:
            case_sql = f"""
                SELECT TOP ({limit})
                    lc.id,
                    lc.client_id,
                    lc.session_id,
                    lc.status,
                    lc.recording_evidence_path,
                    lc.recording_version_id,
                    lc.created_at,
                    lc.resolved_at
                FROM dbo.labeling_case lc
                JOIN dbo.session s ON s.id = lc.session_id
                WHERE lc.evidence_purged_at IS NULL
                  AND lc.recording_evidence_path LIKE N'labeling-evidence/%'
                  AND LOWER(s.status) IN ('completed', 'failed', 'cancelled')
            """
            case_params = []
            if client_id:
                case_sql += " AND lc.client_id = ?"
                case_params.append(str(client_id))
            case_sql += " ORDER BY lc.created_at ASC"

            cursor.execute(case_sql, *case_params)
            case_rows = cursor.fetchall()
            summary["labelingCasesScanned"] = len(case_rows)

            for crow in case_rows:
                case_id = str(crow[0])
                case_client_id = str(crow[1])
                case_session_id = str(crow[2])
                case_status = str(crow[3] or "").strip().lower()
                evidence_path = str(crow[4] or "").strip()
                evidence_version_id = str(crow[5]).strip() if crow[5] else None
                case_created_at = retention_store._as_utc(crow[6])

                try:
                    evaluation = retention_store.evaluate_recording_access(
                        cursor,
                        case_session_id,
                        now=now_utc,
                    )
                except Exception as exc:
                    summary["errors"].append(
                        {"scope": "labeling_case", "caseId": case_id, "error": str(exc)}
                    )
                    continue

                if evaluation["allowed"]:
                    continue

                session_reason = str(evaluation["reason"])
                if case_status == "reviewed":
                    evidence_reason = f"{session_reason}_reviewed_case"
                elif (
                    case_created_at is not None
                    and now_utc > case_created_at + timedelta(days=max_evidence_days)
                ):
                    evidence_reason = "labeling_evidence_max_age"
                else:
                    summary["labelingPendingPreserved"] += 1
                    continue

                summary["labelingEvidenceEligible"] += 1
                ev_item = {
                    "caseId": case_id,
                    "sessionId": case_session_id,
                    "clientId": case_client_id,
                    "caseStatus": case_status,
                    "reason": evidence_reason,
                    "evidencePath": evidence_path,
                }

                if dry_run:
                    ev_item["action"] = "would_purge_labeling_evidence"
                    summary["labelingItems"].append(ev_item)
                    continue

                try:
                    outcome = _delete_blob_idempotent(
                        container_client,
                        evidence_path,
                        required_prefix=ALLOWED_EVIDENCE_PREFIX,
                        version_id=evidence_version_id,
                    )
                    cursor.execute(
                        """UPDATE dbo.labeling_case
                           SET evidence_purged_at = SYSUTCDATETIME(),
                               updated_at = SYSUTCDATETIME()
                           WHERE id = ? AND evidence_purged_at IS NULL""",
                        case_id,
                    )
                    _record_audit_event(
                        cursor,
                        client_id=case_client_id,
                        actor_user_id=actor_user_id,
                        event_type="retention_evidence_purged",
                        entity_type="labeling_case",
                        entity_id=case_id,
                        detail={
                            "blobOutcome": outcome,
                            "caseStatus": case_status,
                            "reason": evidence_reason,
                            "sessionId": case_session_id,
                        },
                    )
                    conn.commit()
                    summary["labelingEvidencePurged"] += 1
                    if outcome == "deleted":
                        summary["blobsDeleted"] += 1
                    else:
                        summary["blobsAlreadyMissing"] += 1
                    ev_item["action"] = "purged_labeling_evidence"
                    ev_item["blobOutcome"] = outcome
                    summary["labelingItems"].append(ev_item)
                except Exception as exc:
                    conn.rollback()
                    logger.warning("Fallo purgando evidencia de caso %s: %s", case_id, exc)
                    summary["errors"].append(
                        {"scope": "labeling_case", "caseId": case_id, "error": str(exc)}
                    )

        # --- Phase C: Defensive UK GDPR sweep for orphan temporary baseline clips ---
        if (
            client_id is None
            and container_client is not None
            and hasattr(container_client, "list_blobs")
        ):
            baseline_cutoff = now_utc - timedelta(minutes=DEFAULT_BASELINE_ORPHAN_MAX_MINUTES)
            try:
                scanned_baselines = 0
                for blob in container_client.list_blobs(name_starts_with=ALLOWED_BASELINE_PREFIX):
                    if scanned_baselines >= limit:
                        break
                    blob_name = str(getattr(blob, "name", "") or "").strip()
                    if not _is_safe_blob_path(blob_name, required_prefix=ALLOWED_BASELINE_PREFIX):
                        continue
                    scanned_baselines += 1
                    summary["baselineBlobsScanned"] += 1
                    last_mod = retention_store._as_utc(getattr(blob, "last_modified", None))
                    if last_mod is None or last_mod > baseline_cutoff:
                        continue
                    summary["baselineBlobsEligible"] += 1
                    if dry_run:
                        continue
                    try:
                        outcome = _delete_blob_idempotent(
                            container_client,
                            blob_name,
                            required_prefix=ALLOWED_BASELINE_PREFIX,
                        )
                        summary["baselineBlobsPurged"] += 1
                        if outcome == "deleted":
                            summary["blobsDeleted"] += 1
                        else:
                            summary["blobsAlreadyMissing"] += 1
                    except Exception as exc:
                        logger.warning("Fallo purgando clip basal huérfano %s: %s", blob_name, exc)
                        summary["errors"].append(
                            {"scope": "baseline_blob", "blobPath": blob_name, "error": str(exc)}
                        )
            except Exception as exc:
                logger.warning("Aviso listando blobs temporales baselines/: %s", exc)

        # --- Summary audit event on real runs with activity or manual trigger ---
        if not dry_run and (
            summary["sessionsPurged"] > 0
            or summary["labelingEvidencePurged"] > 0
            or summary["baselineBlobsPurged"] > 0
            or actor_user_id is not None
        ):
            _record_audit_event(
                cursor,
                client_id=client_id,
                actor_user_id=actor_user_id,
                event_type="retention_job_completed",
                entity_type="retention_job",
                entity_id=None,
                detail={
                    "baselineBlobsPurged": summary["baselineBlobsPurged"],
                    "blobsAlreadyMissing": summary["blobsAlreadyMissing"],
                    "blobsDeleted": summary["blobsDeleted"],
                    "errorsCount": len(summary["errors"]),
                    "labelingEvidencePurged": summary["labelingEvidencePurged"],
                    "labelingPendingPreserved": summary["labelingPendingPreserved"],
                    "sessionsPurged": summary["sessionsPurged"],
                    "sessionsScanned": summary["sessionsScanned"],
                },
            )
            conn.commit()

        if summary["errors"]:
            summary["status"] = "completed_with_errors"
        summary["finishedAt"] = retention_store._iso_utc(datetime.now(timezone.utc))
        return summary
    finally:
        if lock_acquired:
            try:
                _release_job_lock(conn.cursor())
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass


def list_recent_retention_runs(
    cursor,
    *,
    client_id: Optional[str] = None,
    limit: int = 25,
) -> list[dict]:
    """Return recent auditable retention purge events from dbo.audit_event."""
    safe_limit = max(1, min(100, int(limit)))
    sql = f"""
        SELECT TOP ({safe_limit})
            ae.id,
            ae.client_id,
            ae.actor_user_id,
            ae.event_type,
            ae.entity_type,
            ae.entity_id,
            ae.detail_json,
            ae.occurred_at,
            u.display_name,
            u.email
        FROM dbo.audit_event ae
        LEFT JOIN dbo.app_user u ON u.id = ae.actor_user_id
        WHERE ae.event_type IN (
            N'retention_job_completed',
            N'retention_media_purged',
            N'retention_evidence_purged'
        )
    """
    params = []
    if client_id:
        sql += " AND ae.client_id = ?"
        params.append(str(client_id))
    sql += " ORDER BY ae.occurred_at DESC, ae.created_at DESC"

    cursor.execute(sql, *params)
    items = []
    for row in cursor.fetchall():
        raw_detail = row[6]
        try:
            detail = json.loads(raw_detail) if raw_detail else {}
        except Exception:
            detail = {}
        items.append(
            {
                "id": str(row[0]),
                "clientId": str(row[1]) if row[1] else None,
                "actorUserId": str(row[2]) if row[2] else None,
                "actorName": str(row[8]).strip() if row[8] else None,
                "actorEmail": str(row[9]).strip() if row[9] else None,
                "eventType": str(row[3]),
                "entityType": str(row[4]) if row[4] else None,
                "entityId": str(row[5]) if row[5] else None,
                "detail": detail,
                "occurredAt": retention_store._iso_utc(row[7]),
            }
        )
    return items
