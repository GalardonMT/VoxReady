"""On-demand session lifecycle reconciler for stale ``created`` and ``analyzing`` rows.

Designed to be invoked automatically when a ``master_config`` user opens the
rescue/re-evaluation section (and also via ``scripts/reconcile_sessions.py``
for one-off audits with ``--dry-run`` / ``--apply``).

Rules:
1. Stale ``analyzing`` sessions (no update for ``analyzing_timeout_minutes``):
   - If a current report already exists in ``dbo.report`` -> repair to ``completed``.
   - Otherwise -> inspect Azure Blob Storage, close active ``analysis_job`` (or
     insert one) as ``failed`` (``failure_code='worker_timeout'``), and transition
     ``dbo.session`` to ``failed`` with ``finished_at = SYSUTCDATETIME()``.
2. Stale ``created`` sessions (no update for ``created_timeout_minutes``):
   - Inspect Azure Blob Storage for ``recordings/{session_key}.webm`` (size > 0).
   - If a valid recording exists -> transition to ``failed`` with
     ``recording_blob_path`` populated and an ``analysis_job`` marked
     ``failure_code='upload_unfinalized'``, ``is_retryable=1``.
   - If Blob Storage confirms no recording exists (or size == 0) -> transition
     to ``cancelled`` with ``finished_at = SYSUTCDATETIME()`` and unlink any
     still-``scheduled`` row in ``dbo.schedule``.
   - If Blob Storage fails transiently (network/auth error) -> skip the session
     and report the error rather than falsely cancelling a valid recording.
"""

from dataclasses import dataclass
import logging
import os
import uuid
from typing import Callable, Iterable, Optional

logger = logging.getLogger("voxready.session-reconciler")

DEFAULT_ANALYZING_TIMEOUT_MINUTES = 25
DEFAULT_CREATED_TIMEOUT_MINUTES = 120
DEFAULT_BATCH_LIMIT = 200
RECONCILER_LOCK_RESOURCE = "voxready-session-reconciler-v1"
DEFAULT_LOCK_TIMEOUT_MS = 5000


@dataclass(frozen=True)
class BlobCheckResult:
    exists: bool
    blob_path: Optional[str] = None
    size_bytes: int = 0


class BlobInspectionError(RuntimeError):
    """Raised when Blob Storage cannot be queried reliably."""


def candidate_blob_paths(
    session_id: str,
    external_session_id: Optional[str] = None,
    recorded_blob_path: Optional[str] = None,
) -> tuple[str, ...]:
    """Return deduplicated candidate blob paths in priority order."""
    candidates: list[str] = []
    for raw in (
        recorded_blob_path,
        f"recordings/{external_session_id}.webm" if external_session_id else None,
        f"recordings/{session_id}.webm",
    ):
        cleaned = (raw or "").strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)
    return tuple(candidates)


class AzureBlobInspector:
    """Checks recording existence and non-zero size in Azure Blob Storage."""

    def __init__(self, connection_string: str, container_name: str = "recordings"):
        self.connection_string = (connection_string or "").strip()
        self.container_name = (container_name or "recordings").strip() or "recordings"
        self._container_client = None

    def _get_container_client(self):
        if self._container_client is None:
            from azure.storage.blob import BlobServiceClient

            service = BlobServiceClient.from_connection_string(self.connection_string)
            self._container_client = service.get_container_client(self.container_name)
        return self._container_client

    def inspect(self, paths: Iterable[str]) -> BlobCheckResult:
        if not self.connection_string:
            raise BlobInspectionError("STORAGE_CONNECTION_STRING no está configurado.")
        try:
            from azure.core.exceptions import ResourceNotFoundError
        except ImportError:  # pragma: no cover - defensive fallback
            ResourceNotFoundError = ()  # type: ignore[assignment]

        container = self._get_container_client()
        for blob_path in paths:
            try:
                blob_client = container.get_blob_client(blob_path)
                props = blob_client.get_blob_properties()
                size = int(getattr(props, "size", 0) or 0)
                if size > 0:
                    return BlobCheckResult(exists=True, blob_path=blob_path, size_bytes=size)
            except ResourceNotFoundError:
                continue
            except Exception as exc:
                status_code = getattr(exc, "status_code", None)
                error_code = getattr(exc, "error_code", None)
                if status_code == 404 or error_code == "BlobNotFound":
                    continue
                raise BlobInspectionError(
                    f"No se pudo verificar el blob '{blob_path}': {type(exc).__name__}"
                ) from exc
        return BlobCheckResult(exists=False, blob_path=None, size_bytes=0)


def _acquire_reconciler_lock(cursor, timeout_ms: int) -> bool:
    cursor.execute(
        """DECLARE @r INT;
           EXEC @r = sys.sp_getapplock
                @Resource = ?,
                @LockMode = 'Exclusive',
                @LockOwner = 'Transaction',
                @LockTimeout = ?;
           SELECT @r;""",
        RECONCILER_LOCK_RESOURCE,
        int(timeout_ms),
    )
    row = cursor.fetchone()
    return bool(row is not None and int(row[0]) >= 0)


def _select_stale_candidates(
    cursor,
    *,
    analyzing_timeout_minutes: int,
    created_timeout_minutes: int,
    limit: int,
):
    cursor.execute(
        """SELECT TOP (?)
                  s.id,
                  s.external_session_id,
                  s.status,
                  s.rubric_version_id,
                  s.recording_blob_path
           FROM dbo.session s
           WHERE s.is_deleted = 0
             AND (
                 (s.status = N'analyzing' AND s.updated_at < DATEADD(MINUTE, -?, SYSUTCDATETIME()))
                 OR
                 (s.status = N'created' AND s.updated_at < DATEADD(MINUTE, -?, SYSUTCDATETIME()))
             )
           ORDER BY s.updated_at ASC, s.id ASC""",
        int(limit),
        int(analyzing_timeout_minutes),
        int(created_timeout_minutes),
    )
    return list(cursor.fetchall())


def _reconcile_analyzing_session(
    cursor,
    *,
    session_id: str,
    external_session_id: Optional[str],
    rubric_version_id: str,
    recorded_blob_path: Optional[str],
    inspect_blob: Callable[[Iterable[str]], BlobCheckResult],
    dry_run: bool,
) -> dict:
    # 1. If a current report already exists, repair status to 'completed'.
    cursor.execute(
        """SELECT TOP 1 generated_at
           FROM dbo.report
           WHERE session_id = ? AND is_current = 1
           ORDER BY generated_at DESC, id DESC""",
        session_id,
    )
    report_row = cursor.fetchone()
    if report_row is not None:
        if not dry_run:
            cursor.execute(
                """UPDATE dbo.session
                   SET status = N'completed',
                       finished_at = COALESCE(finished_at, ?, SYSUTCDATETIME()),
                       updated_at = SYSUTCDATETIME()
                   WHERE id = ? AND status = N'analyzing' AND is_deleted = 0""",
                report_row[0],
                session_id,
            )
            cursor.execute(
                """UPDATE dbo.analysis_job
                   SET status = N'completed',
                       completed_at = COALESCE(completed_at, ?, SYSUTCDATETIME()),
                       failure_reason = NULL,
                       failure_code = NULL,
                       updated_at = SYSUTCDATETIME()
                   WHERE session_id = ? AND status IN (N'running', N'processing')""",
                report_row[0],
                session_id,
            )
        return {
            "sessionId": session_id,
            "fromStatus": "analyzing",
            "toStatus": "completed",
            "reason": "report_already_persisted",
            "hasRecording": bool(recorded_blob_path),
            "blobPath": recorded_blob_path,
        }

    # 2. No report persisted -> inspect Blob Storage and transition to 'failed'.
    paths = candidate_blob_paths(session_id, external_session_id, recorded_blob_path)
    blob = inspect_blob(paths)
    is_retryable = 1 if blob.exists else 0
    failure_reason = (
        "Tiempo de espera excedido durante el análisis multimodal."
        if blob.exists
        else "Tiempo de espera excedido y no se encontró grabación válida en Storage."
    )

    if not dry_run:
        cursor.execute(
            """UPDATE dbo.session
               SET status = N'failed',
                   finished_at = SYSUTCDATETIME(),
                   updated_at = SYSUTCDATETIME(),
                   recording_blob_path = COALESCE(recording_blob_path, ?),
                   recording_uploaded_at = CASE
                       WHEN ? IS NOT NULL THEN COALESCE(recording_uploaded_at, SYSUTCDATETIME())
                       ELSE recording_uploaded_at
                   END
               WHERE id = ? AND status = N'analyzing' AND is_deleted = 0""",
            blob.blob_path,
            blob.blob_path,
            session_id,
        )
        cursor.execute(
            """UPDATE dbo.analysis_job
               SET status = N'failed',
                   failure_code = N'worker_timeout',
                   failure_reason = ?,
                   is_retryable = ?,
                   completed_at = NULL,
                   updated_at = SYSUTCDATETIME()
               WHERE session_id = ? AND status IN (N'running', N'processing')""",
            failure_reason,
            is_retryable,
            session_id,
        )
        if cursor.rowcount == 0:
            cursor.execute(
                """INSERT INTO dbo.analysis_job (
                       id, session_id, rubric_version_id, status,
                       failure_code, failure_reason, is_retryable, attempt_no,
                       started_at, created_at, updated_at
                   )
                   VALUES (
                       ?, ?, ?, N'failed',
                       N'worker_timeout', ?, ?, 1,
                       SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
                   )""",
                str(uuid.uuid4()),
                session_id,
                rubric_version_id,
                failure_reason,
                is_retryable,
            )

    return {
        "sessionId": session_id,
        "fromStatus": "analyzing",
        "toStatus": "failed",
        "reason": "worker_timeout",
        "hasRecording": blob.exists,
        "isRetryable": bool(is_retryable),
        "blobPath": blob.blob_path,
    }


def _reconcile_created_session(
    cursor,
    *,
    session_id: str,
    external_session_id: Optional[str],
    rubric_version_id: str,
    recorded_blob_path: Optional[str],
    inspect_blob: Callable[[Iterable[str]], BlobCheckResult],
    dry_run: bool,
) -> dict:
    paths = candidate_blob_paths(session_id, external_session_id, recorded_blob_path)
    blob = inspect_blob(paths)

    if blob.exists:
        failure_reason = "La grabación se subió a Storage pero la sesión no completó /finish."
        if not dry_run:
            cursor.execute(
                """UPDATE dbo.session
                   SET status = N'failed',
                       finished_at = SYSUTCDATETIME(),
                       updated_at = SYSUTCDATETIME(),
                       recording_blob_path = ?,
                       recording_uploaded_at = COALESCE(recording_uploaded_at, SYSUTCDATETIME())
                   WHERE id = ? AND status = N'created' AND is_deleted = 0""",
                blob.blob_path,
                session_id,
            )
            cursor.execute(
                """SELECT TOP 1 id FROM dbo.analysis_job
                   WHERE session_id = ?
                   ORDER BY created_at DESC, id DESC""",
                session_id,
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    """INSERT INTO dbo.analysis_job (
                           id, session_id, rubric_version_id, status,
                           failure_code, failure_reason, is_retryable, attempt_no,
                           started_at, created_at, updated_at
                       )
                       VALUES (
                           ?, ?, ?, N'failed',
                           N'upload_unfinalized', ?, 1, 1,
                           SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
                       )""",
                    str(uuid.uuid4()),
                    session_id,
                    rubric_version_id,
                    failure_reason,
                )
        return {
            "sessionId": session_id,
            "fromStatus": "created",
            "toStatus": "failed",
            "reason": "upload_unfinalized",
            "hasRecording": True,
            "isRetryable": True,
            "blobPath": blob.blob_path,
        }

    # Confirmed absent in Blob Storage -> close as 'cancelled' and release pending schedule link.
    if not dry_run:
        cursor.execute(
            """UPDATE dbo.session
               SET status = N'cancelled',
                   finished_at = SYSUTCDATETIME(),
                   updated_at = SYSUTCDATETIME(),
                   idempotency_key = CASE
                       WHEN idempotency_key LIKE N'schedule:%' THEN NULL
                       ELSE idempotency_key
                   END
               WHERE id = ? AND status = N'created' AND is_deleted = 0""",
            session_id,
        )
        cursor.execute(
            """UPDATE dbo.schedule
               SET session_id = NULL,
                   updated_at = SYSUTCDATETIME()
               WHERE session_id = ? AND status = N'scheduled'""",
            session_id,
        )
    return {
        "sessionId": session_id,
        "fromStatus": "created",
        "toStatus": "cancelled",
        "reason": "stale_created_without_recording",
        "hasRecording": False,
        "isRetryable": False,
        "blobPath": None,
    }


def reconcile_stale_sessions(
    cursor,
    *,
    blob_inspector: Optional[Callable[[Iterable[str]], BlobCheckResult]] = None,
    storage_connection_string: Optional[str] = None,
    container_name: Optional[str] = None,
    analyzing_timeout_minutes: int = DEFAULT_ANALYZING_TIMEOUT_MINUTES,
    created_timeout_minutes: int = DEFAULT_CREATED_TIMEOUT_MINUTES,
    limit: int = DEFAULT_BATCH_LIMIT,
    lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
    dry_run: bool = False,
) -> dict:
    """Reconcile stale ``analyzing`` and ``created`` sessions on-demand.

    Caller owns the transaction (commit or rollback). Uses ``sp_getapplock``
    so concurrent Master page loads never race against each other.
    """
    if analyzing_timeout_minutes < 1:
        raise ValueError("analyzing_timeout_minutes debe ser >= 1.")
    if created_timeout_minutes < 1:
        raise ValueError("created_timeout_minutes debe ser >= 1.")
    if limit < 1 or limit > 1000:
        raise ValueError("limit debe estar entre 1 y 1000.")

    if blob_inspector is None:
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
        inspector = AzureBlobInspector(conn_str, container)
        inspect_blob = inspector.inspect
    else:
        inspect_blob = blob_inspector

    summary = {
        "dryRun": bool(dry_run),
        "skipped": False,
        "skipReason": None,
        "scanned": 0,
        "repairedToCompleted": 0,
        "markedFailed": 0,
        "markedCancelled": 0,
        "errored": 0,
        "changes": [],
        "errors": [],
    }

    if not dry_run:
        cursor.execute("IF @@TRANCOUNT = 0 BEGIN TRANSACTION;")
        if not _acquire_reconciler_lock(cursor, lock_timeout_ms):
            summary["skipped"] = True
            summary["skipReason"] = "already_running"
            return summary

    candidates = _select_stale_candidates(
        cursor,
        analyzing_timeout_minutes=analyzing_timeout_minutes,
        created_timeout_minutes=created_timeout_minutes,
        limit=limit,
    )
    summary["scanned"] = len(candidates)

    for row in candidates:
        session_id = str(row[0])
        external_session_id = str(row[1]) if row[1] else None
        rubric_version_id = str(row[3])
        recorded_blob_path = str(row[4]) if row[4] else None

        # Lock and re-read current status to avoid racing with an active worker or cancel request.
        if not dry_run:
            cursor.execute(
                """SELECT status, recording_blob_path
                   FROM dbo.session WITH (UPDLOCK, HOLDLOCK)
                   WHERE id = ? AND is_deleted = 0""",
                session_id,
            )
            locked = cursor.fetchone()
            if locked is None:
                continue
            current_status = str(locked[0]).lower()
            recorded_blob_path = str(locked[1]) if locked[1] else recorded_blob_path
        else:
            current_status = str(row[2]).lower()

        if current_status not in ("analyzing", "created"):
            continue

        try:
            if current_status == "analyzing":
                change = _reconcile_analyzing_session(
                    cursor,
                    session_id=session_id,
                    external_session_id=external_session_id,
                    rubric_version_id=rubric_version_id,
                    recorded_blob_path=recorded_blob_path,
                    inspect_blob=inspect_blob,
                    dry_run=dry_run,
                )
            else:
                change = _reconcile_created_session(
                    cursor,
                    session_id=session_id,
                    external_session_id=external_session_id,
                    rubric_version_id=rubric_version_id,
                    recorded_blob_path=recorded_blob_path,
                    inspect_blob=inspect_blob,
                    dry_run=dry_run,
                )
        except BlobInspectionError as exc:
            logger.warning("Reconciliación omitida para sesión %s: %s", session_id, exc)
            summary["errored"] += 1
            summary["errors"].append({"sessionId": session_id, "error": str(exc)})
            continue

        summary["changes"].append(change)
        target = change["toStatus"]
        if target == "completed":
            summary["repairedToCompleted"] += 1
        elif target == "failed":
            summary["markedFailed"] += 1
        elif target == "cancelled":
            summary["markedCancelled"] += 1

    return summary
