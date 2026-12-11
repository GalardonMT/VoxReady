"""Read the immutable body reference selected by the session's owner, never the latest baseline."""

import json
from math import isfinite
from uuid import UUID


def _document(raw):
    if not isinstance(raw, str) or len(raw) > 12000:
        raise ValueError("El agregado corporal no es válido.")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("El agregado corporal no es válido.")

    def validate(item):
        if isinstance(item, dict):
            if set(item) & {"jpegBase64", "samples", "landmarks", "audio", "video", "evaluationReceipt"}:
                raise ValueError("La referencia corporal no admite medios ni muestras.")
            for child in item.values():
                validate(child)
        elif isinstance(item, list):
            for child in item:
                validate(child)
        elif isinstance(item, float) and not isfinite(item):
            raise ValueError("La referencia corporal contiene valores no finitos.")

    validate(value)
    return value


def load_session_body_reference(cursor, *, session_id, user_id, client_id):
    """Legacy sessions return None. Required but missing/corrupt selections stop the job."""
    session_id, user_id, client_id = (str(UUID(str(value))) for value in (session_id, user_id, client_id))
    column = cursor.execute("SELECT COL_LENGTH(N'dbo.session',N'body_calibration_contract_version')").fetchone()
    if column[0] is None:
        return None
    session = cursor.execute("""SELECT body_calibration_contract_version FROM dbo.[session]
        WHERE id=? AND user_id=? AND client_id=? AND is_deleted=0""", session_id, user_id, client_id).fetchone()
    if session is None:
        raise LookupError("La sesión corporal no corresponde al vocero y empresa del análisis.")
    if session[0] is None:
        return None
    if session[0] != "body-reference-v1":
        raise ValueError("El contrato corporal de la sesión no es compatible.")
    row = cursor.execute("""SELECT b.reference_id,b.action,b.contract_version,b.scoring_version,
            b.result_json,r.reference_json,r.revision,c.id
        FROM dbo.session_body_reference b
        JOIN dbo.session_body_consent c ON c.id=b.consent_id AND c.session_id=b.session_id
            AND c.user_id=b.user_id AND c.client_id=b.client_id
        LEFT JOIN dbo.body_baseline r ON r.id=b.reference_id
            AND r.user_id=b.user_id AND r.client_id=b.client_id
        WHERE b.session_id=? AND b.user_id=? AND b.client_id=?""", session_id, user_id, client_id).fetchone()
    if row is None:
        raise ValueError("La sesión no tiene una selección corporal confirmada.")
    if row[2] != session[0] or row[3] != "continuity-draft-v1":
        raise ValueError("La política corporal fijada no es compatible.")
    result = _document(row[4])
    if set(result) != {"recheck", "excludedZones", "reason"}:
        raise ValueError("La selección corporal está incompleta.")
    excluded = result["excludedZones"]
    if (not isinstance(excluded, list) or any(zone not in ("head", "shoulders", "torso") for zone in excluded)
            or len(set(excluded)) != len(excluded)):
        raise ValueError("Las exclusiones corporales no son válidas.")
    reference = None
    reference_id = str(UUID(str(row[0]))) if row[0] is not None else None
    if row[1] == "unavailable":
        if reference_id is not None or row[5] is not None or result["recheck"] is not None or result["reason"] is None:
            raise ValueError("La ausencia de referencia corporal es contradictoria.")
    elif row[1] in ("create_and_bind", "reuse"):
        if reference_id is None or row[5] is None:
            raise ValueError("La referencia corporal de esta entrevista no está disponible.")
        reference = _document(row[5])
        if (reference.get("captureProtocolVersion") != "capture-seated-v1"
                or reference.get("referencePolicyVersion") != "seated-reference-draft-v1"
                or reference.get("status") not in ("valid", "partial")
                or not isinstance(reference.get("measures"), dict)):
            raise ValueError("La referencia corporal fijada no es compatible.")
        if row[1] == "reuse":
            recheck = result["recheck"]
            if (not isinstance(recheck, dict) or str(UUID(recheck.get("referenceId", ""))) != reference_id
                    or recheck.get("status") not in ("valid", "partial")
                    or recheck.get("versions") != reference.get("versions")
                    or recheck.get("recheckPolicyVersion") not in (
                        "seated-recheck-draft-v1", "seated-recheck-draft-v2", "seated-recheck-draft-v3")):
                raise ValueError("La comprobación corporal fijada no es compatible.")
    else:
        raise ValueError("La acción corporal fijada no es válida.")
    return {
        "contractVersion": row[2], "scoringVersion": row[3], "action": row[1],
        "mode": "personal" if reference else "unavailable", "referenceId": reference_id,
        "referenceRevision": row[6], "reference": reference, **result,
    }
