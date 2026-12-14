"""Pruebas unitarias para preservación de señales VISUM en VisionClient (Fase 1)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

WORKER_DIR = Path(__file__).resolve().parents[1]
if str(WORKER_DIR) not in sys.path:
    sys.path.insert(0, str(WORKER_DIR))

from core.vision_client import VisionClient


def test_consolidate_batch_responses_preserves_extended_visum_signals():
    batch_1 = {
        "summary": {"total_frames_analyzed": 2},
        "frame_details": [
            {
                "valid": True,
                "eye_contact": True,
                "pose_detected": True,
                "face_detected": True,
                "shoulders_visible": True,
                "torso_visible": True,
                "hips_visible": False,
                "shoulder_slope": 0.01,
                "shoulder_tilt_deg": 0.5,
                "shoulder_width_norm": 0.44,
                "shoulder_to_face_ratio": 3.2,
                "torso_center_x": 0.50,
                "torso_tilt_deg": None,
                "neck_head_drop_ratio": 0.62,
                "head_pitch_deg": 2.0,
                "head_roll_deg": -0.5,
                "head_yaw_deg": 1.0,
                "head_center_x": 0.50,
                "head_center_y": 0.24,
                "hands_visible": True,
                "hands_active": True,
                "left_wrist_xy": [0.60, 0.78],
                "right_wrist_xy": [0.40, 0.78],
            },
            {
                "valid": True,
                "eye_contact": True,
                "pose_detected": True,
                "face_detected": True,
                "shoulders_visible": True,
                "torso_visible": True,
                "hips_visible": False,
                "shoulder_slope": 0.01,
                "shoulder_tilt_deg": 1.5,
                "shoulder_width_norm": 0.42,
                "shoulder_to_face_ratio": 3.0,
                "torso_center_x": 0.51,
                "torso_tilt_deg": None,
                "neck_head_drop_ratio": 0.60,
                "head_pitch_deg": 4.0,
                "head_roll_deg": 0.5,
                "head_yaw_deg": 2.0,
                "head_center_x": 0.51,
                "head_center_y": 0.24,
                "hands_visible": True,
                "hands_active": True,
                "left_wrist_xy": [0.63, 0.74],
                "right_wrist_xy": [0.37, 0.74],
            },
        ],
    }
    batch_2 = {
        "summary": {"total_frames_analyzed": 2},
        "frame_details": [
            {
                "valid": True,
                "eye_contact": False,
                "pose_detected": True,
                "face_detected": True,
                "shoulders_visible": True,
                "torso_visible": True,
                "hips_visible": True,
                "shoulder_slope": 0.02,
                "shoulder_tilt_deg": 2.5,
                "shoulder_width_norm": 0.40,
                "shoulder_to_face_ratio": 2.8,
                "torso_center_x": 0.52,
                "torso_tilt_deg": 4.0,
                "neck_head_drop_ratio": 0.58,
                "head_pitch_deg": 6.0,
                "head_roll_deg": 1.5,
                "head_yaw_deg": 3.0,
                "head_center_x": 0.52,
                "head_center_y": 0.26,
                "hands_visible": False,
                "hands_active": False,
                "left_wrist_xy": None,
                "right_wrist_xy": None,
            },
            {
                "valid": True,
                "eye_contact": False,
                "pose_detected": True,
                "face_detected": True,
                "shoulders_visible": False,
                "torso_visible": False,
                "hips_visible": False,
                "shoulder_slope": 0.02,
                "shoulder_tilt_deg": None,
                "shoulder_width_norm": None,
                "shoulder_to_face_ratio": None,
                "torso_center_x": 0.53,
                "torso_tilt_deg": None,
                "neck_head_drop_ratio": None,
                "head_pitch_deg": 8.0,
                "head_roll_deg": 2.5,
                "head_yaw_deg": 4.0,
                "head_center_x": 0.53,
                "head_center_y": 0.26,
                "hands_visible": False,
                "hands_active": False,
                "left_wrist_xy": None,
                "right_wrist_xy": None,
            },
        ],
    }

    consolidated = VisionClient.consolidate_batch_responses([batch_1, batch_2])
    assert consolidated is not None
    summary = consolidated["summary"]

    assert summary["total_frames_analyzed"] == 4
    assert summary["eye_contact_pct"] == 50.0
    assert summary["hands_visible_pct"] == 50.0
    assert summary["face_detected_pct"] == 100.0
    assert summary["shoulders_visible_pct"] == 75.0
    assert summary["torso_visible_pct"] == 75.0
    assert summary["hips_visible_pct"] == 25.0
    assert summary["head_pitch_median_deg"] == pytest.approx(5.0, abs=0.01)
    assert summary["head_roll_median_deg"] == pytest.approx(1.0, abs=0.01)
    assert summary["head_yaw_median_deg"] == pytest.approx(2.5, abs=0.01)
    assert summary["head_sway_std"] > 0.0
    assert summary["shoulder_tilt_median_deg"] == pytest.approx(1.5, abs=0.01)
    assert summary["shoulder_to_face_ratio_median"] == pytest.approx(3.0, abs=0.01)
    assert summary["torso_tilt_median_deg"] == pytest.approx(4.0, abs=0.01)
    assert summary["neck_head_drop_median"] == pytest.approx(0.60, abs=0.001)
    assert summary["hand_motion_mean"] == pytest.approx(0.05, abs=0.001)
    assert consolidated["frame_quality"] == summary["frame_quality"]
    assert len(consolidated["frame_details"]) == 4


def test_single_batch_preserves_frame_quality_and_extended_summary(tmp_path):
    frame_file = tmp_path / "frame_00001.jpg"
    frame_file.write_bytes(b"\xff\xd8\xff\xd9")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "status": "success",
        "summary": {
            "eye_contact_pct": 100.0,
            "hands_visible_pct": 100.0,
            "hands_active_pct": 50.0,
            "shoulder_stability_score": 95.0,
            "body_sway_std": 0.004,
            "total_frames_analyzed": 1,
            "head_pitch_median_deg": 3.5,
            "shoulder_to_face_ratio_median": 3.6,
            "frame_quality": {
                "face_pct": 100.0,
                "shoulders_pct": 100.0,
                "torso_pct": 100.0,
                "hips_pct": 0.0,
                "hands_pct": 100.0,
            },
        },
        "frame_details": [
            {
                "valid": True,
                "eye_contact": True,
                "pose_detected": True,
                "head_pitch_deg": 3.5,
                "shoulder_to_face_ratio": 3.6,
            }
        ],
    }

    client = VisionClient(base_url="http://vision.local")
    with patch("core.vision_client.requests.post", return_value=mock_resp):
        res = client.analyze_batch([str(frame_file)])

    assert res is not None
    assert res["summary"]["head_pitch_median_deg"] == 3.5
    assert res["frame_quality"]["shoulders_pct"] == 100.0
    assert res["frame_details"][0]["frame_name"] == "frame_00001.jpg"
    assert res["frame_details"][0]["shoulder_to_face_ratio"] == 3.6
