"""Versioned UK GDPR retention policy persistence and playback access evaluation."""

from datetime import datetime, timedelta, timezone
import json
import re
import uuid
from typing import Optional

from retention_migration import (
    RETENTION_ALLOWED_KEEP,
    RETENTION_MAX_TERM_DAYS,
    RETENTION_MIN_TERM_DAYS,
)

DEFAULT_POLICY_VERSION = "1.0"
DEFAULT_RETENTION_KEEP = "full_recording"
DEFAULT_RETENTION_TERM_DAYS = 30


class RetentionProblem(Exception):
    """RFC 7807 Problem Details error for retention policy and playback availability."""

    def __init__(
        self,
        status: int,
        title: str,
        detail: str,
        *,
        extra: Optional[dict] = None,
    ):
        super().__init__(detail)
        self.status = int(status)
        self.title = str(title)
        self.detail = str(detail)
        self.extra = dict(extra or {})

    def to_payload(self) -> dict:
        payload = {
            "type": "about:blank",
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
        }
        payload.update(self.extra)
        return payload


def _as_utc(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def _iso_utc(value) -> Optional[str]:
    dt = _as_utc(value)
    if dt is None:
        return None
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_retention_input(keep: str, term_days: Optional[int]) -> tuple[str, Optional[int]]:
    """Validate and normalize retention keep mode and term_days."""
    normalized_keep = str(keep or "").strip().lower()
    if normalized_keep not in RETENTION_ALLOWED_KEEP:
        raise RetentionProblem(
            400,
            "invalid_retention_policy",
            "El modo de retención debe ser 'full_recording' o 'metrics_only'.",
        )

    if normalized_keep == "full_recording":
        if (
            term_days is None
            or isinstance(term_days, bool)
            or not isinstance(term_days, int)
            or term_days < RETENTION_MIN_TERM_DAYS
            or term_days > RETENTION_MAX_TERM_DAYS
        ):
            raise RetentionProblem(
                400,
                "invalid_retention_term_days",
                f"Cuando se conserva la grabación completa, termDays debe ser un entero entre {RETENTION_MIN_TERM_DAYS} y {RETENTION_MAX_TERM_DAYS} días.",
            )
        return normalized_keep, int(term_days)

    if term_days is not None:
        raise RetentionProblem(
            400,
            "invalid_retention_term_days",
            "Cuando la política es 'metrics_only', termDays debe ser nulo.",
        )
    return normalized_keep, None


def _next_version_label(
    existing_labels: list[str],
    *,
    keep: str,
    term_days: Optional[int],
) -> str:
    cleaned = [str(label).strip() for label in existing_labels if str(label or "").strip()]
    if not cleaned:
        if keep == DEFAULT_RETENTION_KEEP and term_days == DEFAULT_RETENTION_TERM_DAYS:
            return DEFAULT_POLICY_VERSION
        return "2.0"

    existing_set = {label.lower() for label in cleaned}
    majors = []
    for label in cleaned:
        match = re.search(r"(\d+)", label)
        if match:
            majors.append(int(match.group(1)))
    next_major = max(majors, default=1) + 1
    candidate = f"{next_major}.0"
    while candidate.lower() in existing_set:
        next_major += 1
        candidate = f"{next_major}.0"
    return candidate


def _require_active_client(cursor, client_id) -> tuple[str, str]:
    cursor.execute(
        """SELECT id, name
           FROM dbo.client
           WHERE id = ? AND is_deleted = 0""",
        str(client_id),
    )
    row = cursor.fetchone()
    if not row:
        raise RetentionProblem(404, "client_not_found", "Empresa no encontrada.")
    return str(row[0]), str(row[1])


def get_effective_policy(cursor, client_id: str) -> dict:
    """Return active retention policy for client_id or the implicit platform default."""
    cursor.execute(
        """SELECT TOP 1 version_label, keep, term_days
           FROM dbo.retention_policy
           WHERE client_id = ? AND is_current = 1
           ORDER BY effective_from DESC""",
        str(client_id),
    )
    row = cursor.fetchone()
    if not row:
        return {
            "version": DEFAULT_POLICY_VERSION,
            "keep": DEFAULT_RETENTION_KEEP,
            "termDays": DEFAULT_RETENTION_TERM_DAYS,
        }
    return {
        "version": str(row[0]).strip(),
        "keep": str(row[1]).strip(),
        "termDays": int(row[2]) if row[2] is not None else None,
    }


def get_client_retention_policy(cursor, client_id) -> dict:
    """Return current policy (or platform default) and auditable version history for a client."""
    resolved_client_id, client_name = _require_active_client(cursor, client_id)
    cursor.execute(
        """SELECT rp.id, rp.version_label, rp.keep, rp.term_days,
                  rp.is_current, rp.effective_from, rp.created_by,
                  u.display_name, u.email
           FROM dbo.retention_policy rp
           LEFT JOIN dbo.app_user u ON u.id = rp.created_by
           WHERE rp.client_id = ?
           ORDER BY rp.is_current DESC, rp.effective_from DESC, rp.created_at DESC""",
        resolved_client_id,
    )
    rows = cursor.fetchall()

    history = []
    current = None
    for row in rows:
        item = {
            "id": str(row[0]),
            "version": str(row[1]).strip(),
            "keep": str(row[2]).strip(),
            "termDays": int(row[3]) if row[3] is not None else None,
            "isCurrent": bool(row[4]),
            "effectiveFrom": _iso_utc(row[5]),
            "createdBy": str(row[6]) if row[6] is not None else None,
            "createdByName": str(row[7]).strip() if row[7] else None,
            "createdByEmail": str(row[8]).strip() if row[8] else None,
        }
        history.append(item)
        if item["isCurrent"] and current is None:
            current = {
                "id": item["id"],
                "version": item["version"],
                "keep": item["keep"],
                "termDays": item["termDays"],
                "effectiveFrom": item["effectiveFrom"],
                "isDefault": False,
            }

    if current is None:
        current = {
            "id": None,
            "version": DEFAULT_POLICY_VERSION,
            "keep": DEFAULT_RETENTION_KEEP,
            "termDays": DEFAULT_RETENTION_TERM_DAYS,
            "effectiveFrom": None,
            "isDefault": True,
        }

    return {
        "clientId": resolved_client_id,
        "clientName": client_name,
        "current": current,
        "history": history,
    }


def _record_policy_audit_event(
    cursor,
    *,
    client_id: str,
    actor_user_id: str,
    policy_id: str,
    previous_version: str,
    new_version: str,
    keep: str,
    term_days: Optional[int],
) -> None:
    detail = {
        "keep": keep,
        "previousVersion": previous_version,
        "termDays": term_days,
        "version": new_version,
    }
    cursor.execute(
        """INSERT INTO dbo.audit_event (
               id, client_id, actor_user_id, event_type, entity_type, entity_id,
               detail_json, occurred_at, created_at, updated_at
           )
           VALUES (
               NEWID(), ?, ?, N'retention_policy_updated', N'retention_policy', ?,
               ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        client_id,
        actor_user_id,
        policy_id,
        json.dumps(detail, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
    )


def update_client_retention_policy(
    cursor,
    client_id,
    *,
    actor_user_id: str,
    keep: str,
    term_days: Optional[int],
) -> dict:
    """Atomically deactivate prior policy, insert a new auditable version, and log audit_event."""
    normalized_keep, normalized_days = validate_retention_input(keep, term_days)
    resolved_client_id, _client_name = _require_active_client(cursor, client_id)

    cursor.execute(
        """SELECT id, version_label, keep, term_days, is_current
           FROM dbo.retention_policy WITH (UPDLOCK, HOLDLOCK)
           WHERE client_id = ?
           ORDER BY effective_from DESC, created_at DESC""",
        resolved_client_id,
    )
    existing_rows = cursor.fetchall()
    existing_labels = [str(row[1]).strip() for row in existing_rows]
    active_row = next((row for row in existing_rows if bool(row[4])), None)

    if active_row is not None:
        active_keep = str(active_row[2]).strip()
        active_days = int(active_row[3]) if active_row[3] is not None else None
        if active_keep == normalized_keep and active_days == normalized_days:
            payload = get_client_retention_policy(cursor, resolved_client_id)
            payload["changed"] = False
            return payload

    previous_version = (
        str(active_row[1]).strip() if active_row is not None else DEFAULT_POLICY_VERSION
    )
    next_version = _next_version_label(
        existing_labels,
        keep=normalized_keep,
        term_days=normalized_days,
    )

    if active_row is not None:
        cursor.execute(
            """UPDATE dbo.retention_policy
               SET is_current = 0,
                   updated_at = SYSUTCDATETIME()
               WHERE client_id = ? AND is_current = 1""",
            resolved_client_id,
        )

    new_policy_id = str(uuid.uuid4())
    cursor.execute(
        """INSERT INTO dbo.retention_policy (
               id, client_id, keep, term_days, version_label,
               is_current, effective_from, created_by, created_at, updated_at
           )
           VALUES (?, ?, ?, ?, ?, 1, SYSUTCDATETIME(), ?, SYSUTCDATETIME(), SYSUTCDATETIME())""",
        new_policy_id,
        resolved_client_id,
        normalized_keep,
        normalized_days,
        next_version,
        str(actor_user_id),
    )

    _record_policy_audit_event(
        cursor,
        client_id=resolved_client_id,
        actor_user_id=str(actor_user_id),
        policy_id=new_policy_id,
        previous_version=previous_version,
        new_version=next_version,
        keep=normalized_keep,
        term_days=normalized_days,
    )

    payload = get_client_retention_policy(cursor, resolved_client_id)
    payload["changed"] = True
    return payload


def evaluate_recording_access(
    cursor,
    session_uuid: str,
    *,
    now: Optional[datetime] = None,
) -> dict:
    """Evaluate whether a session recording may be played back under UK GDPR minimization.

    Applies the most restrictive rule between the client's current active
    retention policy and the immutable consent snapshot stored in ``dbo.consent``.
    """
    cursor.execute(
        """SELECT s.client_id, s.finished_at, s.recording_uploaded_at, s.created_at
           FROM dbo.session s
           WHERE s.id = ? AND s.is_deleted = 0""",
        str(session_uuid),
    )
    session_row = cursor.fetchone()
    if not session_row:
        raise RetentionProblem(404, "session_not_found", "Sesión no encontrada.")

    client_id = str(session_row[0])
    reference_dt = _as_utc(session_row[1] or session_row[2] or session_row[3])

    cursor.execute(
        """SELECT TOP 1 policy_version, retention_keep, retention_term_days
           FROM dbo.consent
           WHERE session_id = ?
             AND accept_recording = 1
             AND acknowledge_deletion = 1
           ORDER BY consented_at DESC""",
        str(session_uuid),
    )
    consent_row = cursor.fetchone()
    current_policy = get_effective_policy(cursor, client_id)

    current_keep = current_policy["keep"]
    current_term = current_policy["termDays"]
    consent_keep = str(consent_row[1]).strip() if consent_row and consent_row[1] else None
    consent_term = (
        int(consent_row[2])
        if consent_row and consent_row[2] is not None
        else None
    )

    if current_keep == "metrics_only" or consent_keep == "metrics_only":
        return {
            "allowed": False,
            "reason": "metrics_only",
            "expiresAt": None,
            "effectivePolicy": {
                "version": current_policy["version"],
                "keep": "metrics_only",
                "termDays": None,
            },
        }

    candidate_terms = [
        days
        for days in (current_term, consent_term)
        if isinstance(days, int) and days > 0
    ]
    effective_term_days = (
        min(candidate_terms) if candidate_terms else DEFAULT_RETENTION_TERM_DAYS
    )
    effective_policy = {
        "version": current_policy["version"],
        "keep": "full_recording",
        "termDays": effective_term_days,
    }

    if reference_dt is None:
        return {
            "allowed": True,
            "reason": "available",
            "expiresAt": None,
            "effectivePolicy": effective_policy,
        }

    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    expires_dt = reference_dt + timedelta(days=effective_term_days)
    expires_iso = _iso_utc(expires_dt)

    if now_utc > expires_dt:
        return {
            "allowed": False,
            "reason": "expired",
            "expiresAt": expires_iso,
            "effectivePolicy": effective_policy,
        }

    return {
        "allowed": True,
        "reason": "available",
        "expiresAt": expires_iso,
        "effectivePolicy": effective_policy,
    }
