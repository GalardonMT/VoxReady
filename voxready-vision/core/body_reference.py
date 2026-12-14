"""Build a seated reference and compare only observed time against it."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import floor, isclose, isfinite
from statistics import median
from types import MappingProxyType

from .body_measurements import MEASUREMENT_SCHEMA_VERSION, MEASURE_SPECS, QUALITY_POLICY_VERSION


Interval = tuple[int, int]
ZONES = {
    zone: tuple(name for name in MEASURE_SPECS if name.startswith(f"{zone}."))
    for zone in ("head", "shoulders", "torso")
}
PHASES = {"comfortable": (0, 10_000), "speaking": (10_000, 35_000)}
SLOT_MS = 500
SLOT_TOLERANCE_MS = 150
MIN_CAPTURE_COVERAGE = 0.80
REFERENCE_POLICY_VERSION = "seated-reference-draft-v1"
# Draft signal-quality limits on variation during the comfortable phase only.
MAX_COMFORTABLE_SPREAD = {"deg": 30.0, "shoulder_width": 0.35}
MEASUREMENT_VERSIONS = (
    "measurementSchemaVersion", "extractorVersion", "modelFingerprint", "qualityPolicyVersion",
)


def _number(value):
    return type(value) in (int, float) and isfinite(value)


@dataclass(frozen=True)
class ContinuityPolicy:
    """Caller supplies a version and explicit noise floors in each measure's unit."""

    version: str
    noise_floors: Mapping[str, float]
    max_gap_ms: int = 1_500
    min_event_ms: int = 3_000
    min_coverage: float = 0.70
    min_observed_ms: int = 5_000

    def __post_init__(self):
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("A scoring policy version is required")
        if set(self.noise_floors) != set(MEASURE_SPECS) or any(
            not _number(value) or value <= 0 for value in self.noise_floors.values()
        ):
            raise ValueError("Provide a positive finite noise floor for each measure")
        if any(type(value) is not int or value <= 0 for value in (
            self.max_gap_ms, self.min_event_ms, self.min_observed_ms,
        )) or not _number(self.min_coverage) or not 0 < self.min_coverage <= 1:
            raise ValueError("Invalid time or coverage thresholds")
        object.__setattr__(self, "noise_floors", MappingProxyType(dict(self.noise_floors)))


def _measurement_versions(versions):
    keys = {key: versions.get(key) for key in MEASUREMENT_VERSIONS}
    if any(not isinstance(value, str) or not value.strip() for value in keys.values()):
        raise ValueError("Measurement and model versions are required")
    if (keys["measurementSchemaVersion"] != MEASUREMENT_SCHEMA_VERSION
            or keys["qualityPolicyVersion"] != QUALITY_POLICY_VERSION):
        raise ValueError("Unsupported measurement or quality policy version")
    return keys


def _ordered_frames(frames):
    previous = -1
    for frame in frames:
        timestamp = frame["timestampMs"]
        if type(timestamp) is not int or timestamp <= previous:
            raise ValueError("Frame timestamps must increase strictly from a nonnegative time")
        previous = timestamp
        yield frame


def _read(frame, name):
    measurement = frame["measures"].get(name, {})
    value = measurement.get("value")
    if measurement.get("status") == "observed" and _number(value):
        return value
    return None


def _unwrap(value, center):
    return center + (value - center + 180) % 360 - 180


def _percentile(values, fraction):
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = floor(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (index - lower) * (ordered[upper] - ordered[lower])


def _capture_stats(frames, name, phase):
    samples = [(frame["timestampMs"], frame["sequenceNo"], _read(frame, name)) for frame in frames]
    observed = sum(
        end - start
        for (start, first_slot, a), (end, second_slot, b) in zip(samples, samples[1:])
        if a is not None and b is not None and second_slot == first_slot + 1
    )
    start, end = PHASES[phase]
    values = [value for _, _, value in samples if value is not None]
    stats = {"median": None, "observedMs": observed, "coverage": observed / (end - start),
             "sampleCount": len(values)}
    if phase == "comfortable":
        stats["mad"] = None
    else:
        stats.update(p05=None, p95=None)
    return stats, values


def _reference_measure(name, phases, excluded):
    unit = MEASURE_SPECS[name][0]
    result = {"unit": unit, "status": "unavailable", "reason": "insufficient_coverage",
              "comfortable": None, "speaking": None}
    if excluded:
        return dict(result, reason="user_excluded")

    comfortable, rest_values = _capture_stats(phases["comfortable"], name, "comfortable")
    speaking, speech_values = _capture_stats(phases["speaking"], name, "speaking")
    result.update(comfortable=comfortable, speaking=speaking)
    if min(comfortable["coverage"], speaking["coverage"]) < MIN_CAPTURE_COVERAGE:
        absent = Counter(
            reading["reason"] for frames in phases.values() for frame in frames
            if (reading := frame["measures"].get(name, {})).get("reason")
        )
        result["unavailabilityCounts"] = dict(sorted(absent.items()))
        return result

    if unit == "deg":
        # Find a rest anchor that minimizes the total shortest angular distance.
        anchor = min(rest_values, key=lambda x: sum(abs(_unwrap(y, x) - x) for y in rest_values))
        rest_values = [_unwrap(value, anchor) for value in rest_values]
        center = median(rest_values)
        speech_values = [_unwrap(value, center) for value in speech_values]
        all_values = rest_values + speech_values
        if max(all_values) - min(all_values) >= 180:
            return dict(result, reason="framing_not_comparable")

    comfortable_spread = _percentile(rest_values, 0.90) - _percentile(rest_values, 0.10)
    if comfortable_spread > MAX_COMFORTABLE_SPREAD[unit]:
        return dict(result, reason="unstable_reference_capture")

    center = median(rest_values)
    comfortable.update(median=center, mad=median(abs(value - center) for value in rest_values))
    speaking.update(median=median(speech_values), p05=_percentile(speech_values, 0.05),
                    p95=_percentile(speech_values, 0.95))
    return dict(result, status="observed", reason=None)


def _framing_summary(frames, *, include_nose):
    framing = [frame["framing"] for frame in frames if frame.get("framing") is not None]
    if not framing:
        return None
    nose = [item["nose"] for item in framing if include_nose and item["nose"] is not None]
    return {
        "aspectRatio": median(item["aspectRatio"] for item in framing),
        "shoulderScale": median(item["shoulderScale"] for item in framing),
        "shoulderCenter": {axis: median(item["shoulderCenter"][axis] for item in framing) for axis in ("x", "y")},
        "nose": {axis: median(point[axis] for point in nose) for axis in ("x", "y")} if nose else None,
    }


def build_reference(frames: Iterable[dict], *, versions: Mapping[str, str], excluded_zones=()) -> dict:
    """Aggregate the extractor's measurements tagged with capture phase and slot."""
    versions = _measurement_versions(versions)
    excluded = set(excluded_zones)
    if excluded - ZONES.keys():
        raise ValueError("Unknown excluded zone")

    phases = {phase: [] for phase in PHASES}
    previous_slot = -1
    for frame in _ordered_frames(frames):
        slot, time = frame["sequenceNo"], frame["timestampMs"]
        phase = frame["phase"]
        start, end = PHASES.get(phase, (-1, -1))
        if (type(slot) is not int or slot <= previous_slot or not start <= time < end
                or not start <= slot * SLOT_MS < end or abs(time - slot * SLOT_MS) > SLOT_TOLERANCE_MS):
            raise ValueError("Capture phase or sample slot is not valid")
        previous_slot = slot
        phases[phase].append(frame)

    measures = {
        name: _reference_measure(name, phases, zone in excluded)
        for zone, names in ZONES.items() for name in names
    }
    count = sum(measure["status"] == "observed" for measure in measures.values())
    status = "valid" if count == len(measures) else "partial" if count else "unavailable"
    framing = None
    if count and "shoulders" not in excluded:
        framing = _framing_summary(phases["comfortable"], include_nose="head" not in excluded)
    return {
        "captureProtocolVersion": "capture-seated-v1",
        "referencePolicyVersion": REFERENCE_POLICY_VERSION,
        "versions": versions,
        "status": status,
        "posture": "seated",
        "excludedZones": [zone for zone in ZONES if zone in excluded],
        "measures": measures,
        "framing": framing,
    }


def _comparable_framing(reference, current):
    if reference is None or current is None:
        return False
    if not isclose(reference["aspectRatio"], current["aspectRatio"], rel_tol=0.005):
        return False
    if abs(current["shoulderScale"] / reference["shoulderScale"] - 1) > 0.20:
        return False
    for key in ("shoulderCenter", "nose"):
        before, after = reference[key], current[key]
        if before is not None and after is not None:
            if any(abs(before[axis] - after[axis]) > 0.10 for axis in ("x", "y")):
                return False
    return True


def check_reference(reference: dict, frames: Iterable[dict], *, reference_id: str,
                    versions: Mapping[str, str], excluded_zones=(),
                    capture_protocol="capture-seated-v1") -> dict:
    """Check observability in each phase; compare framing only at comfortable rest."""
    if capture_protocol == "capture-seated-v1":
        phases = {"recheck": (0, 5_000)}
        policy_version = "seated-recheck-draft-v1"
    elif capture_protocol == "capture-seated-recheck-v2":
        phases = {"comfortable": (0, 5_000), "speaking": (5_000, 15_000)}
        policy_version = "seated-recheck-draft-v2"
    elif capture_protocol == "capture-seated-recheck-v3":
        phases = {"comfortable": (0, 10_000), "speaking": (10_000, 25_000)}
        policy_version = "seated-recheck-draft-v3"
    else:
        raise ValueError("Unsupported recheck protocol")
    duration = max(end for _, end in phases.values())
    versions = _measurement_versions(versions)
    excluded = set(excluded_zones) | set(reference["excludedZones"])
    if excluded - ZONES.keys():
        raise ValueError("Unknown excluded zone")
    ordered = list(_ordered_frames(frames))
    previous_slot = -1
    for frame in ordered:
        slot, timestamp = frame["sequenceNo"], frame["timestampMs"]
        start, end = phases.get(frame["phase"], (-1, -1))
        if (type(slot) is not int or not previous_slot < slot < duration // SLOT_MS
                or not start <= timestamp < end or not start <= slot * SLOT_MS < end
                or abs(timestamp - slot * SLOT_MS) > SLOT_TOLERANCE_MS):
            raise ValueError("Recheck phase or sample slot is not valid")
        previous_slot = slot

    compatible = reference["versions"] == versions and reference["referencePolicyVersion"] == REFERENCE_POLICY_VERSION
    measures = {}
    for name in MEASURE_SPECS:
        baseline = reference["measures"][name]
        observed = count = 0
        sufficient = True
        for phase, (start, end) in phases.items():
            values = [(frame["timestampMs"], frame["sequenceNo"], _read(frame, name))
                      for frame in ordered if frame["phase"] == phase]
            phase_observed = sum(
                b_time - a_time for (a_time, first_slot, a), (b_time, second_slot, b) in zip(values, values[1:])
                if a is not None and b is not None and second_slot == first_slot + 1
            )
            sufficient = sufficient and phase_observed / (end - start) >= MIN_CAPTURE_COVERAGE
            observed += phase_observed
            count += sum(value is not None for _, _, value in values)
        if name.split(".")[0] in excluded:
            reason = "user_excluded"
            observed = count = 0
        elif not compatible:
            reason = "incompatible_extractor"
        elif baseline["status"] != "observed":
            reason = baseline["reason"]
        elif not sufficient:
            reason = "insufficient_coverage"
        else:
            reason = None
        measures[name] = {"status": "unavailable" if reason else "observed", "reason": reason,
                          "observedMs": observed, "coverage": observed / duration, "sampleCount": count}

    framing = _framing_summary(
        [frame for frame in ordered if frame["phase"] != "speaking"], include_nose="head" not in excluded,
    )
    comparable = compatible and _comparable_framing(reference["framing"], framing)
    if not comparable:
        for measure in measures.values():
            if measure["status"] == "observed":
                measure.update(status="unavailable", reason="framing_not_comparable")
    available = [name for name, measure in measures.items() if measure["status"] == "observed"]
    status = "valid" if len(available) == len(measures) else "partial" if available else "unavailable"
    if not available or "shoulders" in excluded:
        framing = None
    return {
        "referenceId": reference_id,
        "versions": versions,
        "referencePolicyVersion": reference["referencePolicyVersion"],
        "recheckPolicyVersion": policy_version,
        "status": status,
        "excludedZones": [zone for zone in ZONES if zone in excluded],
        "availableMeasures": available,
        "framing": framing,
        "framingComparable": comparable,
        "measures": measures,
    }


def _intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    intersections = []
    i = j = 0
    while i < len(a) and j < len(b):
        start, end = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if start < end:
            intersections.append((start, end))
        if a[i][1] <= b[j][1]:
            i += 1
        else:
            j += 1
    return intersections


def _union(intervals: Iterable[Interval]) -> list[Interval]:
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _duration(intervals):
    return sum(end - start for start, end in intervals)


def _adequate(observed, duration, policy):
    return observed >= policy.min_observed_ms and observed / duration >= policy.min_coverage


def _reference_band(reference, floor_value):
    rest, speech = reference["comfortable"], reference["speaking"]
    center = rest["median"]
    epsilon = max(3 * 1.4826 * rest["mad"], floor_value)
    return center, min(center, speech["p05"]) - epsilon, max(center, speech["p95"]) + epsilon


def _measure_timeline(frames, name, reference, policy, video_window):
    center, low, high = _reference_band(reference, policy.noise_floors[name])
    if reference["unit"] == "deg" and (center - low >= 180 or high - center >= 180):
        return {"observed": [], "events": [], "gaps": [], "reason": "framing_not_comparable"}

    def side(value):
        if reference["unit"] == "deg":
            value = _unwrap(value, center)
        return -1 if value < low else 1 if value > high else 0

    samples = [(frame["timestampMs"], _read(frame, name)) for frame in frames]
    observed = []
    runs = []
    previous_side = 0
    gaps = []
    for (start, a), (end, b) in zip(samples, samples[1:]):
        long_gap = end - start > policy.max_gap_ms
        start, end = max(start, video_window[0]), min(end, video_window[1])
        if start >= end:
            continue
        if long_gap:
            gaps.append((start, end))
        if long_gap or a is None or b is None:
            previous_side = 0
            continue
        observed.append((start, end))
        a_side, b_side = side(a), side(b)
        if a_side and a_side == b_side:
            if previous_side == a_side and runs[-1][1] == start:
                runs[-1] = (runs[-1][0], end)
            else:
                runs.append((start, end))
            previous_side = a_side
        else:
            previous_side = 0
    return {
        "observed": _union(observed),
        "events": [(start, end) for start, end in runs if end - start >= policy.min_event_ms],
        "reason": "framing_not_comparable" if any(
            frame["measures"].get(name, {}).get("reason") == "framing_not_comparable" for frame in frames
        ) else "insufficient_coverage",
        "gaps": _union(gaps),
    }


def _technical_frame_coverage(reference, frames):
    """Only independent image-context changes invalidate measurements in an interview.

    Shoulder/nose positions, scale and angles are intentionally not compared here:
    their movement is the signal being evaluated, rather than proof of a camera change.
    Normal resize for transport must be consistent; an image-size change within the
    interview is treated as unobservable until the original image context returns.
    """
    expected_aspect = (reference.get("framing") or {}).get("aspectRatio")
    expected_size = None
    for frame in frames:
        image_size = frame.get("imageSize")
        if expected_size is None and image_size is not None:
            expected_size = image_size
        aspect = (frame.get("framing") or {}).get("aspectRatio")
        incompatible_aspect = expected_aspect is not None and aspect is not None and (
            not _number(aspect) or aspect <= 0 or not isclose(aspect, expected_aspect, rel_tol=0.005)
        )
        changed_size = image_size is not None and expected_size != image_size
        if incompatible_aspect or changed_size:
            yield dict(frame, measures={name: dict(reading, value=None, status="unavailable",
                                                  reason="framing_not_comparable")
                                        for name, reading in frame["measures"].items()})
        else:
            yield frame


def _score_window(timelines, window, policy, reason):
    duration = window[1] - window[0]
    zones = {}
    for zone, names in ZONES.items():
        available = {}
        observed_supports = []
        quality = {}
        for name in names:
            timeline = timelines.get(name, {"observed": [], "events": [], "reason": reason})
            support = _intersect(timeline["observed"], [window])
            ms = _duration(support)
            eligible = _adequate(ms, duration, policy)
            measure_reason = timeline["reason"]
            if _intersect(timeline.get("gaps", []), [window]):
                measure_reason = "insufficient_temporal_resolution"
            quality[name] = {"coverage": ms / duration, "comparableObservedMs": ms,
                             "reason": None if eligible else measure_reason}
            if "gaps" in timeline:
                observed_supports.append(support)
            if eligible:
                available[name] = support

        supports = list(available.values()) if available else observed_supports
        intersection = [window] if supports else []
        for support in supports:
            intersection = _intersect(intersection, support)
        ms = _duration(intersection)
        sustained = _intersect(_union(
            event for name in available for event in timelines[name]["events"]
        ), intersection)
        sustained_ms = _duration(sustained)
        score = 100 * (1 - sustained_ms / ms) if available and _adequate(ms, duration, policy) else None
        zone_reason = None
        if score is None:
            reasons = {entry["reason"] for entry in quality.values()}
            if available:
                zone_reason = "insufficient_joint_coverage"
            elif len(reasons) == 1:
                zone_reason = reasons.pop()
            else:
                zone_reason = "insufficient_coverage"
        zones[zone] = {
            "score": score,
            "status": "unavailable" if score is None else "valid" if len(available) == len(names) else "partial",
            "reason": zone_reason,
            "comparableObservedMs": ms,
            "sustainedOutsideObservedMs": sustained_ms,
            "coverage": ms / duration,
            "events": [list(interval) for interval in sustained] if score is not None else [],
            "evaluatedMeasures": list(available) if score is not None else [],
            "measureQuality": quality,
        }

    evaluated = [zone for zone, result in zones.items() if result["score"] is not None]
    return {
        "bodyScore": sum(zones[zone]["score"] for zone in evaluated) / len(evaluated) if evaluated else None,
        "status": "unavailable" if not evaluated else
        "valid" if all(zone["status"] == "valid" for zone in zones.values()) else "partial",
        "reason": None if evaluated else reason or "insufficient_coverage",
        "evaluatedZones": evaluated,
        "excludedZones": [zone for zone in zones if zone not in evaluated],
        "weightCoverage": len(evaluated) / len(zones),
        "zones": zones,
    }


def _validate_window(window):
    start, end = window
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise ValueError("Invalid observation window")


def compare_reference(reference: dict | None, frames: Iterable[dict], *, versions: Mapping[str, str],
                      policy: ContinuityPolicy, video_window: Interval,
                      turns: Mapping[str, Interval] | None = None, excluded_zones=()) -> dict:
    """Find sustained deviations once globally, then summarize whole video and turns."""
    versions = _measurement_versions(versions)
    _validate_window(video_window)
    turns = turns or {}
    for window in turns.values():
        _validate_window(window)
        if window[0] < video_window[0] or window[1] > video_window[1]:
            raise ValueError("A turn must be inside the video window")
    excluded = set(excluded_zones) | set(reference.get("excludedZones", ()) if reference else ())
    if excluded - ZONES.keys():
        raise ValueError("Unknown excluded zone")

    reason = None
    timelines = {}
    if reference is None:
        reason = "reference_unavailable"
    elif reference.get("referencePolicyVersion") != REFERENCE_POLICY_VERSION:
        reason = "incompatible_reference_policy"
    elif reference["versions"] != versions:
        reason = "incompatible_extractor"
    else:
        frames = list(_technical_frame_coverage(reference, _ordered_frames(frames)))
        for zone, names in ZONES.items():
            for name in names:
                measure = reference["measures"][name]
                if zone in excluded or measure["status"] != "observed":
                    timelines[name] = {"observed": [], "events": [],
                                       "reason": "user_excluded" if zone in excluded else measure["reason"]}
                else:
                    timelines[name] = _measure_timeline(frames, name, measure, policy, video_window)

    return {
        "scoringVersion": policy.version,
        "global": _score_window(timelines, video_window, policy, reason),
        "turns": {key: _score_window(timelines, window, policy, reason) for key, window in turns.items()},
    }
