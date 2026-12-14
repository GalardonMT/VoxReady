"""Auditable UK GDPR Right-to-Erasure request store and execution engine (PRV-1 / PRV-2)."""

from datetime import datetime, timezone
import json
import uuid
from typing import Optional

from deletion_migration import DELETION_ALLOWED_SCOPES, DELETION_ALLOWED_STATUSES
import retention_job
import retention_store
import spokesperson_store
import body_calibration_store

MAX_REASON_LEN = 500
MAX_RESOLUTION_NOTE_LEN = 500
MIN_REJECTION_NOTE_LEN = 5
ANONYMIZED_DISPLAY_NAME = "Usuario eliminado"


class DeletionProblem(Exception):
    """RFC 7807 Problem Details error for UK GDPR deletion requests."""

    def __init__(self, status: int, title: str, detail: str):
        super().__init__(detail)
        self.status = int(status)
        self.title = str(title)
        self.detail = str(detail)

    def to_payload(self) -> dict:
        return {
            "type": "about:blank",
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
        }


def _iso_utc(value) -> Optional[str]:
    return retention_store._iso_utc(value)


def _record_audit_event(
    cursor,
    *,
    client_id: str,
    actor_user_id: str,
    event_type: str,
    request_id: str,
    detail: dict,
) -> None:
    cursor.execute(
        """INSERT INTO dbo.audit_event (
               id, client_id, actor_user_id, event_type, entity_type, entity_id,
               detail_json, occurred_at, created_at, updated_at
           )
           VALUES (
               NEWID(), ?, ?, ?, N'deletion_request', ?,
               ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        str(client_id),
        str(actor_user_id),
        event_type,
        str(request_id),
        json.dumps(detail, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
    )


def _parse_summary(raw) -> Optional[dict]:
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _serialize_my_row(row) -> dict:
    return {
        "id": str(row[0]),
        "scope": str(row[1]).strip(),
        "sessionId": str(row[2]) if row[2] else None,
        "externalSessionId": str(row[3]) if row[3] else None,
        "scenarioTitle": str(row[4]).strip() if row[4] else None,
        "reason": str(row[5]).strip() if row[5] else None,
        "status": str(row[6]).strip(),
        "requestedAt": _iso_utc(row[7]),
        "processedAt": _iso_utc(row[8]),
        "resolutionNote": str(row[9]).strip() if row[9] else None,
        "executionSummary": _parse_summary(row[10]),
    }


def _serialize_master_row(row) -> dict:
    return {
        "id": str(row[0]),
        "clientId": str(row[1]),
        "clientName": str(row[2]).strip() if row[2] else None,
        "subjectUserId": str(row[3]),
        "subjectDisplayName": str(row[4]).strip() if row[4] else ANONYMIZED_DISPLAY_NAME,
        "subjectEmail": str(row[5]).strip() if row[5] else None,
        "scope": str(row[6]).strip(),
        "sessionId": str(row[7]) if row[7] else None,
        "externalSessionId": str(row[8]) if row[8] else None,
        "scenarioTitle": str(row[9]).strip() if row[9] else None,
        "reason": str(row[10]).strip() if row[10] else None,
        "status": str(row[11]).strip(),
        "requestedAt": _iso_utc(row[12]),
        "processedAt": _iso_utc(row[13]),
        "processedBy": str(row[14]) if row[14] else None,
        "processedByName": str(row[15]).strip() if row[15] else None,
        "resolutionNote": str(row[16]).strip() if row[16] else None,
        "executionSummary": _parse_summary(row[17]),
    }


def create_deletion_request(
    cursor,
    profile: dict,
    *,
    scope: str,
    session_id: Optional[str] = None,
    reason: Optional[str] = None,
) -> dict:
    """Create a pending UK GDPR deletion request for the authenticated spokesperson."""
    if profile.get("role") != "spokesperson" or not profile.get("client_id"):
        raise DeletionProblem(
            403,
            "spokesperson_required",
            "Solo un vocero asignado a una empresa puede registrar solicitudes de borrado.",
        )

    normalized_scope = str(scope or "").strip().lower()
    if normalized_scope not in DELETION_ALLOWED_SCOPES:
        raise DeletionProblem(
            400,
            "invalid_deletion_scope",
            "El alcance debe ser 'single_session', 'all_recordings' o 'full_account'.",
        )

    cleaned_reason = (reason or "").strip() or None
    if cleaned_reason and len(cleaned_reason) > MAX_REASON_LEN:
        raise DeletionProblem(
            400,
            "invalid_deletion_reason",
            f"El motivo no puede superar {MAX_REASON_LEN} caracteres.",
        )

    internal_session_id = None
    cleaned_session_id = (session_id or "").strip() or None
    if normalized_scope == "single_session":
        if not cleaned_session_id:
            raise DeletionProblem(
                400,
                "session_required",
                "Debes indicar la sesión que deseas eliminar.",
            )
        owned = spokesperson_store.owned_session(cursor, profile, cleaned_session_id)
        internal_session_id = str(owned[0])
    elif cleaned_session_id is not None:
        raise DeletionProblem(
            400,
            "session_not_allowed",
            "Solo se debe indicar sessionId cuando el alcance es 'single_session'.",
        )

    cursor.execute(
        """SELECT id, scope, session_id
           FROM dbo.deletion_request WITH (UPDLOCK, HOLDLOCK)
           WHERE subject_user_id = ? AND status = N'pending'""",
        str(profile["id"]),
    )
    pending_rows = cursor.fetchall()
    for prow in pending_rows:
        pending_scope = str(prow[1] or "").strip().lower()
        pending_session = str(prow[2]) if prow[2] else None
        if pending_scope == "full_account":
            raise DeletionProblem(
                409,
                "deletion_request_duplicate",
                "Ya tienes una solicitud pendiente de borrado completo de cuenta.",
            )
        if normalized_scope == "all_recordings" and pending_scope == "all_recordings":
            raise DeletionProblem(
                409,
                "deletion_request_duplicate",
                "Ya tienes una solicitud pendiente para eliminar todas tus grabaciones.",
            )
        if normalized_scope == "single_session" and (
            pending_scope == "all_recordings" or pending_session == internal_session_id
        ):
            raise DeletionProblem(
                409,
                "deletion_request_duplicate",
                "Ya existe una solicitud pendiente que cubre esta sesión.",
            )

    request_id = str(uuid.uuid4())
    cursor.execute(
        """INSERT INTO dbo.deletion_request (
               id, client_id, subject_user_id, session_id, scope,
               reason, status, requested_at, created_at, updated_at
           )
           VALUES (
               ?, ?, ?, ?, ?,
               ?, N'pending', SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        request_id,
        str(profile["client_id"]),
        str(profile["id"]),
        internal_session_id,
        normalized_scope,
        cleaned_reason,
    )

    _record_audit_event(
        cursor,
        client_id=str(profile["client_id"]),
        actor_user_id=str(profile["id"]),
        event_type="deletion_request_created",
        request_id=request_id,
        detail={
            "hasSessionId": internal_session_id is not None,
            "scope": normalized_scope,
        },
    )

    cursor.execute(
        """SELECT dr.id, dr.scope, dr.session_id, s.external_session_id, sc.title,
                  dr.reason, dr.status, dr.requested_at, dr.processed_at,
                  dr.resolution_note, dr.execution_summary_json
           FROM dbo.deletion_request dr
           LEFT JOIN dbo.session s ON s.id = dr.session_id
           LEFT JOIN dbo.scenario sc ON sc.id = s.scenario_id
           WHERE dr.id = ?""",
        request_id,
    )
    created = cursor.fetchone()
    if created is not None:
        return _serialize_my_row(created)
    return {
        "id": request_id,
        "scope": normalized_scope,
        "sessionId": internal_session_id,
        "externalSessionId": cleaned_session_id,
        "scenarioTitle": None,
        "reason": cleaned_reason,
        "status": "pending",
        "requestedAt": _iso_utc(datetime.now(timezone.utc)),
        "processedAt": None,
        "resolutionNote": None,
        "executionSummary": None,
    }


def list_my_deletion_requests(cursor, profile: dict) -> list[dict]:
    """Return deletion requests submitted by the authenticated spokesperson."""
    if profile.get("role") != "spokesperson" or not profile.get("client_id"):
        raise DeletionProblem(
            403,
            "spokesperson_required",
            "Solo el vocero puede consultar sus solicitudes de borrado.",
        )

    cursor.execute(
        """SELECT dr.id, dr.scope, dr.session_id, s.external_session_id, sc.title,
                  dr.reason, dr.status, dr.requested_at, dr.processed_at,
                  dr.resolution_note, dr.execution_summary_json
           FROM dbo.deletion_request dr
           LEFT JOIN dbo.session s ON s.id = dr.session_id
           LEFT JOIN dbo.scenario sc ON sc.id = s.scenario_id
           WHERE dr.subject_user_id = ? AND dr.client_id = ?
           ORDER BY dr.requested_at DESC, dr.created_at DESC""",
        str(profile["id"]),
        str(profile["client_id"]),
    )
    return [_serialize_my_row(row) for row in cursor.fetchall()]


def list_deletion_requests(
    cursor,
    *,
    status: str = "pending",
    client_id: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """Return deletion requests queue for master_config governance."""
    normalized_status = str(status or "pending").strip().lower()
    if normalized_status not in (*DELETION_ALLOWED_STATUSES, "all"):
        raise DeletionProblem(
            400,
            "invalid_status",
            "El filtro status debe ser 'pending', 'completed', 'rejected' o 'all'.",
        )

    safe_limit = max(1, min(100, int(limit)))
    sql = f"""
        SELECT TOP ({safe_limit})
            dr.id, dr.client_id, c.name, dr.subject_user_id,
            subj.display_name, subj.email,
            dr.scope, dr.session_id, s.external_session_id, sc.title,
            dr.reason, dr.status, dr.requested_at, dr.processed_at,
            dr.processed_by, proc_u.display_name,
            dr.resolution_note, dr.execution_summary_json
        FROM dbo.deletion_request dr
        JOIN dbo.client c ON c.id = dr.client_id
        JOIN dbo.app_user subj ON subj.id = dr.subject_user_id
        LEFT JOIN dbo.app_user proc_u ON proc_u.id = dr.processed_by
        LEFT JOIN dbo.session s ON s.id = dr.session_id
        LEFT JOIN dbo.scenario sc ON sc.id = s.scenario_id
        WHERE 1 = 1
    """
    params = []
    if normalized_status != "all":
        sql += " AND dr.status = ?"
        params.append(normalized_status)
    if client_id:
        sql += " AND dr.client_id = ?"
        params.append(str(client_id))
    sql += " ORDER BY CASE WHEN dr.status = N'pending' THEN 0 ELSE 1 END, dr.requested_at DESC"

    cursor.execute(sql, *params)
    return [_serialize_master_row(row) for row in cursor.fetchall()]


def _delete_report_blob_idempotent(reports_container, report_blob_name: str) -> bool:
    cleaned = str(report_blob_name or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or not cleaned.endswith("_report.json"):
        raise ValueError(f"Ruta de reporte rechazada: {report_blob_name!r}")
    blob_client = reports_container.get_blob_client(cleaned)
    try:
        blob_client.delete_blob()
        return True
    except Exception as exc:
        if retention_job._is_blob_not_found(exc):
            return False
        raise


def _load_master_request_by_id(cursor, request_id: str) -> dict:
    cursor.execute(
        """SELECT dr.id, dr.client_id, c.name, dr.subject_user_id,
                  subj.display_name, subj.email,
                  dr.scope, dr.session_id, s.external_session_id, sc.title,
                  dr.reason, dr.status, dr.requested_at, dr.processed_at,
                  dr.processed_by, proc_u.display_name,
                  dr.resolution_note, dr.execution_summary_json
           FROM dbo.deletion_request dr
           JOIN dbo.client c ON c.id = dr.client_id
           JOIN dbo.app_user subj ON subj.id = dr.subject_user_id
           LEFT JOIN dbo.app_user proc_u ON proc_u.id = dr.processed_by
           LEFT JOIN dbo.session s ON s.id = dr.session_id
           LEFT JOIN dbo.scenario sc ON sc.id = s.scenario_id
           WHERE dr.id = ?""",
        str(request_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise DeletionProblem(404, "deletion_request_not_found", "Solicitud de borrado no encontrada.")
    return _serialize_master_row(row)


def process_deletion_request(
    cursor,
    request_id: str,
    *,
    actor_profile: dict,
    decision: str,
    resolution_note: Optional[str] = None,
    storage_connection_string: str = "",
    container_name: str = "recordings",
    reports_container_name: str = "reports",
    blob_service_client=None,
) -> dict:
    """Approve (executing full UK GDPR erasure) or reject a pending deletion request."""
    normalized_decision = str(decision or "").strip().lower()
    if normalized_decision not in ("approve", "reject"):
        raise DeletionProblem(
            400,
            "invalid_decision",
            "La decisión debe ser 'approve' o 'reject'.",
        )

    cleaned_note = (resolution_note or "").strip() or None
    if cleaned_note and len(cleaned_note) > MAX_RESOLUTION_NOTE_LEN:
        raise DeletionProblem(
            400,
            "invalid_resolution_note",
            f"La nota de resolución no puede superar {MAX_RESOLUTION_NOTE_LEN} caracteres.",
        )

    if normalized_decision == "reject" and (not cleaned_note or len(cleaned_note) < MIN_REJECTION_NOTE_LEN):
        raise DeletionProblem(
            400,
            "resolution_note_required",
            f"Al rechazar una solicitud debes ingresar una justificación de al menos {MIN_REJECTION_NOTE_LEN} caracteres.",
        )

    cursor.execute(
        """SELECT id, client_id, subject_user_id, session_id, scope, status
           FROM dbo.deletion_request WITH (UPDLOCK, HOLDLOCK)
           WHERE id = ?""",
        str(request_id),
    )
    locked = cursor.fetchone()
    if locked is None:
        raise DeletionProblem(404, "deletion_request_not_found", "Solicitud de borrado no encontrada.")

    req_id = str(locked[0])
    client_id = str(locked[1])
    subject_user_id = str(locked[2])
    target_session_id = str(locked[3]) if locked[3] else None
    scope = str(locked[4] or "").strip().lower()
    current_status = str(locked[5] or "").strip().lower()

    if current_status != "pending":
        raise DeletionProblem(
            409,
            "deletion_request_already_processed",
            f"La solicitud ya fue procesada con estado '{current_status}'.",
        )

    actor_id = str(actor_profile["id"])

    if normalized_decision == "reject":
        cursor.execute(
            """UPDATE dbo.deletion_request
               SET status = N'rejected',
                   processed_at = SYSUTCDATETIME(),
                   processed_by = ?,
                   resolution_note = ?,
                   updated_at = SYSUTCDATETIME()
               WHERE id = ? AND status = N'pending'""",
            actor_id,
            cleaned_note,
            req_id,
        )
        _record_audit_event(
            cursor,
            client_id=client_id,
            actor_user_id=actor_id,
            event_type="deletion_request_rejected",
            request_id=req_id,
            detail={"scope": scope},
        )
        return _load_master_request_by_id(cursor, req_id)

    # --- Approve & execute full UK GDPR Art. 17 erasure ---
    if scope == "full_account" and subject_user_id == actor_id:
        raise DeletionProblem(
            400,
            "self_erasure_forbidden",
            "No puedes aprobar el borrado completo de tu propia cuenta.",
        )

    if scope == "single_session":
        cursor.execute(
            """SELECT id, external_session_id, recording_blob_path
               FROM dbo.session
               WHERE id = ? AND user_id = ? AND client_id = ? AND is_deleted = 0""",
            target_session_id,
            subject_user_id,
            client_id,
        )
    else:
        cursor.execute(
            """SELECT id, external_session_id, recording_blob_path
               FROM dbo.session
               WHERE user_id = ? AND client_id = ? AND is_deleted = 0""",
            subject_user_id,
            client_id,
        )
    sessions = cursor.fetchall()

    # Check sealed labeling evidence linked to those sessions (Art. 17 overrides QA retention)
    labeling_cases = []
    if sessions:
        cursor.execute("SELECT OBJECT_ID(N'dbo.labeling_case', N'U')")
        has_labeling = cursor.fetchone()
        if has_labeling and has_labeling[0] is not None:
            for srow in sessions:
                cursor.execute(
                    """SELECT id, recording_evidence_path, recording_version_id
                       FROM dbo.labeling_case
                       WHERE session_id = ?
                         AND recording_evidence_path LIKE N'labeling-evidence/%'""",
                    str(srow[0]),
                )
                labeling_cases.extend(cursor.fetchall())

    # Open Blob Storage containers when sessions need media/report deletion
    recordings_container = None
    reports_container = None
    if sessions:
        if blob_service_client is not None:
            recordings_container = blob_service_client.get_container_client(container_name)
            reports_container = blob_service_client.get_container_client(reports_container_name)
        elif storage_connection_string:
            from azure.storage.blob import BlobServiceClient

            bsc = BlobServiceClient.from_connection_string(storage_connection_string)
            recordings_container = bsc.get_container_client(container_name)
            reports_container = bsc.get_container_client(reports_container_name)
        else:
            raise DeletionProblem(
                503,
                "storage_unavailable",
                "STORAGE_CONNECTION_STRING no está configurado; no se puede confirmar el borrado físico de grabaciones.",
            )

    recording_blobs_deleted = 0
    labeling_evidence_purged = 0
    report_blobs_deleted = 0

    for srow in sessions:
        sid = str(srow[0])
        ext_id = str(srow[1]) if srow[1] else None
        blob_path = str(srow[2]) if srow[2] else None

        for path in retention_job._candidate_session_blob_paths(
            internal_session_id=sid,
            external_session_id=ext_id,
            recording_blob_path=blob_path,
        ):
            outcome = retention_job._delete_blob_idempotent(
                recordings_container,
                path,
                required_prefix=retention_job.ALLOWED_RECORDING_PREFIX,
            )
            if outcome == "deleted":
                recording_blobs_deleted += 1

        report_names = []
        if ext_id:
            report_names.append(f"{ext_id}_report.json")
        if f"{sid}_report.json" not in report_names:
            report_names.append(f"{sid}_report.json")
        for report_name in report_names:
            if _delete_report_blob_idempotent(reports_container, report_name):
                report_blobs_deleted += 1

    for lc_row in labeling_cases:
        lc_id = str(lc_row[0])
        ev_path = str(lc_row[1] or "").strip()
        ev_version = str(lc_row[2]).strip() if lc_row[2] else None
        retention_job._delete_blob_idempotent(
            recordings_container,
            ev_path,
            required_prefix=retention_job.ALLOWED_EVIDENCE_PREFIX,
            version_id=ev_version,
        )
        cursor.execute(
            """UPDATE dbo.labeling_case
               SET evidence_purged_at = COALESCE(evidence_purged_at, SYSUTCDATETIME()),
                   updated_at = SYSUTCDATETIME()
               WHERE id = ?""",
            lc_id,
        )
        labeling_evidence_purged += 1

    # Soft-delete sessions and erase personal text/transcripts in SQL (never physical DELETE)
    for srow in sessions:
        sid = str(srow[0])
        cursor.execute(
            """UPDATE dbo.session
               SET is_deleted = 1,
                   media_purged_at = COALESCE(media_purged_at, SYSUTCDATETIME()),
                   media_purge_reason = N'deletion_request',
                   updated_at = SYSUTCDATETIME()
               WHERE id = ? AND is_deleted = 0""",
            sid,
        )
        cursor.execute(
            """UPDATE dbo.session_turn
               SET transcript = NULL,
                   words_json = NULL,
                   acoustic_pauses_json = NULL,
                   asr_error = NULL,
                   updated_at = SYSUTCDATETIME()
               WHERE session_id = ?""",
            sid,
        )
        cursor.execute(
            """UPDATE dbo.session_question
               SET response_text = NULL,
                   updated_at = SYSUTCDATETIME()
               WHERE session_id = ?""",
            sid,
        )
        cursor.execute(
            """UPDATE apr
               SET summary_json = NULL,
                   raw_blob_path = NULL,
                   updated_at = SYSUTCDATETIME()
               FROM dbo.analysis_pipeline_result apr
               JOIN dbo.analysis_job aj ON aj.id = apr.analysis_job_id
               WHERE aj.session_id = ?""",
            sid,
        )
        cursor.execute(
            """UPDATE dbo.report
               SET is_current = 0,
                   narrative_strengths = NULL,
                   narrative_improvements = NULL,
                   cross_signal_observation = NULL
               WHERE session_id = ?""",
            sid,
        )
        # UK GDPR Art. 17(3)(b): keep minimal proof of prior consent, scrub IP/User-Agent
        cursor.execute(
            """UPDATE dbo.consent
               SET ip_hash = NULL,
                   user_agent = NULL
               WHERE session_id = ?""",
            sid,
        )

    if scope in ("all_recordings", "full_account"):
        cursor.execute(
            """UPDATE dbo.user_area_progress
               SET current_value = 0,
                   delta = NULL,
                   sessions_count = 0,
                   last_session_at = NULL
               WHERE user_id = ?""",
            subject_user_id,
        )

    account_anonymized = False
    if scope == "full_account":
        cursor.execute("SELECT OBJECT_ID(N'dbo.body_baseline', N'U')")
        body_table = cursor.fetchone()
        if body_table and body_table[0] is not None:
            body_calibration_store.purge_account_data(
                cursor, user_id=subject_user_id, client_id=client_id,
            )
        cursor.execute(
            "SELECT email FROM dbo.app_user WHERE id = ?",
            subject_user_id,
        )
        user_row = cursor.fetchone()
        prior_email = str(user_row[0]).strip() if user_row and user_row[0] else None

        cursor.execute(
            """UPDATE dbo.schedule
               SET status = N'cancelled',
                   updated_at = SYSUTCDATETIME()
               WHERE user_id = ? AND client_id = ? AND status = N'scheduled'""",
            subject_user_id,
            client_id,
        )

        if prior_email:
            cursor.execute("SELECT OBJECT_ID(N'dbo.pending_access', N'U')")
            has_pending = cursor.fetchone()
            if has_pending and has_pending[0] is not None:
                cursor.execute(
                    """UPDATE dbo.pending_access
                       SET expires_at = SYSUTCDATETIME(),
                           token_hash = NULL,
                           expected_email = NULL,
                           display_name = N'Usuario eliminado',
                           updated_at = SYSUTCDATETIME()
                       WHERE client_id = ?
                         AND used_at IS NULL
                         AND LOWER(LTRIM(RTRIM(expected_email))) = LOWER(?)""",
                    client_id,
                    prior_email,
                )

        anonymized_email = f"deleted-{subject_user_id}@erased.invalid"
        cursor.execute(
            """UPDATE dbo.app_user
               SET email = ?,
                   display_name = ?,
                   password = NULL,
                   password_hash = NULL,
                   is_deleted = 1,
                   deleted_at = SYSUTCDATETIME(),
                   updated_at = SYSUTCDATETIME()
               WHERE id = ? AND is_deleted = 0""",
            anonymized_email,
            ANONYMIZED_DISPLAY_NAME,
            subject_user_id,
        )
        account_anonymized = True

    execution_summary = {
        "accountAnonymized": account_anonymized,
        "labelingEvidencePurged": labeling_evidence_purged,
        "recordingBlobsDeleted": recording_blobs_deleted,
        "reportBlobsDeleted": report_blobs_deleted,
        "sessionsErased": len(sessions),
    }

    cursor.execute(
        """UPDATE dbo.deletion_request
           SET status = N'completed',
               processed_at = SYSUTCDATETIME(),
               processed_by = ?,
               resolution_note = ?,
               execution_summary_json = ?,
               updated_at = SYSUTCDATETIME()
           WHERE id = ? AND status = N'pending'""",
        actor_id,
        cleaned_note,
        json.dumps(execution_summary, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
        req_id,
    )

    _record_audit_event(
        cursor,
        client_id=client_id,
        actor_user_id=actor_id,
        event_type="deletion_request_completed",
        request_id=req_id,
        detail={"scope": scope, **execution_summary},
    )

    return _load_master_request_by_id(cursor, req_id)
