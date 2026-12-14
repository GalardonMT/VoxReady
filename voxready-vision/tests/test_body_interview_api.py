import json

from fastapi import HTTPException
import pytest

from core import body_calibration_api as api
from core.body_reference import build_reference
from test_body_calibration_api import FakeExtractor, TOKEN, jpeg, _complete, _request
from test_body_reference import VERSIONS, POLICY, SHOULDERS, capture, frame


def payload():
    return {"measurementProtocolVersion": "interview-body-v1", "samples": [
        {"sequenceNo": 180, "timestampMs": 90004, "jpegBase64": jpeg()},
        {"sequenceNo": 184, "timestampMs": 92386, "jpegBase64": jpeg()},
    ]}


def test_interview_preserves_actual_global_pts_and_sequences_and_returns_only_derived_data():
    result = api.measure_interview(json.dumps(payload()).encode(), FakeExtractor())
    assert result["versions"] == FakeExtractor.versions
    assert result["measurementProtocolVersion"] == "interview-body-v1"
    assert [item["timestampMs"] for item in result["frames"]] == [90004, 92386]
    assert [item["sequenceNo"] for item in result["frames"]] == [180, 184]
    assert result["frames"][0]["imageSize"] == {"width": 320, "height": 180}
    assert "jpegBase64" not in json.dumps(result)
    assert "phase" not in result["frames"][0]


@pytest.mark.parametrize("mutation", [
    lambda body: body["samples"][1].update(sequenceNo=180),
    lambda body: body["samples"][1].update(timestampMs=90004),
    lambda body: body["samples"][1].update(timestampMs=-1),
    lambda body: body["samples"][1].update(phase="speaking"),
    lambda body: body.update(samples=body["samples"] * 41),
    lambda body: body.update(measurementProtocolVersion="unknown"),
])
def test_invalid_interview_order_or_contract_is_rejected_before_inference(mutation):
    class NoInference(FakeExtractor):
        def process_frame(self, image, time):
            pytest.fail("Invalid metadata must not reach native inference")

    body = payload(); mutation(body)
    with pytest.raises(HTTPException) as error:
        api.measure_interview(json.dumps(body).encode(), NoInference())
    assert error.value.status_code == 422


@pytest.mark.parametrize("index", [0, 1, 2])
def test_every_internal_body_route_checks_authentication_before_reading_images(monkeypatch, index):
    monkeypatch.setenv("BODY_CALIBRATION_VISION_TOKEN", TOKEN)
    monkeypatch.setenv("BODY_CALIBRATION_POSE_MODEL", "synthetic.task")
    endpoint = api.create_body_calibration_router().routes[index].endpoint
    with pytest.raises(HTTPException) as error:
        _complete(endpoint(_request([(b"content-type", b"application/json")], [])))
    assert error.value.status_code == 403


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("token", [" " * 32, "x" * 31 + " ", "x" * 31 + "\t", "x" * 31 + "é"])
def test_every_internal_route_is_disabled_for_invalid_configured_token(monkeypatch, index, token):
    monkeypatch.setenv("BODY_CALIBRATION_VISION_TOKEN", token)
    monkeypatch.setenv("BODY_CALIBRATION_POSE_MODEL", "synthetic.task")
    endpoint = api.create_body_calibration_router().routes[index].endpoint
    with pytest.raises(HTTPException) as error:
        _complete(endpoint(_request([(b"content-type", b"application/json")], [])))
    assert error.value.status_code == 404


def comparison():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    return {"reference": reference, "versions": VERSIONS,
            "policy": {"version": "continuity-draft-v1", "noiseFloors": dict(POLICY.noise_floors)},
            "videoWindow": [0, 10000], "turns": {"first": [0, 6000], "second": [6000, 10000]},
            "frames": [dict(frame(i * 1000, {SHOULDERS: 20 if 4 <= i <= 7 else 12}),
                            sequenceNo=i, decoded=True, poseDetected=True, detectedPoseCount=1, framing=None)
                       for i in range(11)]}


def test_comparison_endpoint_uses_one_global_timeline_and_intersects_turn_windows():
    result = api.evaluate_comparison(json.dumps(comparison()).encode())
    assert result["global"]["zones"]["shoulders"]["events"] == [[4000, 7000]]
    assert result["turns"]["first"]["zones"]["shoulders"]["events"] == [[4000, 6000]]
    assert result["turns"]["second"]["zones"]["shoulders"]["score"] is None  # <5s useful
    assert "frames" not in result


@pytest.mark.parametrize("mutation", [
    lambda body: body["frames"][1].update(timestampMs=0),
    lambda body: body["frames"][1].update(sequenceNo=0),
    lambda body: body["frames"][0].update(jpegBase64="private"),
    lambda body: body["turns"].update(first=[0, 11000]),
    lambda body: body["policy"].update(version="unversioned"),
    lambda body: body["policy"]["noiseFloors"].update({SHOULDERS: -1.0}),
])
def test_comparison_rejects_invalid_time_windows_unversioned_policy_and_media(mutation):
    body = comparison(); mutation(body)
    with pytest.raises(HTTPException) as error:
        api.evaluate_comparison(json.dumps(body).encode())
    assert error.value.status_code == 422


def test_comparison_still_validates_time_when_reference_is_explicitly_unavailable():
    body = comparison(); body["reference"] = None
    body["frames"][1]["timestampMs"] = 0
    with pytest.raises(HTTPException):
        api.evaluate_comparison(json.dumps(body).encode())


def test_measurement_rejects_invalid_jpeg_before_inference():
    class NoInference(FakeExtractor):
        def process_frame(self, image, time):
            pytest.fail("Invalid image must not reach native inference")

    body = payload(); body["samples"][0]["jpegBase64"] = "!invalid"
    with pytest.raises(HTTPException) as error:
        api.measure_interview(json.dumps(body).encode(), NoInference())
    assert error.value.status_code == 422
