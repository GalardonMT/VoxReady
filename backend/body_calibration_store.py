"""Persist only validated reference aggregates within the owning account."""

import json
from hashlib import sha256
from datetime import timezone
from time import time
from uuid import UUID, uuid4

from fastapi import HTTPException

import master_topics as store
import spokesperson_store
import user_directory
import consent_store
import retention_store
from body_calibration_receipt import EvaluationScope, RecheckData, ReferenceData, VerifiedEvaluation


NOTICE_VERSION = "body-calibration-v1"
CAPTURE_LEASE_SECONDS = 105
REFERENCE_COLUMNS = "id,revision,created_at,reference_json,source_session_id"
BODY_CONTRACT_VERSION = "body-reference-v1"
SCORING_VERSION = "continuity-draft-v1"
UNAVAILABLE_REASONS = {"user_skipped", "insufficient_quality", "vision_unavailable", "incompatible_extractor"}
BINDING_COLUMNS = ("session_id,reference_id,action,contract_version,scoring_version,result_json,"
                   "idempotency_key,request_digest,created_at")


def _problem(status, code, title):
    return HTTPException(status, {"code": code, "message": title})


def _account(cursor, claims):
    profile = store.resolve_user(cursor, claims)
    if profile["role"] != "spokesperson":
        raise _problem(403, "BODY_ROLE_REQUIRED", "Se requiere una cuenta de vocero.")
    user_directory.require_active_account(cursor, profile)
    store.require_active_company(cursor, profile)
    return str(UUID(profile["id"])), str(UUID(profile["client_id"]))


def _account_lock(cursor, user_id, client_id):
    cursor.execute("""IF @@TRANCOUNT=0 BEGIN TRANSACTION;
        DECLARE @result INT;
        EXEC @result=sys.sp_getapplock @Resource=?, @LockMode='Exclusive',
            @LockOwner='Transaction', @LockTimeout=5000;
        IF @result<0 THROW 51000,'No se pudo bloquear la referencia corporal.',1;""",
        f"voxready-body:{client_id}:{user_id}")


def _session_context(cursor, claims, session_id, *, lock=False):
    user_id, client_id = _account(cursor, claims)
    if lock:
        _account_lock(cursor, user_id, client_id)
    session = spokesperson_store.owned_session(cursor, {"id": user_id, "client_id": client_id}, session_id, lock=lock)
    if str(session[2]).lower() != "consented":
        raise _problem(409, "BODY_SESSION_CLOSED", "La sesión ya no acepta calibraciones.")
    if not consent_store.has_recorded_consent(cursor, str(UUID(str(session[0])))):
        raise _problem(409, "CONSENT_REQUIRED", "Confirma el consentimiento de grabación antes de calibrar.")
    policy = retention_store.get_effective_policy(cursor, client_id)
    return user_id, client_id, str(UUID(str(session[0]))), policy["version"]


def _scope(cursor, claims, session_id, *, lock=False):
    user_id, client_id, canonical, policy_version = _session_context(cursor, claims, session_id, lock=lock)
    row = cursor.execute("""SELECT id FROM dbo.session_body_consent
        WHERE session_id=? AND client_id=? AND user_id=? AND policy_version=? AND notice_version=?""",
        canonical, client_id, user_id, policy_version, NOTICE_VERSION).fetchone()
    if row is None:
        raise _problem(409, "CONSENT_REQUIRED", "Confirma el aviso de calibración antes de usar la cámara.")
    return EvaluationScope(user_id=user_id, client_id=client_id, session_id=canonical, consent_id=str(row[0]))


def record_consent(connection_string, claims, session_id, *, policy_version, notice_version):
    with store.database(connection_string) as cursor:
        user_id, client_id, canonical, current_policy = _session_context(cursor, claims, session_id, lock=True)
        if policy_version != current_policy or notice_version != NOTICE_VERSION:
            raise _problem(409, "CONSENT_REQUIRED", "La política o el aviso de calibración cambió.")
        row = cursor.execute("""SELECT id,accepted_at FROM dbo.session_body_consent
            WHERE session_id=? AND client_id=? AND user_id=? AND policy_version=? AND notice_version=?""",
            canonical, client_id, user_id, current_policy, NOTICE_VERSION).fetchone()
        if row is None:
            row = cursor.execute("""INSERT INTO dbo.session_body_consent
                (id,session_id,client_id,user_id,policy_version,notice_version)
                OUTPUT inserted.id,inserted.accepted_at VALUES(?,?,?,?,?,?)""",
                str(uuid4()), canonical, client_id, user_id, current_policy, NOTICE_VERSION).fetchone()
        return {"bodyCalibrationConsentId": str(row[0]), "bodyCalibrationNoticeVersion": NOTICE_VERSION,
                "consentedAt": row[1].replace(tzinfo=timezone.utc).isoformat()}


def authorize_capture(connection_string, claims, session_id, lease_id=None):
    with store.database(connection_string) as cursor:
        scope = _scope(cursor, claims, session_id)
        _ensure_unbound(cursor, scope.session_id)
        if lease_id is not None and not cursor.execute("""SELECT 1 FROM dbo.body_capture_lease
                WHERE client_id=? AND user_id=? AND lease_id=? AND expires_at>SYSUTCDATETIME()""",
                scope.client_id, scope.user_id, lease_id).fetchone():
            raise _problem(409, "BODY_CAPTURE_EXPIRED", "El turno de calibración caducó. Vuelve a intentarlo.")
        return scope


def acquire_capture(connection_string, claims, session_id):
    with store.database(connection_string) as cursor:
        scope = _scope(cursor, claims, session_id, lock=True)
        _ensure_unbound(cursor, scope.session_id)
        lease_id = str(uuid4())
        cursor.execute("""DELETE FROM dbo.body_capture_lease
            WHERE client_id=? AND user_id=? AND expires_at<=SYSUTCDATETIME()""", scope.client_id, scope.user_id)
        if cursor.execute("SELECT 1 FROM dbo.body_capture_lease WHERE client_id=? AND user_id=?",
                          scope.client_id, scope.user_id).fetchone():
            raise HTTPException(429, {"code": "BODY_CAPTURE_BUSY", "message": "Hay una captura en curso."},
                                headers={"Retry-After": "5"})
        cursor.execute("""INSERT INTO dbo.body_capture_lease(client_id,user_id,lease_id,expires_at)
            VALUES(?,?,?,DATEADD(second,?,SYSUTCDATETIME()))""",
            scope.client_id, scope.user_id, lease_id, CAPTURE_LEASE_SECONDS)
        return scope, lease_id


def release_capture(connection_string, scope, lease_id):
    with store.database(connection_string) as cursor:
        cursor.execute("DELETE FROM dbo.body_capture_lease WHERE client_id=? AND user_id=? AND lease_id=?",
                       scope.client_id, scope.user_id, lease_id)


def _public_reference(row):
    try:
        data = ReferenceData.model_validate_json(row[3]).model_dump(mode="json")
    except ValueError:
        raise _problem(503, "BODY_REFERENCE_UNAVAILABLE", "La referencia guardada no se pudo leer.") from None
    return {"id": str(UUID(str(row[0]))), "revision": row[1], "createdAt": row[2].replace(tzinfo=timezone.utc).isoformat(),
            **data}


def _latest(cursor, user_id, client_id):
    return cursor.execute(f"""SELECT TOP 1 {REFERENCE_COLUMNS} FROM dbo.body_baseline
        WHERE client_id=? AND user_id=? ORDER BY revision DESC""", client_id, user_id).fetchone()


def current_reference(connection_string, claims):
    with store.database(connection_string) as cursor:
        user_id, client_id = _account(cursor, claims)
        row = _latest(cursor, user_id, client_id)
        return {"reference": _public_reference(row) if row is not None else None,
                "activeRevision": row[1] if row is not None else 0}


def reference_for_recheck(connection_string, claims, session_id, reference_id):
    reference_id = store.uid(reference_id)
    with store.database(connection_string) as cursor:
        scope = _scope(cursor, claims, session_id)
        _ensure_unbound(cursor, scope.session_id)
        row = cursor.execute(f"""SELECT {REFERENCE_COLUMNS} FROM dbo.body_baseline
            WHERE id=? AND user_id=? AND client_id=?""", reference_id, scope.user_id, scope.client_id).fetchone()
        if row is None:
            raise _problem(404, "BODY_REFERENCE_NOT_FOUND", "Referencia no encontrada.")
        return _public_reference(row)


def session_body_configuration(cursor, session_id):
    row = cursor.execute("SELECT body_calibration_contract_version FROM dbo.[session] WHERE id=?", session_id).fetchone()
    if row is None:
        raise _problem(404, "BODY_SESSION_NOT_FOUND", "Sesión no encontrada.")
    return {"contractVersion": row[0], "required": row[0] is not None,
            "enabled": row[0] == BODY_CONTRACT_VERSION, "noticeVersion": NOTICE_VERSION}


def history(connection_string, claims, *, before=None, page_size=10):
    with store.database(connection_string) as cursor:
        user_id, client_id = _account(cursor, claims)
        sql = f"SELECT TOP (?) {REFERENCE_COLUMNS} FROM dbo.body_baseline WHERE client_id=? AND user_id=?"
        params = [page_size + 1, client_id, user_id]
        if before is not None:
            sql += " AND revision<?"
            params.append(before)
        rows = cursor.execute(sql + " ORDER BY revision DESC", *params).fetchall()
        page = rows[:page_size]
        return {"items": [_public_reference(row) for row in page],
                "nextCursor": page[-1][1] if len(rows) > page_size else None}


def save_reference(cursor, claims, session_id, evaluation: VerifiedEvaluation, *, expected_revision):
    """Insert within the caller's transaction, which will also bind its session in T6."""
    scope = _scope(cursor, claims, session_id, lock=True)
    if scope != evaluation.scope:
        raise _problem(409, "EVALUATION_SCOPE_CHANGED", "La evaluación no corresponde a esta sesión.")
    if evaluation.reference.status == "unavailable":
        raise _problem(422, "BODY_CAPTURE_NOT_EVALUABLE", "La captura no tiene medidas utilizables.")
    document = json.dumps(evaluation.reference.model_dump(mode="json"), separators=(",", ":"),
                          sort_keys=True, allow_nan=False)
    existing = cursor.execute(f"""SELECT {REFERENCE_COLUMNS} FROM dbo.body_baseline
        WHERE client_id=? AND user_id=? AND capture_id=?""", scope.client_id, scope.user_id,
        evaluation.capture_id).fetchone()
    if existing is not None:
        if UUID(str(existing[4])) != UUID(scope.session_id) or existing[3] != document:
            raise _problem(409, "CAPTURE_ID_CONFLICT", "La captura ya está asociada a otra evaluación.")
        return _public_reference(existing)

    if int(time()) >= evaluation.expires_at:
        raise _problem(409, "EVALUATION_EXPIRED", "El comprobante de evaluación caducó.")
    latest = _latest(cursor, scope.user_id, scope.client_id)
    revision = latest[1] if latest is not None else 0
    if revision != expected_revision:
        raise _problem(409, "ACTIVE_REFERENCE_CHANGED", "La referencia activa cambió. Vuelve a consultarla.")
    row = cursor.execute("""INSERT INTO dbo.body_baseline
        (id,user_id,client_id,source_session_id,capture_id,revision,reference_json)
        OUTPUT inserted.id,inserted.revision,inserted.created_at,inserted.reference_json,inserted.source_session_id
        VALUES(?,?,?,?,?,?,?)""", str(uuid4()), scope.user_id, scope.client_id, scope.session_id,
        evaluation.capture_id, revision + 1, document).fetchone()
    return _public_reference(row)


def purge_account_data(cursor, *, user_id, client_id):
    """Called by an authorized deletion workflow inside its transaction."""
    user_id, client_id = str(UUID(str(user_id))), str(UUID(str(client_id)))
    _account_lock(cursor, user_id, client_id)
    cursor.execute("DELETE FROM dbo.session_body_reference WHERE client_id=? AND user_id=?", client_id, user_id)
    cursor.execute("DELETE FROM dbo.body_capture_lease WHERE client_id=? AND user_id=?", client_id, user_id)
    cursor.execute("DELETE FROM dbo.session_body_consent WHERE client_id=? AND user_id=?", client_id, user_id)
    cursor.execute("DELETE FROM dbo.body_baseline WHERE client_id=? AND user_id=?", client_id, user_id)


def _ensure_unbound(cursor, session_id):
    if cursor.execute("SELECT 1 FROM dbo.session_body_reference WHERE session_id=?", session_id).fetchone():
        raise _problem(409, "BODY_REFERENCE_LOCKED", "La referencia de esta entrevista ya está fijada.")


def _binding_row(cursor, user_id, client_id, session_id):
    return cursor.execute(f"""SELECT {BINDING_COLUMNS} FROM dbo.session_body_reference
        WHERE client_id=? AND user_id=? AND session_id=?""", client_id, user_id, session_id).fetchone()


def _binding_response(cursor, row, user_id, client_id):
    reference = None
    if row[1] is not None:
        baseline = cursor.execute(f"""SELECT {REFERENCE_COLUMNS} FROM dbo.body_baseline
            WHERE id=? AND user_id=? AND client_id=?""", row[1], user_id, client_id).fetchone()
        if baseline is None:
            raise _problem(503, "BODY_REFERENCE_UNAVAILABLE", "La referencia de la entrevista no está disponible.")
        reference = _public_reference(baseline)
    try:
        result = json.loads(row[5])
        if (set(result) != {"recheck", "excludedZones", "reason"}
                or type(result["excludedZones"]) is not list
                or set(result["excludedZones"]) - {"head", "shoulders", "torso"}
                or len(result["excludedZones"]) != len(set(result["excludedZones"]))):
            raise ValueError
        if result["recheck"] is not None:
            result["recheck"] = RecheckData.model_validate(result["recheck"]).model_dump(mode="json")
        if result["reason"] is not None and result["reason"] not in UNAVAILABLE_REASONS:
            raise ValueError
    except (TypeError, ValueError):
        raise _problem(503, "BODY_REFERENCE_UNAVAILABLE", "La selección corporal guardada no se pudo leer.") from None
    return {
        "sessionId": str(UUID(str(row[0]))), "bindingStatus": "fixed",
        "mode": "unavailable" if row[2] == "unavailable" else "personal",
        "action": row[2], "referenceId": str(UUID(str(row[1]))) if row[1] else None,
        "referenceRevision": reference["revision"] if reference else None,
        "reference": reference, "contractVersion": row[3], "scoringVersion": row[4],
        "recheck": result.get("recheck"), "excludedZones": result.get("excludedZones", []),
        "reason": result.get("reason"), "fixedAt": row[8].replace(tzinfo=timezone.utc).isoformat(),
    }


def get_binding(connection_string, claims, session_id):
    with store.database(connection_string) as cursor:
        user_id, client_id = _account(cursor, claims)
        session = spokesperson_store.owned_session(cursor, {"id": user_id, "client_id": client_id}, session_id)
        row = _binding_row(cursor, user_id, client_id, str(session[0]))
        return _binding_response(cursor, row, user_id, client_id) if row else {"bindingStatus": "pending"}


def _confirmation_payload(payload, idempotency_key):
    try:
        key = str(UUID(str(idempotency_key)))
        action = payload["action"]
        expected = {"action", "reason"} if action == "unavailable" else {
            "action", "expectedActiveRevision", "evaluationReceipt",
        }
        if set(payload) != expected or action not in {"create_and_bind", "reuse", "unavailable"}:
            raise ValueError
        if action == "unavailable":
            if payload["reason"] not in UNAVAILABLE_REASONS:
                raise ValueError
        elif (type(payload["expectedActiveRevision"]) is not int or payload["expectedActiveRevision"] < 0
              or type(payload["evaluationReceipt"]) is not str or not payload["evaluationReceipt"]
              or len(payload["evaluationReceipt"]) > 128 * 1024):
            raise ValueError
        digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        return action, key, digest
    except (KeyError, TypeError, ValueError):
        raise _problem(422, "BODY_CONFIRMATION_INVALID", "La confirmación de referencia no es válida.") from None


def _reuse_reference(cursor, scope, evaluation, expected_revision):
    if int(time()) >= evaluation.expires_at:
        raise _problem(409, "EVALUATION_EXPIRED", "El comprobante de evaluación caducó.")
    row = cursor.execute(f"""SELECT {REFERENCE_COLUMNS} FROM dbo.body_baseline
        WHERE id=? AND user_id=? AND client_id=?""", evaluation.reference_id, scope.user_id, scope.client_id).fetchone()
    if row is None:
        raise _problem(404, "BODY_REFERENCE_NOT_FOUND", "Referencia no encontrada.")
    latest = _latest(cursor, scope.user_id, scope.client_id)
    if latest is None or latest[1] != expected_revision or str(latest[0]).lower() != str(row[0]).lower():
        raise _problem(409, "ACTIVE_REFERENCE_CHANGED", "La referencia activa cambió. Vuelve a consultarla.")
    reference = _public_reference(row)
    recheck = evaluation.recheck.model_dump(mode="json") if hasattr(evaluation.recheck, "model_dump") else evaluation.recheck
    if (recheck["status"] == "unavailable" or recheck["versions"] != reference["versions"]
            or recheck["referencePolicyVersion"] != reference["referencePolicyVersion"]
            or UUID(recheck["referenceId"]) != UUID(reference["id"])
            or not set(reference["excludedZones"]).issubset(recheck["excludedZones"])
            or any(reference["measures"][name]["status"] != "observed" for name in recheck["availableMeasures"])):
        raise _problem(409, "BODY_RECHECK_REQUIRED", "Comprueba nuevamente el encuadre de esta referencia.")
    return reference, recheck


def confirm_binding(connection_string, claims, session_id, payload, idempotency_key, codec):
    """Commit a baseline and its single interview association atomically."""
    action, key, digest = _confirmation_payload(payload, idempotency_key)
    with store.database(connection_string) as cursor:
        user_id, client_id = _account(cursor, claims)
        _account_lock(cursor, user_id, client_id)
        session = spokesperson_store.owned_session(cursor, {"id": user_id, "client_id": client_id}, session_id, lock=True)
        canonical = str(session[0])
        existing = _binding_row(cursor, user_id, client_id, canonical)
        if existing:
            if str(existing[6]).lower() == key and existing[7] == digest:
                return _binding_response(cursor, existing, user_id, client_id)
            code = "IDEMPOTENCY_CONFLICT" if str(existing[6]).lower() == key else "BODY_REFERENCE_LOCKED"
            raise _problem(409, code, "La entrevista ya tiene una selección corporal confirmada.")
        if cursor.execute("""SELECT 1 FROM dbo.session_body_reference
                WHERE user_id=? AND client_id=? AND idempotency_key=?""", user_id, client_id, key).fetchone():
            raise _problem(409, "IDEMPOTENCY_CONFLICT", "La clave ya se utilizó en otra entrevista.")
        scope = _scope(cursor, claims, session_id)
        reference = recheck = None
        if action == "create_and_bind":
            evaluation = codec.verify(payload["evaluationReceipt"], scope)
            reference = save_reference(cursor, claims, session_id, evaluation,
                                       expected_revision=payload["expectedActiveRevision"])
        elif action == "reuse":
            evaluation = codec.verify_recheck(payload["evaluationReceipt"], scope)
            reference, recheck = _reuse_reference(cursor, scope, evaluation, payload["expectedActiveRevision"])
        result = {
            "recheck": recheck,
            "excludedZones": recheck["excludedZones"] if recheck else reference["excludedZones"] if reference else [],
            "reason": payload.get("reason"),
        }
        cursor.execute("""INSERT INTO dbo.session_body_reference
            (session_id,user_id,client_id,reference_id,consent_id,action,contract_version,scoring_version,
             result_json,idempotency_key,request_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            canonical, user_id, client_id, reference["id"] if reference else None, scope.consent_id,
            action, BODY_CONTRACT_VERSION, SCORING_VERSION,
            json.dumps(result, separators=(",", ":"), sort_keys=True, allow_nan=False), key, digest)
        row = _binding_row(cursor, user_id, client_id, canonical)
        return _binding_response(cursor, row, user_id, client_id)


def require_binding(cursor, session_id):
    """Guard a session already authorized by the caller before recording or turns."""
    row = cursor.execute("SELECT body_calibration_contract_version FROM dbo.[session] WHERE id=?", session_id).fetchone()
    if row is None:
        raise _problem(404, "BODY_SESSION_NOT_FOUND", "Sesión no encontrada.")
    if row[0] is None:
        return
    if row[0] != BODY_CONTRACT_VERSION:
        raise _problem(409, "BODY_CONTRACT_UNSUPPORTED", "La versión corporal de la sesión no es compatible.")
    if cursor.execute("SELECT 1 FROM dbo.session_body_reference WHERE session_id=?", session_id).fetchone() is None:
        raise _problem(409, "BODY_REFERENCE_REQUIRED", "Confirma tu referencia corporal antes de comenzar.")
