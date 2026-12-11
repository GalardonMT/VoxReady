"""The signed boundary accepts aggregates and binds them to one assessment."""
from copy import deepcopy
import base64
import json
from pathlib import Path
import sys
import uuid

from pydantic import ValidationError
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from body_calibration_receipt import (
    EvaluationScope, ReceiptCodec, ReceiptError, ReceiptExpired, ReferenceData, RecheckData,
)


def identifier(value):
    return str(uuid.UUID(int=value))


SCOPE = EvaluationScope(*(identifier(value) for value in range(1, 5)))
CAPTURE = identifier(5)
KEYS = {"old": b"a" * 32, "new": b"b" * 32}


@pytest.fixture
def report():
    empty_angle = dict(unit="deg", status="unavailable", reason="insufficient_coverage",
                       comfortable=None, speaking=None)
    empty_distance = dict(empty_angle, unit="shoulder_width")
    return {
        "captureProtocolVersion": "capture-seated-v1",
        "referencePolicyVersion": "seated-reference-draft-v1",
        "posture": "seated",
        "status": "partial",
        "versions": {
            "measurementSchemaVersion": "body-2d-v1",
            "extractorVersion": "body-tasks-image-cpu-v1+mediapipe.1.3.0",
            "modelFingerprint": "sha256:" + "e" * 64,
            "qualityPolicyVersion": "quality-draft-v1",
        },
        "excludedZones": [],
        "measures": {
            "shoulders.rollDeg": {
                "unit": "deg", "status": "observed", "reason": None,
                "comfortable": {"median": 12, "mad": 0.1, "observedMs": 9500,
                                "coverage": 0.95, "sampleCount": 20},
                "speaking": {"median": 12, "p05": 11, "p95": 13, "observedMs": 24500,
                             "coverage": 0.98, "sampleCount": 50},
            },
            "torso.rollDeg": deepcopy(empty_angle),
            "head.rollRelativeDeg": deepcopy(empty_angle),
            "head.offsetX": deepcopy(empty_distance),
            "head.offsetY": deepcopy(empty_distance),
        },
        "framing": None,
    }


def test_receipt_round_trip_and_rotation(report, monkeypatch):
    report = ReferenceData.model_validate(report)
    old_token = ReceiptCodec(KEYS, "old").issue(SCOPE, CAPTURE, report, now=100)
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEY_ID", "new")
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEYS", json.dumps({
        key_id: base64.b64encode(key).decode() for key_id, key in KEYS.items()
    }))
    codec = ReceiptCodec.from_env()
    evaluation = codec.verify(old_token, SCOPE, now=699)
    assert evaluation.capture_id == CAPTURE
    assert evaluation.scope == SCOPE
    assert evaluation.reference == report
    assert evaluation.expires_at == 700
    assert codec.issue(SCOPE, CAPTURE, report, now=101).split(".")[0] == "new"
    with pytest.raises(ReceiptExpired):
        codec.verify(old_token, SCOPE, now=700)


@pytest.mark.parametrize("field", ("user_id", "client_id", "session_id", "consent_id"))
def test_receipt_cannot_cross_scope(report, field):
    codec = ReceiptCodec(KEYS, "new")
    token = codec.issue(SCOPE, CAPTURE, ReferenceData.model_validate(report), now=100)
    changed = EvaluationScope(**dict(vars(SCOPE), **{field: identifier(33)}))
    with pytest.raises(ReceiptError):
        codec.verify(token, changed, now=100)


def test_tamper_and_unknown_key_rejected(report):
    codec = ReceiptCodec(KEYS, "new")
    key_id, message, signature = codec.issue(SCOPE, CAPTURE, ReferenceData.model_validate(report), now=100).split(".")
    mutated_message = ("A" if message[0] != "A" else "B") + message[1:]
    for token in [f"{key_id}.{mutated_message}.{signature}", f"missing.{message}.{signature}", "x" * 131073]:
        with pytest.raises(ReceiptError):
            codec.verify(token, SCOPE, now=100)


def test_unavailable_evaluation_has_no_persistable_measure(report):
    report["status"] = "unavailable"
    report["measures"]["shoulders.rollDeg"] = deepcopy(report["measures"]["torso.rollDeg"])
    codec = ReceiptCodec(KEYS, "new")
    token = codec.issue(SCOPE, CAPTURE, ReferenceData.model_validate(report), now=100)
    evaluation = codec.verify(token, SCOPE, now=100)
    assert evaluation.reference.status == "unavailable"
    assert all(measure.comfortable is None for measure in evaluation.reference.measures.values())


def test_invalid_signing_configuration_does_not_report_secret(monkeypatch):
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEY_ID", "new")
    monkeypatch.setenv("BODY_CALIBRATION_RECEIPT_KEYS", '{"new":"sensitive-invalid-value!"}')
    with pytest.raises(ValueError) as caught:
        ReceiptCodec.from_env()
    assert "sensitive-invalid-value" not in str(caught.value)


@pytest.mark.parametrize(("key", "wrong"), [
    ("coverage", "0.95"), ("median", float("inf")), ("median", True), ("mad", -1),
    ("observedMs", 10_001), ("sampleCount", 21), ("coverage", 0.1),
    ("jpegBase64", "image-data"), ("cameraId", "device-id"),
])
def test_nested_invalid_aggregates_and_media_are_rejected(report, key, wrong):
    report["measures"]["shoulders.rollDeg"]["comfortable"][key] = wrong
    with pytest.raises(ValidationError):
        ReferenceData.model_validate(report)


def test_status_and_measures_cannot_contradict(report):
    report["excludedZones"] = ["shoulders"]
    with pytest.raises(ValidationError):
        ReferenceData.model_validate(report)
    report["excludedZones"] = []
    report["status"] = "valid"
    with pytest.raises(ValidationError):
        ReferenceData.model_validate(report)


@pytest.fixture
def recheck(report):
    return {
        "referenceId": identifier(44), "referencePolicyVersion": "seated-reference-draft-v1",
        "recheckPolicyVersion": "seated-recheck-draft-v1", "versions": report["versions"],
        "status": "partial", "excludedZones": [], "availableMeasures": ["shoulders.rollDeg"],
        "framingComparable": True,
        "framing": {"aspectRatio": 640 / 360, "shoulderScale": 0.4,
                    "shoulderCenter": {"x": 0.5, "y": 0.5}, "nose": None},
        "measures": {name: {
            "status": "observed" if name == "shoulders.rollDeg" else "unavailable",
            "reason": None if name == "shoulders.rollDeg" else "insufficient_coverage",
            "observedMs": 4500 if name == "shoulders.rollDeg" else 0,
            "coverage": 0.9 if name == "shoulders.rollDeg" else 0,
            "sampleCount": 10 if name == "shoulders.rollDeg" else 0,
        } for name in report["measures"]},
    }


def test_recheck_receipt_is_limited_to_exact_scope_reference_and_purpose(report, recheck):
    codec = ReceiptCodec(KEYS, "new")
    token = codec.issue_recheck(SCOPE, CAPTURE, RecheckData.model_validate(recheck), now=100)
    assert codec.verify_recheck(token, SCOPE, now=699).reference_id == identifier(44)
    with pytest.raises(ReceiptExpired):
        codec.verify_recheck(token, SCOPE, now=700)
    with pytest.raises(ReceiptError):
        codec.verify(token, SCOPE, now=100)
    calibration = codec.issue(SCOPE, CAPTURE, ReferenceData.model_validate(report), now=100)
    with pytest.raises(ReceiptError):
        codec.verify_recheck(calibration, SCOPE, now=100)
    with pytest.raises(ReceiptError):
        codec.verify_recheck(token, EvaluationScope(identifier(80), SCOPE.client_id, SCOPE.session_id, SCOPE.consent_id), now=100)


def test_recheck_forbids_raw_frames_and_contradictory_availability(recheck):
    recheck["samples"] = ["private"]
    with pytest.raises(ValidationError):
        RecheckData.model_validate(recheck)
    recheck.pop("samples")
    recheck["framingComparable"] = False
    with pytest.raises(ValidationError):
        RecheckData.model_validate(recheck)


@pytest.mark.parametrize("version, duration, samples", [("v2", 15000, 30), ("v3", 25000, 50)])
def test_spoken_recheck_receipt_preserves_duration_and_version(recheck, version, duration, samples):
    recheck["recheckPolicyVersion"] = f"seated-recheck-draft-{version}"
    measure = recheck["measures"]["shoulders.rollDeg"]
    measure.update(observedMs=duration - 1000, coverage=(duration - 1000) / duration, sampleCount=samples)
    codec = ReceiptCodec(KEYS, "new")
    token = codec.issue_recheck(SCOPE, CAPTURE, RecheckData.model_validate(recheck), now=100)
    verified = codec.verify_recheck(token, SCOPE, now=101)
    assert verified.recheck.recheckPolicyVersion == f"seated-recheck-draft-{version}"
    recheck["recheckPolicyVersion"] = "seated-recheck-draft-v1"
    with pytest.raises(ValidationError):
        RecheckData.model_validate(recheck)
