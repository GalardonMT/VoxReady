"""Master rescue store: on-demand reconciliation, failed session listing, and re-evaluation."""

from datetime import datetime, timezone
import os
import uuid
from typing import Callable, Iterable, Optional

from fastapi import HTTPException

from session_reconciler import (
    AzureBlobInspector,
    BlobCheckResult,
    BlobInspectionError,
    candidate_blob_paths,
    reconcile_stale_sessions,
)

DEFAULT_MAX_ATTEMPTS = 5


def _iso_utc(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        else:
            value = value.astimezone(timezone.utc)
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")
    return str(value)


def _resolve_inspector(
    blob_inspector: Optional[Callable[[Iterable[str]], BlobCheckResult]],
    storage_connection_string: Optional[str],
    container_name: Optional[str],
) -> Callable[[Iterable[str]], BlobCheckResult]:
    if blob_inspector is not None:
        return blob_inspector
    conn_str = (
        storage_connection_string
        if storage_connection_string is not None
        else os.getenv("STORAGE_CONNECTION_STRING", "")
    )
    container = (
        container_name
        if container_name is not None
        else os.getenv("STORAGE_CONTAINER_NAME", os.getenv("BLOB_CONTAINER_NAME", "recordings"))
    )
    return AzureBlobInspector(conn_str, container).inspect


def list_failed_sessions(
    cursor,
    *,
    reconcile: bool = True,
    retryable_only: bool = False,
    limit: int = 50,
    offset: int = 0,
    blob_inspector: Optional[Callable[[Iterable[str]], BlobCheckResult]] = None,
    storage_connection_string: Optional[str] = None,
    container_name: Optional[str] = None,
) -> dict:
    """List failed sessions for Master rescue, optionally reconciling stale rows first."""
    reconciliation = None
    if reconcile:
        reconciliation = reconcile_stale_sessions(
            cursor,
            blob_inspector=blob_inspector,
            storage_connection_string=storage_connection_string,
            container_name=container_name,
            dry_run=False,
        )

    cursor.execute(
        """SELECT
               COUNT_BIG(*) AS total,
               COALESCE(SUM(CASE
                   WHEN s.recording_blob_path IS NOT NULL
                    AND COALESCE(aj.is_retryable, 1) = 1
                   THEN 1 ELSE 0 END), 0) AS retryable_count
           FROM dbo.session s
           OUTER APPLY (
               SELECT TOP 1 j.is_retryable
               FROM dbo.analysis_job j
               WHERE j.session_id = s.id
               ORDER BY j.attempt_no DESC, j.created_at DESC, j.id DESC
           ) aj
           WHERE s.status = N'failed' AND s.is_deleted = 0"""
    )
    counts_row = cursor.fetchone() or (0, 0)
    total = int(counts_row[0] or 0)
    retryable_count = int(counts_row[1] or 0)
    non_retryable_count = max(0, total - retryable_count)

    extra_filter = (
        " AND s.recording_blob_path IS NOT NULL AND COALESCE(aj.is_retryable, 1) = 1"
        if retryable_only
        else ""
    )

    cursor.execute(
        f"""SELECT
                s.id,
                s.external_session_id,
                s.client_id,
                COALESCE(c.name, N'Empresa sin nombre') AS client_name,
                s.user_id,
                COALESCE(u.display_name, u.email, N'Vocero') AS spokesperson_name,
                u.email AS spokesperson_email,
                s.scenario_id,
                COALESCE(sc.title, N'Simulación de vocería') AS scenario_title,
                s.created_at,
                s.finished_at,
                s.updated_at,
                s.recording_blob_path,
                aj.id AS last_job_id,
                aj.failure_code,
                aj.failure_reason,
                COALESCE(aj.is_retryable, CASE WHEN s.recording_blob_path IS NOT NULL THEN 1 ELSE 0 END) AS is_retryable,
                COALESCE(aj.attempt_no, 1) AS attempt_no
            FROM dbo.session s
            LEFT JOIN dbo.client c ON c.id = s.client_id
            LEFT JOIN dbo.app_user u ON u.id = s.user_id
            LEFT JOIN dbo.scenario sc ON sc.id = s.scenario_id
            OUTER APPLY (
                SELECT TOP 1 j.id, j.failure_code, j.failure_reason, j.is_retryable, j.attempt_no
                FROM dbo.analysis_job j
                WHERE j.session_id = s.id
                ORDER BY j.attempt_no DESC, j.created_at DESC, j.id DESC
            ) aj
            WHERE s.status = N'failed' AND s.is_deleted = 0{extra_filter}
            ORDER BY COALESCE(s.finished_at, s.updated_at, s.created_at) DESC, s.id DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY""",
        int(offset),
        int(limit),
    )

    items = []
    for row in cursor.fetchall():
        internal_id = str(row[0])
        public_id = str(row[1]) if row[1] else internal_id
        blob_path = str(row[12]) if row[12] else None
        has_recording = bool(blob_path)
        is_retryable = bool(row[16]) and has_recording
        items.append(
            {
                "sessionId": public_id,
                "internalId": internal_id,
                "clientId": str(row[2]) if row[2] else None,
                "clientName": str(row[3] or "Empresa sin nombre"),
                "spokespersonId": str(row[4]) if row[4] else None,
                "spokespersonName": str(row[5] or "Vocero"),
                "spokespersonEmail": str(row[6]) if row[6] else None,
                "scenarioId": str(row[7]) if row[7] else None,
                "scenarioTitle": str(row[8] or "Simulación de vocería"),
                "createdAt": _iso_utc(row[9]),
                "finishedAt": _iso_utc(row[10]),
                "updatedAt": _iso_utc(row[11]),
                "recordingBlobPath": blob_path,
                "hasRecording": has_recording,
                "lastJobId": str(row[13]) if row[13] else None,
                "failureCode": str(row[14]) if row[14] else None,
                "failureReason": str(row[15]) if row[15] else None,
                "isRetryable": is_retryable,
                "attemptNo": int(row[17] or 1),
            }
        )

    return {
        "items": items,
        "total": total,
        "retryableCount": retryable_count,
        "nonRetryableCount": non_retryable_count,
        "limit": int(limit),
        "offset": int(offset),
        "reconciliation": (
            {
                "skipped": bool(reconciliation["skipped"]),
                "scanned": int(reconciliation["scanned"]),
                "repairedToCompleted": int(reconciliation["repairedToCompleted"]),
                "markedFailed": int(reconciliation["markedFailed"]),
                "markedCancelled": int(reconciliation["markedCancelled"]),
                "errored": int(reconciliation["errored"]),
            }
            if reconciliation is not None
            else None
        ),
    }


def _load_session_turns(cursor, internal_session_id: str) -> list[dict]:
    """Load persisted live turns if dbo.session_turn exists so re-evaluation keeps turn boundaries."""
    cursor.execute("SELECT OBJECT_ID(N'dbo.session_turn', N'U')")
    if not (cursor.fetchone() or (None,))[0]:
        return []
    cursor.execute(
        """SELECT base_sequence_no, turn_index, start_offset_ms, end_offset_ms
           FROM dbo.session_turn
           WHERE session_id = ?
           ORDER BY turn_index ASC""",
        internal_session_id,
    )
    turns = []
    for row in cursor.fetchall():
        seq_no = int(row[0] or 1)
        start_ms = int(row[2] or 0)
        end_ms = int(row[3] if row[3] is not None else start_ms + 5000)
        turns.append(
            {
                "questionId": f"q-{seq_no}",
                "sequenceNo": seq_no,
                "startMs": start_ms,
                "endMs": max(end_ms, start_ms),
            }
        )
    return turns


def prepare_re_evaluation(
    cursor,
    session_id: str,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    blob_inspector: Optional[Callable[[Iterable[str]], BlobCheckResult]] = None,
    storage_connection_string: Optional[str] = None,
    container_name: Optional[str] = None,
) -> dict:
    """Lock a failed session, verify its recording blob, create a new attempt job, and set analyzing."""
    cleaned_id = (session_id or "").strip()
    if not cleaned_id:
        raise HTTPException(404, "Sesión no encontrada.")

    is_uuid = False
    try:
        cleaned_uuid = str(uuid.UUID(cleaned_id))
        is_uuid = True
    except (ValueError, TypeError):
        cleaned_uuid = None

    if is_uuid:
        cursor.execute(
            """SELECT id, external_session_id, status, rubric_version_id,
                      recording_blob_path, user_id, scenario_id, client_id
               FROM dbo.session WITH (UPDLOCK, HOLDLOCK)
               WHERE (id = ? OR external_session_id = ?) AND is_deleted = 0""",
            cleaned_uuid,
            cleaned_id,
        )
    else:
        cursor.execute(
            """SELECT id, external_session_id, status, rubric_version_id,
                      recording_blob_path, user_id, scenario_id, client_id
               FROM dbo.session WITH (UPDLOCK, HOLDLOCK)
               WHERE external_session_id = ? AND is_deleted = 0""",
            cleaned_id,
        )

    row = cursor.fetchone()
    if row is None:
        raise HTTPException(404, "Sesión no encontrada.")

    internal_id = str(row[0])
    public_id = str(row[1]) if row[1] else internal_id
    current_status = str(row[2] or "").lower()
    rubric_version_id = str(row[3]) if row[3] else ""
    recorded_blob_path = str(row[4]) if row[4] else None
    user_id = str(row[5]) if row[5] else None
    scenario_id = str(row[6]) if row[6] else None
    client_id = str(row[7]) if row[7] else None

    if current_status != "failed":
        raise HTTPException(
            409,
            f"Solo se pueden re-evaluar sesiones en estado failed (estado actual: {current_status}).",
        )

    cursor.execute(
        """SELECT TOP 1 attempt_no, is_retryable
           FROM dbo.analysis_job
           WHERE session_id = ?
           ORDER BY attempt_no DESC, created_at DESC, id DESC""",
        internal_id,
    )
    last_job = cursor.fetchone()
    prev_attempt = int(last_job[0] or 1) if last_job else 0
    if last_job and last_job[1] is not None and not bool(last_job[1]):
        raise HTTPException(
            409,
            "Esta sesión falló por un error no recuperable (grabación o solicitud inválida) y no puede re-evaluarse.",
        )
    if prev_attempt >= max_attempts:
        raise HTTPException(
            409,
            f"Se alcanzó el máximo de {max_attempts} intentos de re-evaluación para esta sesión.",
        )

    inspect_blob = _resolve_inspector(blob_inspector, storage_connection_string, container_name)
    paths = candidate_blob_paths(internal_id, public_id if public_id != internal_id else None, recorded_blob_path)
    try:
        blob = inspect_blob(paths)
    except BlobInspectionError as exc:
        raise HTTPException(503, str(exc)) from None

    if not blob.exists or not blob.blob_path:
        raise HTTPException(
            400,
            "No se encontró una grabación válida en Azure Blob Storage para re-evaluar esta sesión.",
        )

    new_job_id = str(uuid.uuid4())
    next_attempt = prev_attempt + 1

    cursor.execute(
        """INSERT INTO dbo.analysis_job (
               id, session_id, rubric_version_id, status,
               is_retryable, attempt_no, started_at, created_at, updated_at
           )
           VALUES (
               ?, ?, ?, N'running',
               1, ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        new_job_id,
        internal_id,
        rubric_version_id or None,
        next_attempt,
    )
    cursor.execute(
        """UPDATE dbo.session
           SET status = N'analyzing',
               finished_at = NULL,
               recording_blob_path = ?,
               recording_uploaded_at = COALESCE(recording_uploaded_at, SYSUTCDATETIME()),
               updated_at = SYSUTCDATETIME()
           WHERE id = ? AND status = N'failed' AND is_deleted = 0""",
        blob.blob_path,
        internal_id,
    )
    turns = _load_session_turns(cursor, internal_id)

    return {
        "internalId": internal_id,
        "sessionId": public_id,
        "jobId": new_job_id,
        "rubricVersionId": rubric_version_id,
        "blobPath": blob.blob_path,
        "attemptNo": next_attempt,
        "userId": user_id,
        "scenarioId": scenario_id,
        "clientId": client_id,
        "turns": turns,
    }
