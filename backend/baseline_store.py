"""Multi-tenant SQL store for per-session body baseline calibration records."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from typing import Any, Iterable, Optional

import baseline_migration
import master_topics as master_store
import sql_ids

logger = logging.getLogger("voxready.baseline_store")

BASELINE_BLOB_PREFIX = "baselines/"
BASELINE_MAX_SIZE_BYTES = 26_214_400  # 25 MiB (a 25-30s WebM clip is typically 2-6 MiB)
BASELINE_ALLOWED_STATUSES = set(baseline_migration.BASELINE_ALLOWED_STATUSES)
BASELINE_ALLOWED_QUALITIES = set(baseline_migration.BASELINE_ALLOWED_QUALITIES)


def baseline_blob_path(session_id: str) -> str:
    """Return canonical lowercase temporary blob path for a session baseline clip."""
    canonical = sql_ids.canonical_identifier(session_id)
    if not canonical or "/" in canonical or "\\" in canonical or ".." in canonical:
        raise ValueError("Identificador de sesión inválido para línea base.")
    return f"{BASELINE_BLOB_PREFIX}{canonical}.webm"


def _iso_utc(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    text = str(value).strip()
    return text or None


def _parse_json_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        parsed = json.loads(str(raw))
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _parse_json_dict(raw: Any) -> Optional[dict[str, Any]]:
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _is_missing_baseline_table(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "session_body_baseline" in msg and ("invalid object name" in msg or "42s02" in msg)


def _format_baseline_row(row: Any) -> dict[str, Any]:
    return {
        "id": sql_ids.canonical_identifier(row[0]),
        "sessionId": sql_ids.canonical_identifier(row[1]),
        "clientId": sql_ids.canonical_identifier(row[2]),
        "status": str(row[3]),
        "qualityStatus": str(row[4]) if row[4] else None,
        "durationSeconds": float(row[5]) if row[5] is not None else None,
        "framesAnalyzed": int(row[6]) if row[6] is not None else None,
        "visibleZones": _parse_json_list(row[7]),
        "excludedZones": _parse_json_list(row[8]),
        "baselineMetrics": _parse_json_dict(row[9]),
        "errorMessage": str(row[10]) if row[10] else None,
        "createdAt": _iso_utc(row[11]),
        "updatedAt": _iso_utc(row[12]),
    }


def get_session_baseline(
    conn_str: Optional[str],
    session_uuid: str,
    client_id: str,
) -> Optional[dict[str, Any]]:
    """Fetch the body baseline record for a session within its tenant."""
    if not conn_str:
        return None
    s_id = sql_ids.canonical_identifier(session_uuid)
    c_id = sql_ids.canonical_identifier(client_id)
    try:
        with master_store.database(conn_str) as cursor:
            cursor.execute(
                """
                SELECT id, session_id, client_id, status, quality_status,
                       duration_sec, frames_analyzed, visible_zones_json,
                       excluded_zones_json, baseline_metrics_json, error_message,
                       created_at, updated_at
                FROM dbo.session_body_baseline
                WHERE session_id = ? AND client_id = ?
                """,
                s_id,
                c_id,
            )
            row = cursor.fetchone()
            return _format_baseline_row(row) if row else None
    except Exception as exc:
        if _is_missing_baseline_table(exc):
            logger.info("Tabla dbo.session_body_baseline aún no migrada; devolviendo None.")
            return None
        raise


def upsert_session_baseline(
    conn_str: Optional[str],
    *,
    session_uuid: str,
    client_id: str,
    status: str,
    quality_status: Optional[str] = None,
    duration_sec: Optional[float] = None,
    frames_analyzed: Optional[int] = None,
    visible_zones: Optional[Iterable[str]] = None,
    excluded_zones: Optional[Iterable[str]] = None,
    baseline_metrics: Optional[dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically insert or update a session's body baseline row."""
    clean_status = str(status or "").strip().lower()
    if clean_status not in BASELINE_ALLOWED_STATUSES:
        raise ValueError(f"Estado de línea base inválido: {status!r}")

    clean_quality: Optional[str] = None
    if quality_status is not None:
        candidate_q = str(quality_status).strip().lower()
        if candidate_q not in BASELINE_ALLOWED_QUALITIES:
            raise ValueError(f"Calidad de línea base inválida: {quality_status!r}")
        clean_quality = candidate_q

    s_id = sql_ids.canonical_identifier(session_uuid)
    c_id = sql_ids.canonical_identifier(client_id)
    vis_list = [str(z) for z in (visible_zones or [])]
    exc_list = [str(z) for z in (excluded_zones or [])]
    vis_json = json.dumps(vis_list, ensure_ascii=False) if visible_zones is not None else None
    exc_json = json.dumps(exc_list, ensure_ascii=False) if excluded_zones is not None else None
    metrics_json = json.dumps(baseline_metrics, ensure_ascii=False) if baseline_metrics is not None else None
    clean_error = str(error_message).strip()[:500] if error_message else None

    fallback_payload = {
        "sessionId": s_id,
        "clientId": c_id,
        "status": clean_status,
        "qualityStatus": clean_quality,
        "durationSeconds": float(duration_sec) if duration_sec is not None else None,
        "framesAnalyzed": int(frames_analyzed) if frames_analyzed is not None else None,
        "visibleZones": vis_list,
        "excludedZones": exc_list,
        "baselineMetrics": baseline_metrics,
        "errorMessage": clean_error,
        "updatedAt": _iso_utc(datetime.now(timezone.utc)),
    }
    if not conn_str:
        return fallback_payload

    try:
        with master_store.database(conn_str) as cursor:
            cursor.execute(
                """
                MERGE dbo.session_body_baseline WITH (HOLDLOCK) AS target
                USING (SELECT ? AS session_id, ? AS client_id) AS source
                   ON target.session_id = source.session_id
                WHEN MATCHED AND target.client_id = source.client_id THEN
                    UPDATE SET
                        status = ?,
                        quality_status = ?,
                        duration_sec = ?,
                        frames_analyzed = ?,
                        visible_zones_json = ?,
                        excluded_zones_json = ?,
                        baseline_metrics_json = ?,
                        error_message = ?,
                        updated_at = SYSUTCDATETIME()
                WHEN NOT MATCHED THEN
                    INSERT (
                        id, session_id, client_id, status, quality_status,
                        duration_sec, frames_analyzed, visible_zones_json,
                        excluded_zones_json, baseline_metrics_json, error_message,
                        created_at, updated_at
                    )
                    VALUES (
                        NEWID(), source.session_id, source.client_id, ?, ?,
                        ?, ?, ?, ?, ?, ?, SYSUTCDATETIME(), SYSUTCDATETIME()
                    );
                """,
                s_id,
                c_id,
                clean_status,
                clean_quality,
                duration_sec,
                frames_analyzed,
                vis_json,
                exc_json,
                metrics_json,
                clean_error,
                clean_status,
                clean_quality,
                duration_sec,
                frames_analyzed,
                vis_json,
                exc_json,
                metrics_json,
                clean_error,
            )
            cursor.execute(
                """
                SELECT id, session_id, client_id, status, quality_status,
                       duration_sec, frames_analyzed, visible_zones_json,
                       excluded_zones_json, baseline_metrics_json, error_message,
                       created_at, updated_at
                FROM dbo.session_body_baseline
                WHERE session_id = ? AND client_id = ?
                """,
                s_id,
                c_id,
            )
            row = cursor.fetchone()
            return _format_baseline_row(row) if row else fallback_payload
    except Exception as exc:
        if _is_missing_baseline_table(exc):
            logger.warning("Tabla dbo.session_body_baseline no existe aún en SQL; degradando sin bloquear sesión.")
            return fallback_payload
        raise
