"""Pruebas unitarias para el extractor de métricas VISUM (Fase 1 · Línea Base Corporal)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import io
import math
import sys
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
import pytest
from starlette.datastructures import UploadFile

VISION_DIR = Path(__file__).resolve().parents[1]
if str(VISION_DIR) not in sys.path:
    sys.path.insert(0, str(VISION_DIR))

from core.analyzer import (
    MultimodalVisionAnalyzer,
    aggregate_frame_metrics,
    extract_face_metrics,
    extract_pose_metrics,
)


@dataclass
class _LM:
    x: float
    y: float
    z: float = 0.0
    visibility: float = 1.0
    presence: float | None = None


def _make_face_landmarks(
    *,
    eye_a=(0.42, 0.30, 0.0),
    eye_b=(0.58, 0.30, 0.0),
    forehead=(0.50, 0.18, 0.0),
    chin=(0.50, 0.42, 0.0),
    nose=(0.50, 0.32, -0.04),
    left_iris=(0.46, 0.30, 0.0),
    right_iris=(0.54, 0.30, 0.0),
) -> List[_LM]:
    lms = [_LM(0.5, 0.3, 0.0) for _ in range(478)]
    lms[1] = _LM(*nose)
    lms[10] = _LM(*forehead)
    lms[33] = _LM(*eye_a)
    lms[152] = _LM(*chin)
    lms[263] = _LM(*eye_b)
    lms[468] = _LM(*left_iris)
    lms[473] = _LM(*right_iris)
    return lms


def _make_pose_landmarks(
    *,
    nose=(0.50, 0.28, 0.0, 1.0),
    l_sh=(0.68, 0.50, 0.0, 1.0),
    r_sh=(0.32, 0.50, 0.0, 1.0),
    l_wr=(0.64, 0.78, 0.0, 0.95),
    r_wr=(0.36, 0.78, 0.0, 0.95),
    l_hip=(0.62, 0.88, 0.0, 0.95),
    r_hip=(0.38, 0.88, 0.0, 0.95),
    fingers_visible: bool = True,
) -> List[_LM]:
    lms = [_LM(0.5, 0.5, 0.0, 0.0) for _ in range(33)]
    lms[0] = _LM(*nose)
    lms[11] = _LM(*l_sh)
    lms[12] = _LM(*r_sh)
    lms[15] = _LM(*l_wr)
    lms[16] = _LM(*r_wr)
    if fingers_visible:
        # Puntos de mano (meñique, índice, pulgar) coherentes con las muñecas
        lms[17] = _LM(l_wr[0] - 0.02, l_wr[1] + 0.02, l_wr[2], l_wr[3])
        lms[19] = _LM(l_wr[0] - 0.03, l_wr[1] + 0.01, l_wr[2], l_wr[3])
        lms[21] = _LM(l_wr[0] - 0.02, l_wr[1], l_wr[2], l_wr[3])
        lms[18] = _LM(r_wr[0] + 0.02, r_wr[1] + 0.02, r_wr[2], r_wr[3])
        lms[20] = _LM(r_wr[0] + 0.03, r_wr[1] + 0.01, r_wr[2], r_wr[3])
        lms[22] = _LM(r_wr[0] + 0.02, r_wr[1], r_wr[2], r_wr[3])
    lms[23] = _LM(*l_hip)
    lms[24] = _LM(*r_hip)
    return lms


def test_extract_face_metrics_neutral_and_mirrored():
    neutral = extract_face_metrics(_make_face_landmarks(), 1280, 720)
    assert neutral["face_detected"] is True
    assert neutral["eye_contact"] is True
    assert neutral["head_roll_deg"] == pytest.approx(0.0, abs=0.1)
    assert neutral["head_yaw_deg"] == pytest.approx(0.0, abs=0.1)
    assert neutral["head_pitch_deg"] == pytest.approx(0.0, abs=0.1)
    assert neutral["face_scale"] == pytest.approx(0.16, abs=0.001)

    # Cámara en modo espejo (ojo 263 a la izquierda del ojo 33): roll sigue siendo 0°, no ±180°
    mirrored = extract_face_metrics(
        _make_face_landmarks(eye_a=(0.58, 0.30, 0.0), eye_b=(0.42, 0.30, 0.0)),
        1280,
        720,
    )
    assert mirrored["head_roll_deg"] == pytest.approx(0.0, abs=0.1)


def test_extract_face_metrics_detects_pitch_roll_yaw_and_missing():
    # Cabeza inclinada lateralmente (ojo derecho más bajo)
    rolled = extract_face_metrics(
        _make_face_landmarks(eye_a=(0.42, 0.28, 0.0), eye_b=(0.58, 0.34, 0.0)),
        1000,
        1000,
    )
    assert rolled["head_roll_deg"] > 15.0

    # Mentón hacia abajo (chin más lejos en +z que frente) vs mentón arriba (-z)
    chin_down = extract_face_metrics(
        _make_face_landmarks(forehead=(0.50, 0.18, -0.05), chin=(0.50, 0.42, 0.05)),
        1000,
        1000,
    )
    chin_up = extract_face_metrics(
        _make_face_landmarks(forehead=(0.50, 0.18, 0.05), chin=(0.50, 0.42, -0.05)),
        1000,
        1000,
    )
    assert chin_down["head_pitch_deg"] > 15.0
    assert chin_up["head_pitch_deg"] < -15.0

    # Giro lateral (yaw)
    turned = extract_face_metrics(
        _make_face_landmarks(eye_a=(0.42, 0.30, -0.06), eye_b=(0.58, 0.30, 0.06)),
        1000,
        1000,
    )
    assert abs(turned["head_yaw_deg"]) > 25.0

    empty = extract_face_metrics([], 1280, 720)
    assert empty["face_detected"] is False
    assert empty["head_pitch_deg"] is None


def test_extract_pose_metrics_slouching_scale_invariance_and_bounds():
    # Postura neutra de referencia
    upright = extract_pose_metrics(
        _make_pose_landmarks(l_sh=(0.68, 0.50, 0.0, 1.0), r_sh=(0.32, 0.50, 0.0, 1.0)),
        1280,
        720,
        face_scale=0.12,
        face_nose_y=0.28,
    )
    assert upright["pose_detected"] is True
    assert upright["shoulders_visible"] is True
    assert upright["torso_visible"] is True
    assert upright["hips_visible"] is True
    assert upright["hands_visible"] is True
    assert upright["hands_active"] is True
    assert upright["shoulder_tilt_deg"] == pytest.approx(0.0, abs=0.1)
    assert upright["torso_tilt_deg"] == pytest.approx(0.0, abs=0.1)
    assert upright["shoulder_to_face_ratio"] == pytest.approx(3.0, abs=0.05)

    # Persona se aleja 25% de la cámara SIN encorvarse: el ancho aparente baja, pero la razón hombros/rostro se mantiene
    farther = extract_pose_metrics(
        _make_pose_landmarks(l_sh=(0.635, 0.50, 0.0, 1.0), r_sh=(0.365, 0.50, 0.0, 1.0)),
        1280,
        720,
        face_scale=0.09,
        face_nose_y=0.335,
    )
    assert farther["shoulder_to_face_ratio"] == pytest.approx(upright["shoulder_to_face_ratio"], abs=0.05)

    # Encorvamiento real (hombros se cierran y cabeza cae hacia los hombros a igual distancia de cámara)
    slouched = extract_pose_metrics(
        _make_pose_landmarks(l_sh=(0.62, 0.48, 0.0, 1.0), r_sh=(0.38, 0.48, 0.0, 1.0)),
        1280,
        720,
        face_scale=0.12,
        face_nose_y=0.36,
    )
    assert slouched["shoulder_to_face_ratio"] < upright["shoulder_to_face_ratio"] - 0.8
    assert slouched["neck_head_drop_ratio"] < upright["neck_head_drop_ratio"]

    # Plano medio (caderas y muñecas fuera del borde inferior aunque MediaPipe reporte visibility > 0.5)
    cropped = extract_pose_metrics(
        _make_pose_landmarks(
            l_wr=(0.65, 1.12, 0.0, 0.80),
            r_wr=(0.35, 1.10, 0.0, 0.80),
            l_hip=(0.64, 1.07, 0.0, 0.70),
            r_hip=(0.36, 1.06, 0.0, 0.70),
        ),
        1280,
        720,
        face_scale=0.12,
        face_nose_y=0.28,
    )
    assert cropped["shoulders_visible"] is True
    assert cropped["hips_visible"] is False
    assert cropped["torso_tilt_deg"] is None
    assert cropped["hands_visible"] is False
    assert cropped["left_wrist_xy"] is None
    assert cropped["right_wrist_xy"] is None


def test_extract_pose_metrics_rejects_phantom_bottom_edge_wrists_and_missing_fingers():
    # Regresión real (sesión 099879eb): MediaPipe extrapola muñeca en borde inferior y=0.95..1.01
    bottom_edge = extract_pose_metrics(
        _make_pose_landmarks(
            l_sh=(0.74, 0.85, 0.0, 0.99),
            r_sh=(0.36, 0.86, 0.0, 0.99),
            l_wr=(0.70, 0.96, 0.0, 0.80),
            r_wr=(0.30, 0.97, 0.0, 0.85),
            l_hip=(0.68, 1.30, 0.0, 0.50),
            r_hip=(0.38, 1.30, 0.0, 0.50),
        ),
        1280,
        720,
        face_scale=0.10,
        face_nose_y=0.58,
    )
    assert bottom_edge["hands_visible"] is False
    assert bottom_edge["hands_active"] is False
    assert bottom_edge["right_wrist_xy"] is None

    # Muñeca con visibility alta pero SIN puntos de dedos visibles (falso positivo de brazo)
    no_fingers = extract_pose_metrics(
        _make_pose_landmarks(
            l_wr=(0.64, 0.84, 0.0, 0.85),
            r_wr=(0.36, 0.84, 0.0, 0.85),
            fingers_visible=False,
        ),
        1280,
        720,
    )
    assert no_fingers["hands_visible"] is False

    # Muñeca con baja presencia en MediaPipe Tasks
    low_pres_lms = _make_pose_landmarks(l_wr=(0.64, 0.80, 0.0, 0.90), r_wr=(0.36, 0.80, 0.0, 0.90))
    low_pres_lms[15].presence = 0.25
    low_pres_lms[16].presence = 0.20
    low_pres = extract_pose_metrics(low_pres_lms, 1280, 720)
    assert low_pres["hands_visible"] is False

    # Manos reales apoyadas en escritorio (y=0.90, plano medio sin caderas): visibles pero NO gesticulando activamente
    desk_hands = extract_pose_metrics(
        _make_pose_landmarks(
            l_wr=(0.66, 0.90, 0.0, 0.96),
            r_wr=(0.38, 0.91, 0.0, 0.95),
            l_hip=(0.68, 1.08, 0.0, 0.70),
            r_hip=(0.36, 1.07, 0.0, 0.70),
        ),
        819,
        1024,
    )
    assert desk_hands["hips_visible"] is False
    assert desk_hands["hands_visible"] is True
    assert desk_hands["hands_active"] is False


def test_extract_pose_metrics_asymmetry_lean_and_mirror():
    leaning = extract_pose_metrics(
        _make_pose_landmarks(
            l_sh=(0.74, 0.52, 0.0, 1.0),
            r_sh=(0.38, 0.46, 0.0, 1.0),
            l_hip=(0.60, 0.88, 0.0, 1.0),
            r_hip=(0.40, 0.88, 0.0, 1.0),
        ),
        1000,
        1000,
        face_scale=0.12,
        face_nose_y=0.28,
    )
    assert leaning["shoulder_slope_signed"] > 0.05
    assert leaning["shoulder_tilt_deg"] > 5.0
    assert leaning["torso_tilt_deg"] > 5.0

    # Hombros en espejo siguen dando inclinación ~0°
    mirrored_pose = extract_pose_metrics(
        _make_pose_landmarks(l_sh=(0.32, 0.50, 0.0, 1.0), r_sh=(0.68, 0.50, 0.0, 1.0)),
        1280,
        720,
        face_scale=0.12,
    )
    assert mirrored_pose["shoulder_tilt_deg"] == pytest.approx(0.0, abs=0.1)


def test_aggregate_frame_metrics_preserves_legacy_and_computes_visum_summary():
    frames: List[Dict[str, object]] = [
        {
            "valid": True,
            "eye_contact": True,
            "pose_detected": True,
            "face_detected": True,
            "shoulders_visible": True,
            "torso_visible": True,
            "hips_visible": False,
            "shoulder_slope": 0.01,
            "shoulder_tilt_deg": 1.0,
            "shoulder_width_norm": 0.40,
            "shoulder_to_face_ratio": 3.2,
            "torso_center_x": 0.50,
            "torso_tilt_deg": None,
            "neck_head_drop_ratio": 0.60,
            "head_pitch_deg": 2.0,
            "head_roll_deg": -1.0,
            "head_yaw_deg": 0.5,
            "head_center_x": 0.50,
            "head_center_y": 0.25,
            "hands_visible": True,
            "hands_active": True,
            "left_wrist_xy": [0.60, 0.75],
            "right_wrist_xy": [0.40, 0.75],
        },
        {
            "valid": True,
            "eye_contact": True,
            "pose_detected": True,
            "face_detected": True,
            "shoulders_visible": True,
            "torso_visible": True,
            "hips_visible": False,
            "shoulder_slope": 0.02,
            "shoulder_tilt_deg": 2.0,
            "shoulder_width_norm": 0.42,
            "shoulder_to_face_ratio": 3.4,
            "torso_center_x": 0.52,
            "torso_tilt_deg": None,
            "neck_head_drop_ratio": 0.62,
            "head_pitch_deg": 4.0,
            "head_roll_deg": 1.0,
            "head_yaw_deg": 1.5,
            "head_center_x": 0.52,
            "head_center_y": 0.25,
            "hands_visible": True,
            "hands_active": False,
            "left_wrist_xy": [0.63, 0.71],  # delta = hypot(0.03, -0.04) = 0.05
            "right_wrist_xy": [0.37, 0.71],  # delta = 0.05
        },
        {"valid": False},
    ]

    summary = aggregate_frame_metrics(frames)
    # 6 claves históricas intactas
    assert summary["total_frames_analyzed"] == 2
    assert summary["eye_contact_pct"] == 100.0
    assert summary["hands_visible_pct"] == 100.0
    assert summary["hands_active_pct"] == 50.0
    assert summary["shoulder_stability_score"] == pytest.approx(77.5, abs=0.01)
    assert summary["body_sway_std"] == pytest.approx(0.01, abs=0.0001)

    # Claves VISUM extendidas
    assert summary["face_detected_pct"] == 100.0
    assert summary["shoulders_visible_pct"] == 100.0
    assert summary["hips_visible_pct"] == 0.0
    assert summary["head_pitch_median_deg"] == pytest.approx(3.0, abs=0.01)
    assert summary["head_roll_median_deg"] == pytest.approx(0.0, abs=0.01)
    assert summary["head_yaw_median_deg"] == pytest.approx(1.0, abs=0.01)
    assert summary["head_sway_std"] == pytest.approx(0.01, abs=0.0001)
    assert summary["shoulder_to_face_ratio_median"] == pytest.approx(3.3, abs=0.01)
    assert summary["torso_tilt_median_deg"] is None
    assert summary["neck_head_drop_median"] == pytest.approx(0.61, abs=0.001)
    assert summary["hand_motion_mean"] == pytest.approx(0.05, abs=0.0001)
    assert summary["frame_quality"] == {
        "face_pct": 100.0,
        "shoulders_pct": 100.0,
        "torso_pct": 100.0,
        "hips_pct": 0.0,
        "hands_pct": 100.0,
    }


def test_aggregate_frame_metrics_empty():
    empty = aggregate_frame_metrics([{"valid": False}])
    assert empty["total_frames_analyzed"] == 0
    assert empty["head_pitch_median_deg"] is None
    assert empty["hand_motion_mean"] is None
    assert empty["frame_quality"]["shoulders_pct"] == 0.0


def test_analyzer_process_frame_invalid_and_blank_image_and_batch_endpoint():
    import main as vision_main

    analyzer = vision_main.analyzer
    assert analyzer.process_frame(b"not-an-image") == {"valid": False}

    # Imagen JPEG válida en negro: decodifica pero no detecta rostro ni pose
    blank = np.zeros((240, 320, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", blank)
    assert ok
    res = analyzer.process_frame(encoded.tobytes())
    assert res["valid"] is True
    assert res["face_detected"] is False
    assert res["pose_detected"] is False
    assert res["shoulders_visible"] is False
    assert res["head_pitch_deg"] is None
    assert res["shoulder_to_face_ratio"] is None

    # Probar directamente el handler /analyze/batch sin depender de httpx
    upload = UploadFile(filename="frame_00001.jpg", file=io.BytesIO(encoded.tobytes()))
    batch_resp = asyncio.run(vision_main.analyze_batch(frames=[upload]))
    assert batch_resp["status"] == "success"
    assert batch_resp["summary"]["total_frames_analyzed"] == 1
    assert "frame_quality" in batch_resp["summary"]
    assert len(batch_resp["frame_details"]) == 1
