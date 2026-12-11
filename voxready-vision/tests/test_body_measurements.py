import math
from types import SimpleNamespace

import pytest

from core.body_measurements import measure_body_frame


def seated_pose(width=640, height=360):
    # Pixel offsets use equal scale on both axes, regardless of image shape.
    points = [SimpleNamespace(x=0.5, y=0.5, visibility=0.9, presence=0.9) for _ in range(33)]
    for index, (x, y) in {
        0: (0, -90), 7: (30, -100), 8: (-30, -100),
        11: (80, 10), 12: (-80, -10), 23: (60, 130), 24: (-100, 130),
    }.items():
        points[index].x = 0.5 + x / width
        points[index].y = 0.5 + y / height
    return points


def measures(points, width=640, height=360):
    return measure_body_frame([points], width, height, 1250)["measures"]


def test_signed_angles_relative_head_and_timestamp():
    frame = measure_body_frame([seated_pose()], 640, 360, 1250)
    result = frame["measures"]
    tilt = math.degrees(math.atan2(20, 160))
    assert frame["timestampMs"] == 1250
    assert result["shoulders.rollDeg"]["value"] == pytest.approx(tilt)
    assert result["head.rollRelativeDeg"]["value"] == pytest.approx(-tilt)
    assert result["head.offsetX"]["value"] == pytest.approx(-1800 / (160**2 + 20**2))
    assert result["head.offsetY"]["value"] == pytest.approx(-14400 / (160**2 + 20**2))
    assert result["torso.rollDeg"]["value"] == pytest.approx(math.degrees(math.atan2(20, 130)))


def test_measures_use_pixel_geometry_and_are_invariant_to_uniform_resizing():
    pose = seated_pose()
    standard = measures(pose)
    resized = measures(pose, 1280, 720)
    wider = measures(seated_pose(width=800), 800, 360)
    for name, reading in standard.items():
        assert resized[name]["value"] == pytest.approx(reading["value"])
        assert wider[name]["value"] == pytest.approx(reading["value"])


@pytest.mark.parametrize("attribute, value, reason", [
    ("y", 1.02, "out_of_frame"),
    ("visibility", 0.59, "low_confidence"),
    ("presence", 0.59, "low_confidence"),
    ("presence", None, "low_confidence"),
    ("presence", float("nan"), "low_confidence"),
])
def test_hidden_hip_does_not_remove_head_or_shoulders(attribute, value, reason):
    pose = seated_pose()
    setattr(pose[23], attribute, value)
    result = measures(pose)
    assert result["torso.rollDeg"]["value"] is None
    assert result["torso.rollDeg"]["reason"] == reason
    assert all(reading["status"] == "observed" for name, reading in result.items()
               if not name.startswith("torso."))


def test_hidden_ear_removes_tilt_but_keeps_relative_head_position():
    pose = seated_pose()
    pose[7].visibility = 0.2
    result = measures(pose)
    assert result["head.rollRelativeDeg"]["value"] is None
    assert result["head.rollRelativeDeg"]["quality"]["minVisibility"] == 0.2
    assert result["head.offsetY"]["status"] == "observed"


@pytest.mark.parametrize("count, reason", [(0, "not_detected"), (2, "multiple_people")])
def test_decodable_frame_can_lack_evaluable_pose(count, reason):
    frame = measure_body_frame([seated_pose()] * count, 640, 360, 0)
    assert frame["decoded"]
    assert frame["poseDetected"] is bool(count)
    assert all(v["value"] is None and v["reason"] == reason for v in frame["measures"].values())


def test_insufficient_scale_and_reversed_shoulder_axis_are_excluded():
    pose = seated_pose()
    pose[11].x = pose[12].x + 0.01
    assert measures(pose)["shoulders.rollDeg"]["reason"] == "insufficient_scale"
    pose = seated_pose()
    pose[11], pose[12] = pose[12], pose[11]
    assert all(v["reason"] == "framing_not_comparable" for v in measures(pose).values())


def test_unusable_ear_and_hip_axes_do_not_become_zero_angles():
    pose = seated_pose()
    pose[7].x = pose[8].x + 0.0001
    pose[7].y = pose[8].y + 0.0001
    pose[23].y = pose[24].y = 0.4
    result = measures(pose)
    assert result["head.rollRelativeDeg"]["value"] is None
    assert result["head.rollRelativeDeg"]["reason"] == "insufficient_scale"
    assert result["torso.rollDeg"]["value"] is None
    assert result["shoulders.rollDeg"]["status"] == "observed"


def test_invalid_image_and_malformed_timestamp():
    assert measure_body_frame([], 0, 0, 17)["measures"]["torso.rollDeg"]["reason"] == "invalid_image"
    with pytest.raises(ValueError, match="timestamp_ms"):
        measure_body_frame([], 640, 360, -1)
