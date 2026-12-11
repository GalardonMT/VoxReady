from copy import deepcopy
import json

from fastapi import HTTPException
import pytest

from core.body_measurements import MEASURE_SPECS
from core.body_reference import build_reference, check_reference
from core.body_calibration_api import evaluate_capture
from test_body_calibration_api import CAPTURE_ID, FakeExtractor, jpeg


REFERENCE_ID = "718b3c37-3a9d-4628-9bc4-e03d0ef3de23"
VERSIONS = FakeExtractor.versions
FRAMING = {
    "aspectRatio": 16 / 9, "shoulderScale": 0.4,
    "shoulderCenter": {"x": 0.5, "y": 0.45}, "nose": {"x": 0.5, "y": 0.2},
}


def frame(index, phase="recheck"):
    return {"timestampMs": index * 500, "sequenceNo": index, "phase": phase,
            "framing": deepcopy(FRAMING),
            "measures": {name: {"status": "observed", "value": 0.1} for name in MEASURE_SPECS}}


def baseline(excluded=()):
    return build_reference(
        (frame(i, "comfortable" if i < 20 else "speaking") for i in range(70)),
        versions=VERSIONS, excluded_zones=excluded,
    )


def recheck(reference, frames, **kwargs):
    return check_reference(reference, frames, reference_id=REFERENCE_ID, versions=VERSIONS, **kwargs)


def spoken_frames():
    return [frame(i, "comfortable" if i < 10 else "speaking") for i in range(30)]


@pytest.mark.parametrize("rest_slots, total_slots, version", [(10, 30, "v2"), (20, 50, "v3")])
def test_spoken_recheck_checks_both_phases_without_changing_personal_baseline(rest_slots, total_slots, version):
    original = baseline()
    before = deepcopy(original)
    frames = [frame(i, "comfortable" if i < rest_slots else "speaking") for i in range(total_slots)]
    for sample in frames[rest_slots:]:
        sample["framing"]["nose"]["x"] = 0.9
        sample["measures"]["shoulders.rollDeg"]["value"] = 30
    result = recheck(original, frames, capture_protocol=f"capture-seated-recheck-{version}")
    assert result["status"] == "valid" and result["framingComparable"]
    assert result["recheckPolicyVersion"] == f"seated-recheck-draft-{version}"
    duration = total_slots * 500
    assert result["measures"]["shoulders.rollDeg"] == {
        "status": "observed", "reason": None, "coverage": (duration - 1000) / duration,
        "observedMs": duration - 1000, "sampleCount": total_slots,
    }
    assert original == before


@pytest.mark.parametrize("missing", [range(2, 5), range(12, 17)])
def test_spoken_recheck_requires_sufficient_image_in_each_phase(missing):
    frames = spoken_frames()
    for i in missing:
        frames[i]["measures"] = {}
    result = recheck(baseline(), frames, capture_protocol="capture-seated-recheck-v2")
    assert result["status"] == "unavailable"
    assert {measure["reason"] for measure in result["measures"].values()} == {"insufficient_coverage"}


def test_spoken_recheck_rejects_wrong_boundary_and_legacy_five_second_capture():
    frames = spoken_frames()
    frames[10]["phase"] = "comfortable"
    for samples in (frames, [frame(i) for i in range(10)]):
        with pytest.raises(ValueError):
            recheck(baseline(), samples, capture_protocol="capture-seated-recheck-v2")


@pytest.mark.parametrize("rest_slots, total_slots, version", [(10, 30, "v2"), (20, 50, "v3")])
def test_internal_spoken_recheck_accepts_complete_capture_and_rejects_extra_frame(rest_slots, total_slots, version):
    class RecheckExtractor(FakeExtractor):
        def process_frame(self, image, time):
            return dict(frame(time // 500), decoded=True)

    payload = {
        "purpose": "recheck", "captureId": CAPTURE_ID, "referenceId": REFERENCE_ID,
        "reference": baseline(), "captureProtocolVersion": f"capture-seated-recheck-{version}", "excludedZones": [],
        "samples": [{"phase": item["phase"], "sequenceNo": item["sequenceNo"],
                     "timestampMs": item["timestampMs"], "jpegBase64": jpeg()}
                    for item in [frame(i, "comfortable" if i < rest_slots else "speaking") for i in range(total_slots)]],
    }
    result = evaluate_capture(json.dumps(payload).encode(), RecheckExtractor())
    assert result["recheck"]["status"] == "valid"
    payload["samples"].append(payload["samples"][-1])
    with pytest.raises(HTTPException):
        evaluate_capture(json.dumps(payload).encode(), RecheckExtractor())


@pytest.mark.parametrize("missing", [range(2, 7), range(22, 29)])
def test_25_second_recheck_requires_image_in_both_phases(missing):
    frames = [frame(i, "comfortable" if i < 20 else "speaking") for i in range(50)]
    for i in missing:
        frames[i]["measures"] = {}
    result = recheck(baseline(), frames, capture_protocol="capture-seated-recheck-v3")
    assert result["status"] == "unavailable"
    assert {item["reason"] for item in result["measures"].values()} == {"insufficient_coverage"}


def test_recheck_checks_quality_and_framing_without_updating_angles_or_reference():
    original = baseline()
    before = deepcopy(original)
    frames = [frame(i) for i in range(10)]
    for sample in frames:
        sample["measures"]["shoulders.rollDeg"]["value"] = 30
    result = recheck(original, frames)
    assert result["status"] == "valid" and result["framingComparable"]
    assert result["availableMeasures"] == list(MEASURE_SPECS)
    assert result["measures"]["shoulders.rollDeg"] == {
        "status": "observed", "reason": None, "coverage": 0.9, "observedMs": 4500, "sampleCount": 10,
    }
    assert original == before
    assert "value" not in json.dumps(result)


def test_recheck_keeps_original_exclusions_and_does_not_resurrect_unavailable_measure():
    original = baseline(("torso",))
    original["measures"]["head.rollRelativeDeg"].update(status="unavailable", reason="low_confidence")
    result = recheck(original, [frame(i) for i in range(10)])
    assert result["status"] == "partial"
    assert result["excludedZones"] == ["torso"]
    assert result["measures"]["head.rollRelativeDeg"]["reason"] == "low_confidence"
    assert result["measures"]["torso.rollDeg"]["reason"] == "user_excluded"
    assert result["measures"]["torso.rollDeg"]["observedMs"] == 0


def test_recheck_excludes_additional_zones_for_this_session():
    original = baseline()
    result = recheck(original, [frame(i) for i in range(10)], excluded_zones=("head",))
    assert result["status"] == "partial"
    assert result["excludedZones"] == ["head"]
    assert result["framing"]["nose"] is None
    assert original["excludedZones"] == []


@pytest.mark.parametrize("key, value", [
    ("shoulderScale", 0.5), ("aspectRatio", 4 / 3),
    ("shoulderCenter", {"x": 0.7, "y": 0.45}), ("nose", {"x": 0.7, "y": 0.2}),
])
def test_changed_framing_marks_otherwise_observed_measures_unavailable(key, value):
    frames = [frame(i) for i in range(10)]
    for sample in frames:
        sample["framing"][key] = value
    result = recheck(baseline(), frames)
    assert result["status"] == "unavailable" and not result["framingComparable"]
    assert result["framing"] is None
    assert {reading["reason"] for reading in result["measures"].values()} == {"framing_not_comparable"}


def test_missing_slots_cut_quality_and_incompatible_versions_prevent_reuse():
    frames = [frame(i) for i in range(10) if i != 4]
    result = recheck(baseline(), frames)
    assert result["status"] == "unavailable"
    assert result["measures"]["head.offsetX"]["observedMs"] == 3500
    original = baseline()
    original["versions"]["modelFingerprint"] = "other-model"
    result = recheck(original, [frame(i) for i in range(10)])
    assert {reading["reason"] for reading in result["measures"].values()} == {"incompatible_extractor"}


def test_recheck_rejects_wrong_phase_duplicate_slot_and_out_of_range_time():
    for changed in (dict(frame(0), phase="comfortable"), dict(frame(0), timestampMs=151),
                    dict(frame(0), timestampMs=5000), dict(frame(0), sequenceNo=10)):
        with pytest.raises(ValueError):
            recheck(baseline(), [changed])
    with pytest.raises(ValueError):
        recheck(baseline(), [frame(0), frame(0)])


def test_internal_recheck_route_shape_has_only_aggregate_data():
    class RecheckExtractor(FakeExtractor):
        def process_frame(self, image, time):
            return dict(frame(time // 500), decoded=True)

    payload = {
        "purpose": "recheck", "captureId": CAPTURE_ID, "referenceId": REFERENCE_ID,
        "reference": baseline(), "captureProtocolVersion": "capture-seated-v1", "excludedZones": [],
        "samples": [{"phase": "recheck", "sequenceNo": i, "timestampMs": i * 500,
                     "jpegBase64": jpeg()} for i in range(10)],
    }
    result = evaluate_capture(json.dumps(payload).encode(), RecheckExtractor())
    assert set(result) == {"captureId", "recheck"}
    assert result["recheck"]["status"] == "valid"
    assert result["recheck"]["referenceId"] == REFERENCE_ID
    assert "jpegBase64" not in json.dumps(result)
    payload["samples"].append(payload["samples"][0])
    with pytest.raises(HTTPException) as error:
        evaluate_capture(json.dumps(payload).encode(), RecheckExtractor())
    assert error.value.status_code == 422
