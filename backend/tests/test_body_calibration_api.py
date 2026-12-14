import base64
import json
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import httpx
import pytest

from test_body_calibration_receipt import report, recheck  # noqa: F401

import body_calibration_api as api
from body_calibration_receipt import EvaluationScope, ReceiptCodec, ReferenceData, RecheckData


SESSION = str(uuid4())
CAPTURE = str(uuid4())
SCOPE = EvaluationScope(str(uuid4()), str(uuid4()), SESSION, str(uuid4()))
URL = f"/v1/sessions/{SESSION}/body-calibration/evaluations"


@pytest.fixture
def application(monkeypatch):
    app = FastAPI()

    def verify(authorization: str | None = Header(None)):
        if authorization != "Bearer test":
            raise HTTPException(401)
        return {"oid": SCOPE.user_id}

    app.include_router(api.create_body_calibration_router(verify_token=verify, connection_string=lambda: "test"))
    monkeypatch.setenv("BODY_CALIBRATION_ENABLED", "1")
    monkeypatch.setenv("BODY_CALIBRATION_VISION_URL", "https://vision.example.invalid")
    monkeypatch.setenv("BODY_CALIBRATION_VISION_TOKEN", "x" * 32)
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEY_ID", "test")
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEYS", json.dumps({"test": base64.b64encode(b"y" * 32).decode()}))
    return app


@pytest.fixture
def client(application):
    return TestClient(application, headers={"Authorization": "Bearer test"})


def test_public_evaluation_issues_a_scoped_receipt_and_releases_the_lease(client, monkeypatch, report):
    released = []
    reference = ReferenceData.model_validate(report)

    def acquire(db, user, session_id):
        assert (db, user["oid"], session_id) == ("test", SCOPE.user_id, SESSION)
        return SCOPE, "lease"

    async def evaluate(url, token, capture):
        assert url == "https://vision.example.invalid" and token == "x" * 32 and json.loads(capture) == {"samples": []}
        return CAPTURE, reference

    monkeypatch.setattr(api.store, "acquire_capture", acquire)
    monkeypatch.setattr(api.store, "authorize_capture", lambda *args: SCOPE)
    monkeypatch.setattr(api.store, "release_capture", lambda *args: released.append(args))
    monkeypatch.setattr(api, "_evaluate", evaluate)
    response = client.post(URL, json={"samples": []})
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    data = response.json()
    assert data["captureId"] == CAPTURE and data["measures"] == reference.model_dump(mode="json")["measures"]
    assert "samples" not in data and released == [("test", SCOPE, "lease")]
    assert ReceiptCodec.from_env().verify(data["evaluationReceipt"], SCOPE).reference == reference


def test_no_vision_call_without_consent_or_when_disabled(client, monkeypatch):
    def require_consent(*args):
        raise HTTPException(409, {"code": "CONSENT_REQUIRED", "message": "Aceptación requerida"})

    async def should_not_call(*args):
        pytest.fail("Vision was called without consent")

    monkeypatch.setattr(api.store, "acquire_capture", require_consent)
    monkeypatch.setattr(api, "_evaluate", should_not_call)
    response = client.post(URL, json={"samples": []})
    assert response.status_code == 409 and response.json()["code"] == "CONSENT_REQUIRED"
    monkeypatch.setenv("BODY_CALIBRATION_ENABLED", "0")
    assert client.post(URL, json={"samples": []}).status_code == 404
    assert client.post(URL, json={}, headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_chunked_limit_rejects_before_vision_and_releases_lease(client, monkeypatch):
    released = []
    monkeypatch.setattr(api, "MAX_REQUEST_BYTES", 32)
    monkeypatch.setattr(api.store, "acquire_capture", lambda *args: (SCOPE, "lease"))
    monkeypatch.setattr(api.store, "release_capture", lambda *args: released.append(args))

    async def should_not_call(*args):
        pytest.fail("Vision received an oversized capture")

    monkeypatch.setattr(api, "_evaluate", should_not_call)
    response = client.post(URL, headers={"Content-Type": "application/json"},
                           content=(chunk for chunk in (b"a" * 23, b"b" * 23)))
    assert response.status_code == 413 and response.json()["code"] == "BODY_CAPTURE_TOO_LARGE"
    assert released == [("test", SCOPE, "lease")]


def test_changed_consent_during_upload_prevents_forwarding(client, monkeypatch):
    released = []
    monkeypatch.setattr(api.store, "acquire_capture", lambda *args: (SCOPE, "lease"))
    monkeypatch.setattr(api.store, "release_capture", lambda *args: released.append(args))
    changed = EvaluationScope(SCOPE.user_id, SCOPE.client_id, SCOPE.session_id, str(uuid4()))
    monkeypatch.setattr(api.store, "authorize_capture", lambda *args: changed)

    async def should_not_call(*args):
        pytest.fail("Vision received a capture with stale consent")

    monkeypatch.setattr(api, "_evaluate", should_not_call)
    response = client.post(URL, json={"samples": []})
    assert response.status_code == 409 and response.json()["code"] == "CONSENT_REQUIRED"
    assert released == [("test", SCOPE, "lease")]


def test_read_routes_are_private_and_forward_only_paging_arguments(client, monkeypatch):
    monkeypatch.setattr(api.store, "current_reference", lambda db, user: {
        "reference": None, "activeRevision": 0,
    })
    monkeypatch.setattr(api.store, "history", lambda db, user, **kwargs: {
        "owner": user["oid"], **kwargs,
    })
    response = client.get("/v1/me/body-baselines/current")
    assert response.json() == {"reference": None, "activeRevision": 0}
    assert response.headers["Cache-Control"] == "no-store"
    response = client.get("/v1/me/body-baselines?cursor=12&pageSize=4&userId=another-account")
    assert response.json() == {"owner": SCOPE.user_id, "before": 12, "page_size": 4}
    assert client.get("/v1/me/body-baselines?pageSize=51").status_code == 422


@pytest.mark.parametrize("vision_status", [200, 302])
def test_vision_transport_confines_credentials_and_sanitizes_invalid_responses(client, monkeypatch, report, vision_status):
    verified_requests = []
    monkeypatch.setattr(api.store, "acquire_capture", lambda *args: (SCOPE, "lease"))
    monkeypatch.setattr(api.store, "release_capture", lambda *args: None)
    monkeypatch.setattr(api.store, "authorize_capture", lambda *args: SCOPE)
    reference = {**report, "jpegBase64": "must-not-escape-the-vision-boundary"}

    def vision(request):
        verified_requests.append(request)
        assert str(request.url) == "https://vision.example.invalid/internal/body-calibration/evaluations"
        assert request.headers["X-VoxReady-Body-Token"] == "x" * 32
        assert "Authorization" not in request.headers
        if vision_status == 302:
            return httpx.Response(302, headers={"Location": "https://redirect.example.invalid"})
        return httpx.Response(200, json={"captureId": CAPTURE, "reference": reference})

    original = httpx.AsyncClient
    monkeypatch.setattr(api.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(vision), **kw))
    response = client.post(URL, json={"samples": []})
    assert response.status_code == 503 and len(verified_requests) == 1
    assert "must-not-escape" not in response.text


@pytest.mark.parametrize("version, duration", [("v1", 5000), ("v2", 15000), ("v3", 25000)])
def test_recheck_uses_stored_reference_and_signs_only_recheck(client, monkeypatch, report, recheck, version, duration):
    if version != "v1":
        recheck["recheckPolicyVersion"] = f"seated-recheck-draft-{version}"
        recheck["measures"]["shoulders.rollDeg"].update(
            observedMs=duration - 1000, coverage=(duration - 1000) / duration, sampleCount=duration // 500,
        )
    released = []
    monkeypatch.setattr(api.store, "acquire_capture", lambda *args: (SCOPE, "lease"))
    monkeypatch.setattr(api.store, "authorize_capture", lambda *args: SCOPE)
    monkeypatch.setattr(api.store, "release_capture", lambda *args: released.append(args))
    monkeypatch.setattr(api.store, "reference_for_recheck", lambda *args: {
        "id": recheck["referenceId"], "revision": 2, "createdAt": "test", **report,
    })

    async def evaluate(url, token, capture):
        body = json.loads(capture)
        assert body["reference"] == report and body["referenceId"] == recheck["referenceId"]
        return CAPTURE, RecheckData.model_validate(recheck)

    monkeypatch.setattr(api, "_evaluate", evaluate)
    response = client.post(URL, json={"purpose": "recheck", "referenceId": recheck["referenceId"], "samples": []})
    assert response.status_code == 200
    assert response.json()["recheckPolicyVersion"] == recheck["recheckPolicyVersion"]
    assert ReceiptCodec.from_env().verify_recheck(response.json()["evaluationReceipt"], SCOPE).reference_id == recheck["referenceId"]
    assert released == [("test", SCOPE, "lease")]
    assert client.post(URL, json={"purpose": "recheck", "reference": report}).status_code == 422


def test_binding_routes_forward_valid_key_and_recover_unavailable_without_signing_config(client, monkeypatch):
    monkeypatch.delenv("BODY_CALIBRATION_RECEIPT_KEYS", raising=False)
    selection = {"action": "unavailable", "reason": "user_skipped"}
    key = str(uuid4())

    def bind(sql, user, session, payload, received_key, codec):
        assert (sql, session, payload, received_key) == ("test", SESSION, selection, key)
        return {"bindingStatus": "fixed", "mode": "unavailable"}

    monkeypatch.setattr(api.store, "confirm_binding", bind)
    monkeypatch.setattr(api.store, "get_binding", lambda *args: {"bindingStatus": "pending"})
    path = f"/v1/sessions/{SESSION}/body-reference"
    assert client.get(path).json() == {"bindingStatus": "pending"}
    response = client.put(path, json=selection, headers={"Idempotency-Key": key})
    assert response.status_code == 200 and response.json()["bindingStatus"] == "fixed"
    assert response.headers["Cache-Control"] == "no-store"
    assert client.put(path, json=selection).status_code == 422
