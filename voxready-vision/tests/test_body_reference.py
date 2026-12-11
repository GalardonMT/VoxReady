import json
from itertools import chain
from pathlib import Path

import pytest

from core.body_reference import ContinuityPolicy, build_reference, compare_reference


VERSIONS = {
    "measurementSchemaVersion": "body-2d-v1",
    "extractorVersion": "synthetic-test",
    "modelFingerprint": "synthetic-test",
    "qualityPolicyVersion": "quality-draft-v1",
}
SHOULDERS = "shoulders.rollDeg"
HEAD_X = "head.offsetX"
HEAD_Y = "head.offsetY"
HEAD_ROLL = "head.rollRelativeDeg"
POLICY = ContinuityPolicy("synthetic-test", {
    SHOULDERS: 2.0, "torso.rollDeg": 2.0, HEAD_ROLL: 2.0, HEAD_X: 0.01, HEAD_Y: 0.01,
})
EXAMPLES_PATH = (Path(__file__).resolve().parents[2] / "plans" / "linea_base_corporal"
                 / "fixtures_t2" / "casos_numericos.json")
EXAMPLES = json.loads(EXAMPLES_PATH.read_text(encoding="utf-8"))


def frame(time, values):
    return {"timestampMs": time, "measures": {
        key: {"status": "observed", "value": value} if value is not None
        else {"status": "unavailable", "value": None, "reason": "out_of_frame"}
        for key, value in values.items()
    }}


def capture(comfortable, speaking=None):
    for index in range(70):
        is_comfortable = index < 20
        values = comfortable if is_comfortable or speaking is None else speaking
        yield dict(frame(index * 500, values), sequenceNo=index,
                   phase="comfortable" if is_comfortable else "speaking")


def compare(reference, frames, end=10000, *, turns=None, versions=VERSIONS):
    return compare_reference(reference, frames, versions=versions, policy=POLICY,
                             video_window=(0, end), turns=turns)


def test_aspect_change_is_unobserved_without_penalizing_or_imputing_stability():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    reference["framing"] = {"aspectRatio": 16 / 9}
    frames = [dict(frame(i * 1000, {SHOULDERS: 12}), framing={"aspectRatio": 4 / 3 if i == 5 else 16 / 9})
              for i in range(11)]
    zone = compare(reference, frames)["global"]["zones"]["shoulders"]
    assert zone["score"] == 100 and zone["comparableObservedMs"] == 8000
    assert zone["sustainedOutsideObservedMs"] == 0


def test_interview_resolution_change_breaks_coverage_but_personal_movement_does_not():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    reference["framing"] = {"aspectRatio": 16 / 9}
    frames = [dict(frame(i * 1000, {SHOULDERS: 12}), framing={
        "aspectRatio": 16 / 9, "shoulderScale": 0.9, "shoulderCenter": {"x": 0.9, "y": 0.9},
        "nose": {"x": 0.95, "y": 0.95}}, imageSize={"width": 640, "height": 360}) for i in range(11)]
    assert compare(reference, frames)["global"]["bodyScore"] == 100
    for item in frames[2:]:
        item["imageSize"] = {"width": 320, "height": 180}
    zone = compare(reference, frames)["global"]["zones"]["shoulders"]
    assert zone["score"] is None and zone["reason"] == "framing_not_comparable"
    assert zone["comparableObservedMs"] == 1000


def test_original_exclusion_cannot_be_reintroduced_by_omitting_session_exclusions():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    reference["excludedZones"] = ["shoulders"]
    result = compare(reference, [frame(i * 1000, {SHOULDERS: 12}) for i in range(11)])
    assert result["global"]["bodyScore"] is None
    assert result["global"]["zones"]["shoulders"]["reason"] == "user_excluded"


def test_reference_uses_both_phases_and_keeps_aggregates_only():
    frames = list(capture({SHOULDERS: 12, HEAD_X: 0.1}))
    for index, sample in enumerate(frames):
        if 20 <= index < 45:
            sample["measures"][SHOULDERS]["value"] = 11
        if index >= 45:
            sample["measures"][SHOULDERS]["value"] = 13
    reference = build_reference(frames, versions=VERSIONS, excluded_zones=("head",))
    assert reference["status"] == "partial"
    shoulder = reference["measures"][SHOULDERS]
    assert shoulder["comfortable"] == dict(median=12, mad=0, observedMs=9500, coverage=0.95, sampleCount=20)
    assert shoulder["speaking"] == dict(median=12, p05=11, p95=13, observedMs=24500, coverage=0.98, sampleCount=50)
    assert reference["measures"][HEAD_X]["reason"] == "user_excluded"
    assert "frames" not in reference
    assert "timestampMs" not in json.dumps(reference)


def test_slots_and_each_phase_coverage_are_checked_independently():
    frames = list(capture({SHOULDERS: 12}))
    # Three missing interior slots cut six half-second intervals in the comfortable phase.
    reference = build_reference([x for x in frames if x["sequenceNo"] not in {1, 5, 10}], versions=VERSIONS)
    measure = reference["measures"][SHOULDERS]
    assert measure["reason"] == "insufficient_coverage"
    assert measure["comfortable"]["observedMs"] == 6500
    assert measure["speaking"]["observedMs"] == 24500
    assert measure["comfortable"]["median"] is None
    frames[2]["timestampMs"] = 841
    with pytest.raises(ValueError, match="slot"):
        build_reference(frames, versions=VERSIONS)


@pytest.mark.parametrize("case", EXAMPLES["cases"], ids=lambda case: case["id"])
def test_contract_examples(case):
    capture_frames = list(capture({SHOULDERS: 12}))
    for frame_index, sample in enumerate(capture_frames):
        if frame_index < 20:
            value = 11.9 if frame_index % 2 else 12.1
        else:
            value = 11 if frame_index % 2 else 13
        sample["measures"][SHOULDERS]["value"] = value
    reference = build_reference(capture_frames, versions=VERSIONS)
    result = compare(reference, [frame(t, {SHOULDERS: angle}) for t, angle in case["samples"]], case["windowMs"])
    zone = result["global"]["zones"]["shoulders"]
    assert {key: zone[key] for key in case["expected"]} == case["expected"]


def test_event_uses_global_timeline_and_intersects_turns_and_batches():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    frames = [frame(i * 1000, {SHOULDERS: 20 if 4 <= i <= 7 else 12}) for i in range(13)]
    turns = {"a": (0, 6_000), "b": (6_000, 12_000)}
    result = compare(reference, frames, 12_000, turns=turns)
    assert result == compare(reference, chain(frames[:5], frames[5:]), 12_000, turns=turns)
    assert result["global"]["zones"]["shoulders"]["events"] == [[4000, 7000]]
    assert result["turns"]["a"]["zones"]["shoulders"]["events"] == [[4000, 6000]]
    assert result["turns"]["b"]["zones"]["shoulders"]["events"] == [[6000, 7000]]


def test_zone_needs_joint_coverage_and_counts_overlapping_events_once():
    reference = build_reference(capture({HEAD_X: 0.1, HEAD_Y: -0.5}), versions=VERSIONS)
    partial = [frame(i * 1000, {HEAD_X: 0.1 if i <= 7 else None,
                                HEAD_Y: -0.5 if i >= 3 else None}) for i in range(11)]
    head = compare(reference, partial)["global"]["zones"]["head"]
    assert head["score"] is None and head["comparableObservedMs"] == 4000
    observed = [frame(i * 1000, {HEAD_X: 0.5, HEAD_Y: 0.5}) for i in range(11)]
    head = compare(reference, observed)["global"]["zones"]["head"]
    assert head["score"] == 0 and head["sustainedOutsideObservedMs"] == 10000


def test_angles_crossing_wrap_keep_the_personal_center():
    frames = list(capture({HEAD_ROLL: 179}))
    for sample in frames[1::2]:
        sample["measures"][HEAD_ROLL]["value"] = -179
    reference = build_reference(frames, versions=VERSIONS)
    assert abs(reference["measures"][HEAD_ROLL]["comfortable"]["median"]) == pytest.approx(180)
    result = compare(reference, [frame(i * 1000, {HEAD_ROLL: -179}) for i in range(11)])
    assert result["global"]["zones"]["head"]["score"] == 100


def test_unstable_rest_capture_is_excluded_without_restricting_speech_movement():
    frames = list(capture({SHOULDERS: 24, HEAD_X: 0.1}))
    for i, sample in enumerate(frames):
        if i < 20 and i % 2 == 0:
            sample["measures"][HEAD_X]["value"] = -0.4
        if i >= 20 and i % 2 == 0:
            sample["measures"][SHOULDERS]["value"] = -24
    reference = build_reference(frames, versions=VERSIONS)
    assert reference["measures"][HEAD_X]["reason"] == "unstable_reference_capture"
    assert reference["measures"][SHOULDERS]["comfortable"]["median"] == 24
    assert reference["measures"][SHOULDERS]["speaking"]["p05"] == -24


def test_incompatible_reference_and_total_absence_never_return_a_score():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    frames = [frame(i * 1000, {SHOULDERS: 12}) for i in range(11)]
    result = compare(reference, frames, versions=dict(VERSIONS, modelFingerprint="new"))
    assert result["global"]["reason"] == "incompatible_extractor"
    assert result["global"]["bodyScore"] is None
    result = compare(dict(reference, referencePolicyVersion="future"), frames)
    assert result["global"]["reason"] == "incompatible_reference_policy"
    assert result["global"]["bodyScore"] is None
    assert compare(None, frames)["global"]["bodyScore"] is None


def test_nonfinite_sample_and_changes_of_side_interrupt_events():
    reference = build_reference(capture({SHOULDERS: 12}), versions=VERSIONS)
    values = [20, 20, 20, float("nan"), 20, 20, 20, 0, 0, 0, 12]
    result = compare(reference, [frame(i * 1000, {SHOULDERS: value}) for i, value in enumerate(values)])
    shoulder = result["global"]["zones"]["shoulders"]
    assert shoulder["comparableObservedMs"] == 8000
    assert shoulder["events"] == []
    assert shoulder["score"] == 100


def test_short_turn_has_no_score_and_exclusion_does_not_mutate_reference():
    reference = build_reference(capture({SHOULDERS: 12, HEAD_X: 0.1}), versions=VERSIONS)
    frames = [frame(i * 1000, {SHOULDERS: 12, HEAD_X: 0.1}) for i in range(11)]
    scores = compare_reference(reference, frames, versions=VERSIONS, policy=POLICY,
                               video_window=(0, 10000), turns={"short": (0, 4000)},
                               excluded_zones=("head",))
    assert scores["turns"]["short"]["bodyScore"] is None
    assert scores["global"]["zones"]["head"]["reason"] == "user_excluded"
    assert scores["global"]["weightCoverage"] == pytest.approx(1 / 3)
    assert reference["measures"][HEAD_X]["status"] == "observed"


def test_noise_floor_is_explicit_for_every_measure_and_immutable():
    with pytest.raises(ValueError, match="noise floor"):
        ContinuityPolicy("test", {SHOULDERS: 2})
    external = dict(POLICY.noise_floors)
    policy = ContinuityPolicy("policy-v1", external)
    external[SHOULDERS] = 10
    assert policy.noise_floors[SHOULDERS] == 2
