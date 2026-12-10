"""Auditable UK GDPR biometric consent persistence and enforcement for Azure SQL."""

from datetime import datetime, timezone
import hashlib
import json
import uuid
from typing import Optional

import master_topics as store
import spokesperson_store

DEFAULT_POLICY_VERSION = "1.0"
DEFAULT_RETENTION_KEEP = "full_recording"
DEFAULT_RETENTION_TERM_DAYS = 30
MAX_POLICY_VERSION_LEN = 50
MAX_USER_AGENT_LEN = 300


class ConsentProblem(Exception):
    """RFC 7807 Problem Details error for biometric consent and recording guards."""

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


def _iso_utc(value) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        else:
            value = value.astimezone(timezone.utc)
        return value.isoformat(timespec="seconds").replace("+00:00", "Z")
    return str(value)


def _hash_ip(raw_ip: Optional[str]) -> Optional[str]:
    cleaned = (raw_ip or "").strip()
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def _truncate_user_agent(raw_ua: Optional[str]) -> Optional[str]:
    cleaned = (raw_ua or "").strip()
    if not cleaned:
        return None
    return cleaned[:MAX_USER_AGENT_LEN]


def _current_retention_policy(cursor, client_id: str) -> dict:
    cursor.execute(
        """SELECT TOP 1 version_label, keep, term_days
           FROM dbo.retention_policy
           WHERE client_id = ? AND is_current = 1
           ORDER BY effective_from DESC""",
        client_id,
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


def _record_audit_event(
    cursor,
    *,
    client_id: str,
    actor_user_id: str,
    consent_id: str,
    session_id: str,
    policy_version: str,
    retention_keep: str,
    retention_term_days: Optional[int],
) -> None:
    detail = {
        "policyVersion": policy_version,
        "retentionKeep": retention_keep,
        "retentionTermDays": retention_term_days,
        "sessionId": session_id,
    }
    cursor.execute(
        """INSERT INTO dbo.audit_event (
               id, client_id, actor_user_id, event_type, entity_type, entity_id,
               detail_json, occurred_at, created_at, updated_at
           )
           VALUES (
               NEWID(), ?, ?, N'session_consent_granted', N'consent', ?,
               ?, SYSUTCDATETIME(), SYSUTCDATETIME(), SYSUTCDATETIME()
           )""",
        client_id,
        actor_user_id,
        consent_id,
        json.dumps(detail, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
    )


def record_consent(
    connection_string: str,
    claims: dict,
    session_id: str,
    *,
    accept_recording: Optional[bool],
    acknowledge_deletion: Optional[bool],
    policy_version: Optional[str],
    client_ip: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> dict:
    """Validate and atomically persist UK GDPR consent and transition session to 'consented'."""
    if accept_recording is not True or acknowledge_deletion is not True:
        raise ConsentProblem(
            400,
            "consent_incomplete",
            "Debes aceptar la grabación biométrica y reconocer el derecho de borrado para continuar.",
        )

    cleaned_version = (policy_version or "").strip()
    if not cleaned_version or len(cleaned_version) > MAX_POLICY_VERSION_LEN:
        raise ConsentProblem(
            400,
            "consent_incomplete",
            "Debes indicar una versión válida de la política de retención.",
        )

    with store.database(connection_string) as cursor:
        profile = store.resolve_user(cursor, claims)
        owned = spokesperson_store.owned_session(cursor, profile, session_id)
        internal_session_id = str(owned[0])

        cursor.execute(
            """SELECT id, status, external_session_id
               FROM dbo.session WITH (UPDLOCK, HOLDLOCK)
               WHERE id = ? AND user_id = ? AND client_id = ? AND is_deleted = 0""",
            internal_session_id,
            profile["id"],
            profile["client_id"],
        )
        locked = cursor.fetchone()
        if locked is None:
            raise ConsentProblem(404, "session_not_found", "Sesión no encontrada.")

        current_status = str(locked[1] or "").lower()
        public_session_id = str(locked[2] or locked[0])
        policy = _current_retention_policy(cursor, profile["client_id"])

        if cleaned_version != policy["version"]:
            raise ConsentProblem(
                409,
                "policy_version_changed",
                f"La política de retención cambió a la versión {policy['version']}. Revisa y acepta nuevamente.",
            )

        if current_status == "consented":
            cursor.execute(
                """SELECT id, policy_version, consented_at
                   FROM dbo.consent
                   WHERE session_id = ? AND accept_recording = 1 AND acknowledge_deletion = 1""",
                internal_session_id,
            )
            existing = cursor.fetchone()
            if existing is not None:
                if str(existing[1]).strip() != policy["version"]:
                    raise ConsentProblem(
                        409,
                        "policy_version_changed",
                        f"La política de retención cambió a la versión {policy['version']}.",
                    )
                return {
                    "sessionId": public_session_id,
                    "status": "consented",
                    "consentId": str(existing[0]),
                    "consentedAt": _iso_utc(existing[2]),
                    "policyVersion": str(existing[1]).strip(),
                }
            raise ConsentProblem(
                409,
                "invalid_state",
                "La sesión figura consentida pero carece de registro auditable de consentimiento.",
            )

        if current_status != "created":
            raise ConsentProblem(
                409,
                "invalid_state",
                f"No se puede registrar consentimiento para una sesión en estado '{current_status}'.",
            )

        consent_id = str(uuid.uuid4())
        consented_at = datetime.now(timezone.utc)
        consented_at_sql = consented_at.replace(tzinfo=None)

        cursor.execute(
            """INSERT INTO dbo.consent (
                   id, session_id, user_id, client_id,
                   accept_recording, acknowledge_deletion,
                   policy_version, retention_keep, retention_term_days,
                   consented_at, ip_hash, user_agent
               )
               VALUES (?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?)""",
            consent_id,
            internal_session_id,
            profile["id"],
            profile["client_id"],
            policy["version"],
            policy["keep"],
            policy["termDays"],
            consented_at_sql,
            _hash_ip(client_ip),
            _truncate_user_agent(user_agent),
        )

        _record_audit_event(
            cursor,
            client_id=profile["client_id"],
            actor_user_id=profile["id"],
            consent_id=consent_id,
            session_id=internal_session_id,
            policy_version=policy["version"],
            retention_keep=policy["keep"],
            retention_term_days=policy["termDays"],
        )

        cursor.execute(
            """UPDATE dbo.session
               SET status = N'consented',
                   updated_at = SYSUTCDATETIME()
               WHERE id = ? AND user_id = ? AND client_id = ?
                 AND is_deleted = 0 AND status = N'created'""",
            internal_session_id,
            profile["id"],
            profile["client_id"],
        )
        if cursor.rowcount != 1:
            raise ConsentProblem(
                409,
                "invalid_state",
                "La sesión cambió de estado mientras se registraba el consentimiento.",
            )

        return {
            "sessionId": public_session_id,
            "status": "consented",
            "consentId": consent_id,
            "consentedAt": _iso_utc(consented_at),
            "policyVersion": policy["version"],
        }


def has_recorded_consent(cursor, session_uuid: str) -> bool:
    """Return True iff an auditable complete consent row exists for session_uuid."""
    cursor.execute(
        """SELECT TOP 1 id
           FROM dbo.consent
           WHERE session_id = ?
             AND accept_recording = 1
             AND acknowledge_deletion = 1""",
        session_uuid,
    )
    return cursor.fetchone() is not None


def require_recorded_consent(connection_string: str, session_uuid: str) -> None:
    """Raise 409 consent_required if SQL is configured and no complete consent row exists."""
    if not connection_string:
        return
    with store.database(connection_string) as cursor:
        if not has_recorded_consent(cursor, session_uuid):
            raise ConsentProblem(
                409,
                "consent_required",
                "No se puede grabar sin un consentimiento biométrico previo registrado.",
            )
