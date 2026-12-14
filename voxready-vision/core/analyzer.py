import math
import os
import cv2
import numpy as np
import mediapipe as mp
from pathlib import Path
from typing import List, Dict, Any, Union, Optional, Sequence

FACE_LANDMARKER_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
POSE_LANDMARKER_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"

MIN_LANDMARK_VISIBILITY = 0.5
MIN_LANDMARK_PRESENCE = 0.5
FRAME_BOUND_MARGIN = 0.02
MIN_FACE_SCALE = 0.01

# Umbrales estrictos para evitar falsos positivos de muñecas extrapoladas en el borde inferior
MIN_HAND_VISIBILITY = 0.70
MIN_HAND_PRESENCE = 0.70
HAND_MIN_COORD = 0.02
HAND_MAX_X = 0.98
HAND_MAX_WRIST_Y = 0.92
MIN_FINGER_VISIBILITY = 0.65
MIN_FINGER_PRESENCE = 0.65
FINGER_MAX_Y = 0.95
HAND_ACTIVE_MAX_Y_NO_HIPS = 0.86


def _garantizar_modelo(ruta_modelo: Path, url: str) -> str:
    """Descarga el modelo si no existe localmente."""
    ruta_modelo = Path(ruta_modelo).resolve()
    if not ruta_modelo.exists():
        ruta_modelo.parent.mkdir(parents=True, exist_ok=True)
        import urllib.request
        print(f"--> Descargando modelo MediaPipe desde: {url}...")
        urllib.request.urlretrieve(url, str(ruta_modelo))
        print(f"[OK] Modelo guardado en: {ruta_modelo}")
    return str(ruta_modelo)


def _lm_coord(lm: Any, axis: str, default: float = 0.0) -> float:
    val = getattr(lm, axis, default)
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _is_landmark_in_frame(lm: Any, margin: float = FRAME_BOUND_MARGIN) -> bool:
    x = _lm_coord(lm, "x", -1.0)
    y = _lm_coord(lm, "y", -1.0)
    return (-margin <= x <= 1.0 + margin) and (-margin <= y <= 1.0 + margin)


def _is_landmark_visible(
    lm: Any,
    *,
    min_visibility: float = MIN_LANDMARK_VISIBILITY,
    min_presence: float = MIN_LANDMARK_PRESENCE,
    check_bounds: bool = True,
    margin: float = FRAME_BOUND_MARGIN,
) -> bool:
    vis = getattr(lm, "visibility", None)
    vis_val = float(vis) if vis is not None else 1.0
    if not math.isfinite(vis_val) or vis_val <= min_visibility:
        return False
    pres = getattr(lm, "presence", None)
    if pres is not None:
        pres_val = float(pres)
        if not math.isfinite(pres_val) or pres_val < min_presence:
            return False
    if check_bounds and not _is_landmark_in_frame(lm, margin=margin):
        return False
    return True


def _is_hand_visible(
    pose_landmarks: Sequence[Any],
    wrist_idx: int,
    finger_indices: Sequence[int],
) -> bool:
    """
    Confirma visibilidad real de una mano exigiendo:
    1. Muñeca con alta visibilidad y presencia (si MediaPipe Tasks la entrega).
    2. Coordenadas estrictamente dentro del margen interior (evita muñecas extrapoladas
       en el borde inferior y > 0.92 cuando solo se ven cabeza y hombros).
    3. Confirmación anatómica de al menos un punto de la mano (meñique, índice o pulgar).
    """
    if len(pose_landmarks) <= max([wrist_idx, *finger_indices]):
        return False

    wrist = pose_landmarks[wrist_idx]
    if not _is_landmark_visible(
        wrist,
        min_visibility=MIN_HAND_VISIBILITY,
        min_presence=MIN_HAND_PRESENCE,
        check_bounds=False,
    ):
        return False

    wx = _lm_coord(wrist, "x", -1.0)
    wy = _lm_coord(wrist, "y", -1.0)
    if not (HAND_MIN_COORD <= wx <= HAND_MAX_X and HAND_MIN_COORD <= wy <= HAND_MAX_WRIST_Y):
        return False

    for f_idx in finger_indices:
        finger = pose_landmarks[f_idx]
        if not _is_landmark_visible(
            finger,
            min_visibility=MIN_FINGER_VISIBILITY,
            min_presence=MIN_FINGER_PRESENCE,
            check_bounds=False,
        ):
            continue
        fx = _lm_coord(finger, "x", -1.0)
        fy = _lm_coord(finger, "y", -1.0)
        if 0.01 <= fx <= 0.99 and 0.01 <= fy <= FINGER_MAX_Y:
            return True

    return False


def extract_face_metrics(
    landmarks: Sequence[Any],
    width: int,
    height: int,
) -> Dict[str, Any]:
    """
    Extrae métricas faciales y de orientación de cabeza/mentón (Variable VISUM 1)
    de forma idéntica para MediaPipe Solutions y MediaPipe Tasks.
    """
    if not landmarks or len(landmarks) < 264 or width <= 0 or height <= 0:
        return {
            "face_detected": False,
            "eye_contact": False,
            "head_pitch_deg": None,
            "head_roll_deg": None,
            "head_yaw_deg": None,
            "head_center_x": None,
            "head_center_y": None,
            "face_scale": None,
            "face_height_norm": None,
            "nose_y": None,
        }

    nose_tip = landmarks[1]
    forehead = landmarks[10]
    chin = landmarks[152]
    eye_outer_a = landmarks[33]
    eye_outer_b = landmarks[263]

    # 1. Contacto visual (preserva la fórmula histórica cuando existen landmarks de iris)
    if len(landmarks) > 473:
        left_iris = landmarks[468]
        right_iris = landmarks[473]
        gaze_offset_x = abs(((_lm_coord(left_iris, "x") + _lm_coord(right_iris, "x")) / 2.0) - _lm_coord(nose_tip, "x"))
        eye_contact = bool(gaze_offset_x < 0.04)
    else:
        eye_mid_x = (_lm_coord(eye_outer_a, "x") + _lm_coord(eye_outer_b, "x")) / 2.0
        eye_contact = bool(abs(eye_mid_x - _lm_coord(nose_tip, "x")) < 0.04)

    # 2. Vectores 3D en coordenadas proporcionales a píxeles (en MediaPipe z comparte escala con x)
    w = float(width)
    h = float(height)

    def _pt3(lm: Any) -> np.ndarray:
        return np.array(
            [_lm_coord(lm, "x") * w, _lm_coord(lm, "y") * h, _lm_coord(lm, "z") * w],
            dtype=float,
        )

    p_eye_a = _pt3(eye_outer_a)
    p_eye_b = _pt3(eye_outer_b)
    p_forehead = _pt3(forehead)
    p_chin = _pt3(chin)

    v_right = p_eye_b - p_eye_a
    # Normalizar orientación para que 0° sea siempre cabeza horizontal (con o sin efecto espejo)
    if v_right[0] < 0.0:
        v_right = -v_right

    v_down = p_chin - p_forehead

    head_roll_deg = math.degrees(math.atan2(v_right[1], max(abs(v_right[0]), 1e-6)))
    head_yaw_deg = math.degrees(math.atan2(v_right[2], max(abs(v_right[0]), 1e-6)))
    head_pitch_deg = math.degrees(math.atan2(v_down[2], max(abs(v_down[1]), 1e-6)))

    face_scale = math.hypot(v_right[0], v_right[1]) / w
    face_height_norm = math.hypot(v_down[0], v_down[1]) / h

    nose_x = _lm_coord(nose_tip, "x")
    nose_y = _lm_coord(nose_tip, "y")

    return {
        "face_detected": True,
        "eye_contact": eye_contact,
        "head_pitch_deg": round(float(head_pitch_deg), 2),
        "head_roll_deg": round(float(head_roll_deg), 2),
        "head_yaw_deg": round(float(head_yaw_deg), 2),
        "head_center_x": round(float(nose_x), 4),
        "head_center_y": round(float(nose_y), 4),
        "face_scale": round(float(face_scale), 4) if face_scale > 0.0 else None,
        "face_height_norm": round(float(face_height_norm), 4) if face_height_norm > 0.0 else None,
        "nose_y": float(nose_y),
    }


def extract_pose_metrics(
    pose_landmarks: Sequence[Any],
    width: int,
    height: int,
    *,
    face_scale: Optional[float] = None,
    face_nose_y: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Extrae métricas de hombros/apertura, tronco/postura y manos (Variables VISUM 2, 3 y 4)
    junto con banderas de visibilidad por zona corporal (Regla de experiencia VISUM).
    """
    if not pose_landmarks or len(pose_landmarks) < 25 or width <= 0 or height <= 0:
        return {
            "pose_detected": False,
            "shoulders_visible": False,
            "hips_visible": False,
            "torso_visible": False,
            "shoulder_slope": 0.0,
            "shoulder_slope_signed": None,
            "shoulder_tilt_deg": None,
            "shoulder_width_norm": None,
            "shoulder_to_face_ratio": None,
            "shoulder_yaw_deg": None,
            "torso_center_x": 0.5,
            "torso_center_y": None,
            "torso_tilt_deg": None,
            "neck_head_drop_ratio": None,
            "hands_visible": False,
            "hands_active": False,
            "left_wrist_xy": None,
            "right_wrist_xy": None,
        }

    w = float(width)
    h = float(height)

    pose_nose = pose_landmarks[0]
    l_shoulder = pose_landmarks[11]
    r_shoulder = pose_landmarks[12]
    l_wrist = pose_landmarks[15]
    r_wrist = pose_landmarks[16]
    l_hip = pose_landmarks[23]
    r_hip = pose_landmarks[24]

    shoulders_visible = _is_landmark_visible(l_shoulder) and _is_landmark_visible(r_shoulder)
    hips_visible = _is_landmark_visible(l_hip) and _is_landmark_visible(r_hip)
    torso_visible = bool(shoulders_visible)

    l_sh_x, l_sh_y, l_sh_z = _lm_coord(l_shoulder, "x"), _lm_coord(l_shoulder, "y"), _lm_coord(l_shoulder, "z")
    r_sh_x, r_sh_y, r_sh_z = _lm_coord(r_shoulder, "x"), _lm_coord(r_shoulder, "y"), _lm_coord(r_shoulder, "z")

    # Compatibilidad exacta con métricas históricas de hombros y centro del torso
    shoulder_slope = abs(l_sh_y - r_sh_y)
    shoulder_slope_signed = round(float(l_sh_y - r_sh_y), 4) if shoulders_visible else None
    torso_center_x = (l_sh_x + r_sh_x) / 2.0
    torso_center_y = (l_sh_y + r_sh_y) / 2.0

    shoulder_tilt_deg: Optional[float] = None
    shoulder_width_norm: Optional[float] = None
    shoulder_to_face_ratio: Optional[float] = None
    shoulder_yaw_deg: Optional[float] = None
    neck_head_drop_ratio: Optional[float] = None
    torso_tilt_deg: Optional[float] = None

    if shoulders_visible:
        dx_px = (l_sh_x - r_sh_x) * w
        dy_px = (l_sh_y - r_sh_y) * h
        sh_width_px = math.hypot(dx_px, dy_px)
        shoulder_width_norm = round(float(sh_width_px / w), 4)

        # Normalizar dirección horizontal para evitar saltos de ±180° en cámara espejo
        tilt_dx, tilt_dy = (-dx_px, -dy_px) if dx_px < 0.0 else (dx_px, dy_px)
        shoulder_tilt_deg = round(float(math.degrees(math.atan2(tilt_dy, max(abs(tilt_dx), 1e-6)))), 2)

        dz_px = (l_sh_z - r_sh_z) * w
        shoulder_yaw_deg = round(float(math.degrees(math.atan2(dz_px, max(abs(dx_px), 1e-6)))), 2)

        if face_scale is not None and face_scale >= MIN_FACE_SCALE:
            shoulder_to_face_ratio = round(float((sh_width_px / w) / face_scale), 3)

        # Caída relativa cabeza-hombros (señal de encorvamiento en planos medios sin caderas)
        ref_nose_y = face_nose_y
        if ref_nose_y is None and _is_landmark_visible(pose_nose):
            ref_nose_y = _lm_coord(pose_nose, "y")
        if ref_nose_y is not None and sh_width_px > 1.0:
            neck_height_px = (torso_center_y - ref_nose_y) * h
            neck_head_drop_ratio = round(float(neck_height_px / sh_width_px), 4)

        if hips_visible:
            hip_cx = (_lm_coord(l_hip, "x") + _lm_coord(r_hip, "x")) / 2.0
            hip_cy = (_lm_coord(l_hip, "y") + _lm_coord(r_hip, "y")) / 2.0
            trunk_vx = (torso_center_x - hip_cx) * w
            trunk_vy = (hip_cy - torso_center_y) * h
            if trunk_vy > 1.0:
                torso_tilt_deg = round(float(math.degrees(math.atan2(trunk_vx, trunk_vy))), 2)

    # Manos: exigir visibilidad real con confirmación anatómica de dedos y margen interior
    # (evita falsos positivos de muñecas extrapoladas cerca del borde inferior y > 0.92)
    l_visible = _is_hand_visible(pose_landmarks, 15, (17, 19, 21))
    r_visible = _is_hand_visible(pose_landmarks, 16, (18, 20, 22))
    hands_visible = bool(l_visible or r_visible)

    hip_avg_y = (_lm_coord(l_hip, "y") + _lm_coord(r_hip, "y")) / 2.0
    l_wy = _lm_coord(l_wrist, "y", 2.0)
    r_wy = _lm_coord(r_wrist, "y", 2.0)
    if hips_visible:
        l_active = l_visible and (l_wy < hip_avg_y) and (l_wy <= 0.90)
        r_active = r_visible and (r_wy < hip_avg_y) and (r_wy <= 0.90)
    else:
        # En plano medio sin caderas, solo cuenta como gesticulación activa si la mano sube
        # hacia la zona comunicacional del torso (no apoyada pasivamente en el borde inferior)
        l_active = l_visible and (l_wy <= HAND_ACTIVE_MAX_Y_NO_HIPS)
        r_active = r_visible and (r_wy <= HAND_ACTIVE_MAX_Y_NO_HIPS)
    hands_active = bool(l_active or r_active)

    left_wrist_xy = (
        [round(_lm_coord(l_wrist, "x"), 4), round(_lm_coord(l_wrist, "y"), 4)]
        if l_visible
        else None
    )
    right_wrist_xy = (
        [round(_lm_coord(r_wrist, "x"), 4), round(_lm_coord(r_wrist, "y"), 4)]
        if r_visible
        else None
    )

    return {
        "pose_detected": True,
        "shoulders_visible": bool(shoulders_visible),
        "hips_visible": bool(hips_visible),
        "torso_visible": bool(torso_visible),
        "shoulder_slope": float(shoulder_slope),
        "shoulder_slope_signed": shoulder_slope_signed,
        "shoulder_tilt_deg": shoulder_tilt_deg,
        "shoulder_width_norm": shoulder_width_norm,
        "shoulder_to_face_ratio": shoulder_to_face_ratio,
        "shoulder_yaw_deg": shoulder_yaw_deg,
        "torso_center_x": float(torso_center_x),
        "torso_center_y": round(float(torso_center_y), 4) if shoulders_visible else None,
        "torso_tilt_deg": torso_tilt_deg,
        "neck_head_drop_ratio": neck_head_drop_ratio,
        "hands_visible": bool(hands_visible),
        "hands_active": bool(hands_active),
        "left_wrist_xy": left_wrist_xy,
        "right_wrist_xy": right_wrist_xy,
    }


def _safe_median(values: List[float], digits: int = 2) -> Optional[float]:
    if not values:
        return None
    return round(float(np.median(values)), digits)


def _compute_hand_motion_mean(valid_frames: List[Dict[str, Any]]) -> Optional[float]:
    """Desplazamiento normalizado promedio entre frames consecutivos con manos visibles."""
    displacements: List[float] = []
    prev_left: Optional[Sequence[float]] = None
    prev_right: Optional[Sequence[float]] = None

    for frame in valid_frames:
        cur_left = frame.get("left_wrist_xy")
        cur_right = frame.get("right_wrist_xy")

        frame_deltas: List[float] = []
        if isinstance(cur_left, (list, tuple)) and len(cur_left) == 2:
            if prev_left is not None:
                frame_deltas.append(
                    math.hypot(float(cur_left[0]) - float(prev_left[0]), float(cur_left[1]) - float(prev_left[1]))
                )
            prev_left = cur_left
        else:
            prev_left = None

        if isinstance(cur_right, (list, tuple)) and len(cur_right) == 2:
            if prev_right is not None:
                frame_deltas.append(
                    math.hypot(float(cur_right[0]) - float(prev_right[0]), float(cur_right[1]) - float(prev_right[1]))
                )
            prev_right = cur_right
        else:
            prev_right = None

        if frame_deltas:
            displacements.append(float(np.mean(frame_deltas)))

    if not displacements:
        return None
    return round(float(np.mean(displacements)), 4)


def aggregate_frame_metrics(frame_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Agrega la serie temporal de fotogramas en las variables operacionales de VISUM,
    conservando las 6 claves históricas y añadiendo cobertura por zona y señales basales.
    """
    valid_frames = [f for f in frame_results if isinstance(f, dict) and f.get("valid")]
    total_frames = len(valid_frames)
    if total_frames == 0:
        return {
            "eye_contact_pct": 0.0,
            "hands_visible_pct": 0.0,
            "hands_active_pct": 0.0,
            "shoulder_stability_score": 0.0,
            "body_sway_std": 0.0,
            "total_frames_analyzed": 0,
            "face_detected_pct": 0.0,
            "shoulders_visible_pct": 0.0,
            "torso_visible_pct": 0.0,
            "hips_visible_pct": 0.0,
            "head_pitch_median_deg": None,
            "head_roll_median_deg": None,
            "head_yaw_median_deg": None,
            "head_sway_std": 0.0,
            "shoulder_tilt_median_deg": None,
            "shoulder_width_median": None,
            "shoulder_to_face_ratio_median": None,
            "torso_tilt_median_deg": None,
            "neck_head_drop_median": None,
            "hand_motion_mean": None,
            "frame_quality": {
                "face_pct": 0.0,
                "shoulders_pct": 0.0,
                "torso_pct": 0.0,
                "hips_pct": 0.0,
                "hands_pct": 0.0,
            },
        }

    eye_contact_count = sum(1 for f in valid_frames if f.get("eye_contact"))
    hands_visible_count = sum(1 for f in valid_frames if f.get("hands_visible"))
    hands_active_count = sum(1 for f in valid_frames if f.get("hands_active"))
    face_detected_count = sum(
        1 for f in valid_frames if f.get("face_detected", bool(f.get("eye_contact") or f.get("head_pitch_deg") is not None))
    )
    shoulders_visible_count = sum(
        1 for f in valid_frames if f.get("shoulders_visible", bool(f.get("pose_detected")))
    )
    torso_visible_count = sum(
        1 for f in valid_frames if f.get("torso_visible", f.get("shoulders_visible", bool(f.get("pose_detected"))))
    )
    hips_visible_count = sum(1 for f in valid_frames if f.get("hips_visible"))

    # Cálculo histórico de estabilidad postural (inclinación media de hombros)
    slopes = [float(f["shoulder_slope"]) for f in valid_frames if f.get("pose_detected") and f.get("shoulder_slope") is not None]
    avg_shoulder_slope = float(np.mean(slopes)) if slopes else 0.0
    shoulder_stability = max(0.0, 100.0 - (avg_shoulder_slope * 1500.0))

    # Balanceo lateral del torso (desviación estándar del centro X)
    torso_x_series = [float(f["torso_center_x"]) for f in valid_frames if f.get("pose_detected") and f.get("torso_center_x") is not None]
    body_sway_std = float(np.std(torso_x_series)) if len(torso_x_series) > 1 else 0.0

    # Balanceo de cabeza (desviación estándar combinada del centro nasal)
    head_x_series = [float(f["head_center_x"]) for f in valid_frames if f.get("head_center_x") is not None]
    head_y_series = [float(f["head_center_y"]) for f in valid_frames if f.get("head_center_y") is not None]
    if len(head_x_series) > 1 and len(head_y_series) == len(head_x_series):
        head_sway_std = math.hypot(float(np.std(head_x_series)), float(np.std(head_y_series)))
    else:
        head_sway_std = 0.0

    # Series numéricas VISUM para medianas robustas
    head_pitches = [float(f["head_pitch_deg"]) for f in valid_frames if f.get("head_pitch_deg") is not None]
    head_rolls = [float(f["head_roll_deg"]) for f in valid_frames if f.get("head_roll_deg") is not None]
    head_yaws = [float(f["head_yaw_deg"]) for f in valid_frames if f.get("head_yaw_deg") is not None]
    shoulder_tilts = [float(f["shoulder_tilt_deg"]) for f in valid_frames if f.get("shoulder_tilt_deg") is not None]
    shoulder_widths = [float(f["shoulder_width_norm"]) for f in valid_frames if f.get("shoulder_width_norm") is not None]
    sh_to_face = [float(f["shoulder_to_face_ratio"]) for f in valid_frames if f.get("shoulder_to_face_ratio") is not None]
    torso_tilts = [float(f["torso_tilt_deg"]) for f in valid_frames if f.get("torso_tilt_deg") is not None]
    neck_drops = [float(f["neck_head_drop_ratio"]) for f in valid_frames if f.get("neck_head_drop_ratio") is not None]

    face_pct = round((face_detected_count / total_frames) * 100.0, 2)
    shoulders_pct = round((shoulders_visible_count / total_frames) * 100.0, 2)
    torso_pct = round((torso_visible_count / total_frames) * 100.0, 2)
    hips_pct = round((hips_visible_count / total_frames) * 100.0, 2)
    hands_vis_pct = round((hands_visible_count / total_frames) * 100.0, 2)

    return {
        "eye_contact_pct": round((eye_contact_count / total_frames) * 100.0, 2),
        "hands_visible_pct": hands_vis_pct,
        "hands_active_pct": round((hands_active_count / total_frames) * 100.0, 2),
        "shoulder_stability_score": round(shoulder_stability, 2),
        "body_sway_std": round(body_sway_std, 4),
        "total_frames_analyzed": total_frames,
        "face_detected_pct": face_pct,
        "shoulders_visible_pct": shoulders_pct,
        "torso_visible_pct": torso_pct,
        "hips_visible_pct": hips_pct,
        "head_pitch_median_deg": _safe_median(head_pitches, 2),
        "head_roll_median_deg": _safe_median(head_rolls, 2),
        "head_yaw_median_deg": _safe_median(head_yaws, 2),
        "head_sway_std": round(head_sway_std, 4),
        "shoulder_tilt_median_deg": _safe_median(shoulder_tilts, 2),
        "shoulder_width_median": _safe_median(shoulder_widths, 4),
        "shoulder_to_face_ratio_median": _safe_median(sh_to_face, 3),
        "torso_tilt_median_deg": _safe_median(torso_tilts, 2),
        "neck_head_drop_median": _safe_median(neck_drops, 4),
        "hand_motion_mean": _compute_hand_motion_mean(valid_frames),
        "frame_quality": {
            "face_pct": face_pct,
            "shoulders_pct": shoulders_pct,
            "torso_pct": torso_pct,
            "hips_pct": hips_pct,
            "hands_pct": hands_vis_pct,
        },
    }


class MultimodalVisionAnalyzer:
    """
    Motor de análisis multimodal de visión computacional para lenguaje corporal y presencia (VISUM).
    Audita las 4 variables operacionales para línea base y evaluación de entrevista:
      1. Cabeza y mentón (pitch, roll, yaw, contacto visual y escala facial).
      2. Hombros y apertura (simetría/inclinación y ancho aparente normalizado por escala facial).
      3. Tronco y postura (eje postural, caída cabeza-hombros e inclinación de tronco si caderas visibles).
      4. Estabilidad y gestos (balanceo de cabeza/torso y visibilidad/movilidad de manos).
    """

    def __init__(self, models_dir: Optional[Union[str, Path]] = None):
        self.use_solutions = hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh")

        if self.use_solutions:
            # Runtime clásico (MediaPipe 0.10.x / Linux standard)
            self.mp_face_mesh = mp.solutions.face_mesh
            self.mp_pose = mp.solutions.pose

            self.face_mesh = self.mp_face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5
            )
            self.pose = self.mp_pose.Pose(
                static_image_mode=True,
                model_complexity=1,
                enable_segmentation=False,
                min_detection_confidence=0.5
            )
        else:
            # Runtime alternativo moderno (MediaPipe Tasks)
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision

            if models_dir is None:
                models_dir = Path(__file__).resolve().parent.parent / "models"
            self.models_dir = Path(models_dir)

            face_model_path = _garantizar_modelo(
                self.models_dir / "face_landmarker.task",
                FACE_LANDMARKER_URL
            )
            pose_model_path = _garantizar_modelo(
                self.models_dir / "pose_landmarker.task",
                POSE_LANDMARKER_URL
            )

            face_opts = vision.FaceLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_path=face_model_path),
                num_faces=1
            )
            pose_opts = vision.PoseLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_path=pose_model_path),
                num_poses=1
            )
            self.face_landmarker = vision.FaceLandmarker.create_from_options(face_opts)
            self.pose_landmarker = vision.PoseLandmarker.create_from_options(pose_opts)

    def process_frame(self, image_input: Union[bytes, np.ndarray]) -> Dict[str, Any]:
        """
        Procesa un único fotograma en memoria y extrae métricas de rostro, postura y manos.
        Acepta bytes (JPEG/PNG/WebP) o ndarray.
        """
        if isinstance(image_input, bytes):
            nparr = np.frombuffer(image_input, np.uint8)
            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        elif isinstance(image_input, np.ndarray):
            frame = image_input
        else:
            return {"valid": False}

        if frame is None or frame.size == 0:
            return {"valid": False}

        h, w, _ = frame.shape
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        face_landmarks: Sequence[Any] = ()
        pose_landmarks: Sequence[Any] = ()

        if self.use_solutions:
            face_results = self.face_mesh.process(rgb_frame)
            if face_results.multi_face_landmarks:
                face_landmarks = face_results.multi_face_landmarks[0].landmark

            pose_results = self.pose.process(rgb_frame)
            if pose_results.pose_landmarks:
                pose_landmarks = pose_results.pose_landmarks.landmark
        else:
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)

            face_results = self.face_landmarker.detect(mp_image)
            if face_results.face_landmarks:
                face_landmarks = face_results.face_landmarks[0]

            pose_results = self.pose_landmarker.detect(mp_image)
            if pose_results.pose_landmarks:
                pose_landmarks = pose_results.pose_landmarks[0]

        face_metrics = extract_face_metrics(face_landmarks, w, h)
        pose_metrics = extract_pose_metrics(
            pose_landmarks,
            w,
            h,
            face_scale=face_metrics.get("face_scale"),
            face_nose_y=face_metrics.get("nose_y"),
        )

        return {
            "valid": True,
            # Claves históricas (100% retrocompatibles)
            "eye_contact": bool(face_metrics["eye_contact"]),
            "pose_detected": bool(pose_metrics["pose_detected"]),
            "shoulder_slope": float(pose_metrics["shoulder_slope"]),
            "torso_center_x": float(pose_metrics["torso_center_x"]),
            "hands_visible": bool(pose_metrics["hands_visible"]),
            "hands_active": bool(pose_metrics["hands_active"]),
            # Visibilidad por zona (Regla de experiencia VISUM)
            "face_detected": bool(face_metrics["face_detected"]),
            "shoulders_visible": bool(pose_metrics["shoulders_visible"]),
            "torso_visible": bool(pose_metrics["torso_visible"]),
            "hips_visible": bool(pose_metrics["hips_visible"]),
            # Variable 1: Cabeza y mentón
            "head_pitch_deg": face_metrics["head_pitch_deg"],
            "head_roll_deg": face_metrics["head_roll_deg"],
            "head_yaw_deg": face_metrics["head_yaw_deg"],
            "head_center_x": face_metrics["head_center_x"],
            "head_center_y": face_metrics["head_center_y"],
            "face_scale": face_metrics["face_scale"],
            "face_height_norm": face_metrics["face_height_norm"],
            # Variable 2: Hombros y apertura
            "shoulder_slope_signed": pose_metrics["shoulder_slope_signed"],
            "shoulder_tilt_deg": pose_metrics["shoulder_tilt_deg"],
            "shoulder_width_norm": pose_metrics["shoulder_width_norm"],
            "shoulder_to_face_ratio": pose_metrics["shoulder_to_face_ratio"],
            "shoulder_yaw_deg": pose_metrics["shoulder_yaw_deg"],
            # Variable 3: Tronco y postura
            "torso_center_y": pose_metrics["torso_center_y"],
            "torso_tilt_deg": pose_metrics["torso_tilt_deg"],
            "neck_head_drop_ratio": pose_metrics["neck_head_drop_ratio"],
            # Variable 4: Estabilidad y gestos
            "left_wrist_xy": pose_metrics["left_wrist_xy"],
            "right_wrist_xy": pose_metrics["right_wrist_xy"],
        }

    def aggregate_metrics(self, frame_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Agrega la serie temporal de fotogramas en las variables operacionales de VISUM.
        """
        return aggregate_frame_metrics(frame_results)

    @staticmethod
    def calculate_expression_area_score(vision_summary: Dict[str, Any]) -> Dict[str, Any]:
        """
        Calcula el puntaje de 0 a 100 para el área 'expression' según los criterios de VISUM:
        - Contacto visual: 40%
        - Estabilidad corporal y postura: 30%
        - Gesticulación (visibilidad y actividad de manos): 30%
        """
        eye_pct = float(vision_summary.get("eye_contact_pct", vision_summary.get("contacto_visual_porcentaje", 0.0)))
        shoulder_score = float(vision_summary.get("shoulder_stability_score", vision_summary.get("posture_stability_score", 100.0)))
        sway_std = float(vision_summary.get("body_sway_std", 0.0))
        hands_vis_pct = float(vision_summary.get("hands_visible_pct", 0.0))
        hands_act_pct = float(vision_summary.get("hands_active_pct", 0.0))

        # 1. Puntuación de postura y estabilidad (penaliza balanceo lateral > 0.04)
        sway_penalty = min(40.0, sway_std * 800.0)
        body_stability_final = max(0.0, shoulder_score - sway_penalty)

        # 2. Puntuación de gesticulación
        # Premia que las manos sean visibles y se usen activamente sin exceso estático
        gesticulation_score = (hands_vis_pct * 0.5) + (hands_act_pct * 0.5)

        # 3. Ponderación interna del área
        final_expression_score = (
            (eye_pct * 0.40) +
            (body_stability_final * 0.30) +
            (gesticulation_score * 0.30)
        )

        return {
            "score": round(max(0.0, min(100.0, final_expression_score)), 2),
            "metrics": {
                "contacto_visual_pct": eye_pct,
                "estabilidad_postural": round(body_stability_final, 2),
                "manos_visibles_pct": hands_vis_pct,
                "gesticulacion_activa_pct": hands_act_pct,
                "balanceo_torso_std": sway_std
            }
        }
