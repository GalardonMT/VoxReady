import base64
import io
import json

import pytest
from fastapi import HTTPException, Request
from PIL import Image

from core import body_calibration_api as api


TOKEN = "test-only-token-used-by-backend-12345"
CAPTURE_ID = "4a0e4138-499b-44be-99c9-705efda06036"


class FakeExtractor:
    versions = {
        "measurementSchemaVersion": "body-2d-v1",
        "extractorVersion": "test",
        "modelFingerprint": "test",
        "qualityPolicyVersion": "quality-draft-v1",
    }

    def process_frame(self, image, time):
        assert isinstance(image, bytes) and image.startswith(b"\xff\xd8")
        return {
            "decoded": True, "timestampMs": time,
            "measures": {"shoulders.rollDeg": {"value": 12.0, "status": "observed"}},
        }


def jpeg(size=(320, 180)):
    data = io.BytesIO()
    Image.new("RGB", size).save(data, format="JPEG")
    return base64.b64encode(data.getvalue()).decode("ascii")


def capture(encoded):
    return {
        "purpose": "calibration", "captureId": CAPTURE_ID,
        "captureProtocolVersion": "capture-seated-v1", "excludedZones": ["head"],
        "samples": [
            {"phase": "comfortable" if i < 20 else "speaking", "sequenceNo": i,
             "timestampMs": i * 500, "jpegBase64": encoded}
            for i in range(70)
        ],
    }


def test_calibration_emits_only_reference_and_capture_id():
    result = api.evaluate_capture(json.dumps(capture(jpeg())).encode(), FakeExtractor())
    assert set(result) == {"captureId", "reference"}
    assert result["captureId"] == CAPTURE_ID
    reference = result["reference"]
    assert reference["status"] == "partial"
    assert reference["measures"]["shoulders.rollDeg"]["speaking"]["median"] == 12.0
    assert reference["measures"]["head.offsetX"]["reason"] == "user_excluded"
    assert "jpegBase64" not in json.dumps(result)


@pytest.mark.parametrize("encoded, status", [
    ("!invalid", 422),
    (base64.b64encode(b"not a JPEG").decode(), 422),
    (jpeg((640, 640)), 413),
    ("A" * (api.MAX_IMAGE_BASE64_CHARS + 4), 413),
])
def test_image_rejections_occur_before_inference(encoded, status):
    class NoInference(FakeExtractor):
        def process_frame(self, image, time):
            pytest.fail("Rejected images must not reach the extractor")

    payload = capture(encoded)
    payload["samples"] = payload["samples"][:1]
    with pytest.raises(HTTPException) as error:
        api.evaluate_capture(json.dumps(payload).encode(), NoInference())
    assert error.value.status_code == status
    assert encoded not in str(error.value.detail)


def _complete(coroutine):
    # The synthetic ASGI receive completes immediately and never needs a socket.
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coroutine.close()
    pytest.fail("Synthetic request unexpectedly suspended")


def _request(headers, chunks):
    queue = iter(chunks)

    async def receive():
        return next(queue)

    return Request({"type": "http", "headers": headers}, receive)


def test_token_gate_precedes_request_body(monkeypatch):
    monkeypatch.setenv("BODY_CALIBRATION_VISION_TOKEN", TOKEN)
    monkeypatch.setenv("BODY_CALIBRATION_POSE_MODEL", "synthetic.task")
    endpoint = api.create_body_calibration_router().routes[0].endpoint
    request = _request([(b"content-type", b"application/json")], [])
    with pytest.raises(HTTPException) as error:
        _complete(endpoint(request))
    assert error.value.status_code == 403

    monkeypatch.delenv("BODY_CALIBRATION_VISION_TOKEN")
    endpoint = api.create_body_calibration_router().routes[0].endpoint
    with pytest.raises(HTTPException) as error:
        _complete(endpoint(request))
    assert error.value.status_code == 404


def test_bounded_body_rejects_chunks_without_content_length(monkeypatch):
    monkeypatch.setattr(api, "MAX_BODY_BYTES", 5)
    request = _request([(b"content-type", b"application/json")], [
        {"body": b"123", "more_body": True}, {"body": b"456", "more_body": False},
    ])
    # ASGI receive events carry the same type for each chunk.
    original = request.receive

    async def receive():
        return {"type": "http.request", **await original()}

    request = Request(request.scope, receive)
    with pytest.raises(HTTPException) as error:
        _complete(api.read_limited_json(request))
    assert error.value.status_code == 413


def test_calibration_rejects_other_purposes_extra_fields_and_invalid_slots():
    encoded = jpeg()
    invalid = [
        dict(capture(encoded), purpose="recheck"),
        dict(capture(encoded), deviceId="do-not-store"),
        dict(capture(encoded), excludedZones=["head", "head"]),
    ]
    bad_timeline = capture(encoded)
    bad_timeline["samples"][1]["timestampMs"] = 990
    invalid.append(bad_timeline)
    for payload in invalid:
        with pytest.raises(HTTPException) as error:
            api.evaluate_capture(json.dumps(payload).encode(), FakeExtractor())
        assert error.value.status_code == 422
        assert "do-not-store" not in str(error.value.detail)


@pytest.mark.parametrize("headers, status", [
    ([(b"content-type", b"multipart/form-data")], 415),
    ([(b"content-type", b"application/json"), (b"content-encoding", b"gzip")], 415),
    ([(b"content-type", b"application/json"), (b"content-length", b"8388609")], 413),
])
def test_body_header_errors_precede_receiving_any_bytes(headers, status):
    with pytest.raises(HTTPException) as error:
        _complete(api.read_limited_json(_request(headers, [])))
    assert error.value.status_code == status
