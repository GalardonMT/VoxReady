"""Frontal 2D measurements from the MediaPipe Tasks pose landmark schema."""

from math import atan2, degrees, hypot, isfinite


MEASUREMENT_SCHEMA_VERSION = "body-2d-v1"
QUALITY_POLICY_VERSION = "quality-draft-v1"
MIN_POINT_CONFIDENCE = 0.60
MIN_SHOULDER_SCALE = 0.15
MIN_RELATIVE_AXIS_LENGTH = 0.10

SHOULDERS = (11, 12)
EARS = (7, 8)
HIPS = (23, 24)
NOSE = (0,)

MEASURE_SPECS = {
    "shoulders.rollDeg": ("deg", SHOULDERS),
    "head.rollRelativeDeg": ("deg", SHOULDERS + EARS),
    "head.offsetX": ("shoulder_width", SHOULDERS + NOSE),
    "head.offsetY": ("shoulder_width", SHOULDERS + NOSE),
    "torso.rollDeg": ("deg", SHOULDERS + HIPS),
}


def _finite_number(value):
    return value is not None and isfinite(value)


def _confidence(points, field):
    values = [getattr(point, field, None) for point in points]
    if not all(_finite_number(value) and 0 <= value <= 1 for value in values):
        return None
    return min(values)


def _reading(name, landmarks, reason=None):
    unit, indices = MEASURE_SPECS[name]
    points = [landmarks[i] for i in indices] if landmarks is not None else []
    visibility = _confidence(points, "visibility") if points else None
    presence = _confidence(points, "presence") if points else None
    if reason is None:
        if not all(
            _finite_number(p.x) and _finite_number(p.y) and 0 <= p.x < 1 and 0 <= p.y < 1
            for p in points
        ):
            reason = "out_of_frame"
        elif any(v is None or v < MIN_POINT_CONFIDENCE for v in (visibility, presence)):
            reason = "low_confidence"

    return {
        "value": None,
        "status": "unavailable",
        "reason": reason,
        "unit": unit,
        "quality": {"minVisibility": visibility, "minPresence": presence},
    }


def _observe(reading, value):
    reading.update(value=value, status="observed", reason=None)


def measure_body_frame(poses, width: int, height: int, timestamp_ms: int) -> dict:
    """Measure one unmirrored frame. Times come from capture or video decoding."""
    if type(timestamp_ms) is not int or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a nonnegative integer")

    decoded = width > 0 and height > 0
    frame = {
        "timestampMs": timestamp_ms,
        "decoded": decoded,
        "poseDetected": decoded and bool(poses),
        "detectedPoseCount": len(poses) if decoded else 0,
        "framing": None,
        "measures": {},
    }
    if not decoded or len(poses) != 1 or len(poses[0]) <= max(HIPS):
        if not decoded:
            reason = "invalid_image"
        elif len(poses) > 1:
            reason = "multiple_people"
        else:
            reason = "not_detected"
        frame["measures"] = {name: _reading(name, None, reason) for name in MEASURE_SPECS}
        return frame

    landmarks = poses[0]
    measures = {name: _reading(name, landmarks) for name in MEASURE_SPECS}
    frame["measures"] = measures

    shoulder = measures["shoulders.rollDeg"]
    reason = shoulder["reason"]
    if reason is None:
        left, right = (landmarks[i] for i in SHOULDERS)
        dx = (left.x - right.x) * width
        dy = (left.y - right.y) * height
        scale = hypot(dx, dy)
        if scale / width < MIN_SHOULDER_SCALE:
            reason = "insufficient_scale"
        elif dx <= 0:
            reason = "framing_not_comparable"

    if reason is not None:
        for reading in measures.values():
            if reading["reason"] is None:
                reading["reason"] = reason
        return frame

    sx = (left.x + right.x) / 2
    sy = (left.y + right.y) / 2
    shoulder_roll = degrees(atan2(dy, dx))
    _observe(shoulder, shoulder_roll)
    framing = {
        "aspectRatio": width / height,
        "shoulderScale": scale / width,
        "shoulderCenter": {"x": sx, "y": sy},
        "nose": None,
    }
    frame["framing"] = framing

    head_roll = measures["head.rollRelativeDeg"]
    if head_roll["reason"] is None:
        left_ear, right_ear = (landmarks[i] for i in EARS)
        ear_dx = (left_ear.x - right_ear.x) * width
        ear_dy = (left_ear.y - right_ear.y) * height
        if hypot(ear_dx, ear_dy) / scale < MIN_RELATIVE_AXIS_LENGTH:
            head_roll["reason"] = "insufficient_scale"
        elif ear_dx <= 0:
            head_roll["reason"] = "framing_not_comparable"
        else:
            relative_angle = degrees(atan2(ear_dy, ear_dx)) - shoulder_roll
            _observe(head_roll, (relative_angle + 180) % 360 - 180)

    head_offset_x = measures["head.offsetX"]
    if head_offset_x["reason"] is None:
        nose = landmarks[0]
        nose_dx = (nose.x - sx) * width
        nose_dy = (nose.y - sy) * height
        _observe(head_offset_x, (nose_dx * dx + nose_dy * dy) / scale**2)
        _observe(measures["head.offsetY"], (-nose_dx * dy + nose_dy * dx) / scale**2)
        framing["nose"] = {"x": nose.x, "y": nose.y}

    torso = measures["torso.rollDeg"]
    if torso["reason"] is None:
        left_hip, right_hip = (landmarks[i] for i in HIPS)
        hx = (left_hip.x + right_hip.x) / 2
        hy = (left_hip.y + right_hip.y) / 2
        torso_dx = (sx - hx) * width
        torso_dy = (hy - sy) * height
        if hy <= sy or left_hip.x <= right_hip.x:
            torso["reason"] = "framing_not_comparable"
        elif hypot(torso_dx, torso_dy) / scale < MIN_RELATIVE_AXIS_LENGTH:
            torso["reason"] = "insufficient_scale"
        else:
            _observe(torso, degrees(atan2(torso_dx, torso_dy)))

    return frame
