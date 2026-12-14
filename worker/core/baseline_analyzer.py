"""Cálculo robusto y comparación de Línea Base Corporal por sesión (Metodología VISUM).

Principios operativos VISUM implementados:
- La línea base es una referencia personal y cómoda para comunicar, no una postura universal
  ni una medición psicológica.
- Evalúa las 4 variables operacionales: cabeza y mentón, hombros y apertura (incluyendo
  encorvamiento normalizado por escala facial), tronco y postura, estabilidad y gestos.
- Distingue desviaciones sostenidas (>= 3s continuos) de gestos o movimientos breves.
- Aplica la Regla de Experiencia: si una zona corporal no es visible con suficiente calidad
  en la calibración, se excluye explícitamente sin penalizar al vocero.
"""

from __future__ import annotations

import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

MIN_BASELINE_VALID_FRAMES = 6
ZONE_VISIBILITY_MIN_PCT = 60.0
GOOD_ZONE_COVERAGE_PCT = 75.0
SUSTAINED_DEVIATION_SECONDS = 3.0

ALL_BODY_ZONES = ("head", "shoulders", "torso", "hands")

ZONE_LABELS_ES = {
    "head": "cabeza y mirada",
    "shoulders": "hombros y apertura",
    "torso": "tronco y postura",
    "hands": "manos y gestos",
}


def _median_and_mad(values: Sequence[float]) -> Tuple[Optional[float], float]:
    """Retorna (mediana, sigma_robusta = 1.4826 * MAD) tolerando outliers breves."""
    if not values:
        return None, 0.0
    arr = np.asarray(values, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    robust_sigma = 1.4826 * mad
    return med, robust_sigma


def _extract_numeric(frames: Sequence[Dict[str, Any]], key: str) -> List[float]:
    out: List[float] = []
    for f in frames:
        val = f.get(key)
        if val is None:
            continue
        try:
            num = float(val)
            if math.isfinite(num):
                out.append(num)
        except (TypeError, ValueError):
            continue
    return out


def _compute_hand_motion_series(frames: Sequence[Dict[str, Any]]) -> List[float]:
    displacements: List[float] = []
    prev_l: Optional[Sequence[float]] = None
    prev_r: Optional[Sequence[float]] = None
    for f in frames:
        cur_l = f.get("left_wrist_xy")
        cur_r = f.get("right_wrist_xy")
        deltas: List[float] = []
        if isinstance(cur_l, (list, tuple)) and len(cur_l) == 2:
            if prev_l is not None:
                deltas.append(math.hypot(float(cur_l[0]) - float(prev_l[0]), float(cur_l[1]) - float(prev_l[1])))
            prev_l = cur_l
        else:
            prev_l = None
        if isinstance(cur_r, (list, tuple)) and len(cur_r) == 2:
            if prev_r is not None:
                deltas.append(math.hypot(float(cur_r[0]) - float(prev_r[0]), float(cur_r[1]) - float(prev_r[1])))
            prev_r = cur_r
        else:
            prev_r = None
        if deltas:
            displacements.append(float(np.mean(deltas)))
    return displacements


def _sustained_deviation_pct(flags: Sequence[bool], min_run_frames: int) -> float:
    """
    Calcula el porcentaje de fotogramas que pertenecen a ventanas sostenidas (~3 s)
    donde al menos el 80% de los frames exceden la tolerancia (filtra gestos breves
    pero evita que 1 frame ruidoso de MediaPipe borre un encorvamiento sostenido).
    """
    n = len(flags)
    if n == 0:
        return 0.0
    window = max(2, min(int(min_run_frames), n))
    required_true = max(2, int(math.ceil(window * 0.80)))
    sustained_mask = [False] * n
    for start in range(0, n - window + 1):
        hits = sum(1 for v in flags[start : start + window] if v)
        if hits >= required_true:
            for idx in range(start, start + window):
                if flags[idx]:
                    sustained_mask[idx] = True
    return round((sum(1 for m in sustained_mask if m) / n) * 100.0, 1)


def _normalize_excluded_zones(zones: Optional[Sequence[str]]) -> List[str]:
    if not zones:
        return []
    seen = set()
    cleaned: List[str] = []
    for raw in zones:
        key = str(raw or "").strip().lower()
        if key in ALL_BODY_ZONES and key not in seen:
            seen.add(key)
            cleaned.append(key)
    return cleaned


def _format_zone_list_es(zones: Sequence[str]) -> str:
    labels = [ZONE_LABELS_ES.get(z, z) for z in zones]
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + f" y {labels[-1]}"


def _build_exclusion_notice(
    excluded_zones: Sequence[str],
    user_excluded_zones: Optional[Sequence[str]] = None,
) -> Optional[str]:
    if not excluded_zones:
        return None
    user_set = set(_normalize_excluded_zones(user_excluded_zones))
    manual = [z for z in excluded_zones if z in user_set]
    framing = [z for z in excluded_zones if z not in user_set]

    parts: List[str] = []
    if manual:
        joined = _format_zone_list_es(manual)
        verb = "fue excluida" if len(manual) == 1 else "fueron excluidas"
        parts.append(
            f"Por tu elección en la calibración inicial, {joined} {verb} de la evaluación sin penalización."
        )
    if framing:
        joined = _format_zone_list_es(framing)
        if len(framing) == 1:
            parts.append(
                f"La zona de {joined} no fue suficientemente visible durante la calibración inicial, "
                "por lo que se excluyó de la evaluación sin penalización."
            )
        else:
            parts.append(
                f"Las zonas de {joined} no fueron suficientemente visibles durante la calibración inicial, "
                "por lo que se excluyeron de la evaluación sin penalización."
            )
    return " ".join(parts) if parts else None


def compute_body_baseline(
    frame_details: Sequence[Dict[str, Any]],
    *,
    fps: float = 1.0,
    static_phase_sec: float = 6.0,
    speaking_phase_sec: float = 20.0,
    duration_seconds: Optional[float] = None,
    user_excluded_zones: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Calcula la referencia corporal personal a partir de los fotogramas del clip basal (~25 s).
    Respeta explícitamente ``user_excluded_zones`` (elección del vocero por tipo de entrevista,
    ángulo de cámara o accesibilidad) y excluye también zonas sin visibilidad suficiente.
    """
    user_excluded = _normalize_excluded_zones(user_excluded_zones)
    user_excluded_set = set(user_excluded)

    valid_frames = [f for f in (frame_details or []) if isinstance(f, dict) and f.get("valid")]
    n_valid = len(valid_frames)
    est_duration = round(float(duration_seconds), 2) if duration_seconds else round(n_valid / max(fps, 0.5), 2)

    if len(user_excluded_set) >= len(ALL_BODY_ZONES):
        return {
            "status": "skipped",
            "qualityStatus": None,
            "durationSeconds": est_duration,
            "framesAnalyzed": n_valid,
            "visibleZones": [],
            "excludedZones": list(ALL_BODY_ZONES),
            "baselineMetrics": None,
            "errorMessage": None,
            "message": "Todas las zonas corporales fueron excluidas; se aplicará la evaluación estándar.",
        }

    if n_valid < MIN_BASELINE_VALID_FRAMES:
        return {
            "status": "failed",
            "qualityStatus": "poor",
            "durationSeconds": est_duration,
            "framesAnalyzed": n_valid,
            "visibleZones": [],
            "excludedZones": list(ALL_BODY_ZONES),
            "baselineMetrics": None,
            "errorMessage": (
                "No se capturaron suficientes fotogramas válidos para calcular tu referencia corporal. "
                "Verifica la cámara e inténtalo nuevamente."
            ),
            "message": (
                "No pudimos capturar suficientes imágenes claras. Verifica tu cámara e iluminación e intenta de nuevo."
            ),
        }

    # Segmentar fase cómoda inicial y fase hablando para dispersión natural
    static_count = int(round(max(0.0, static_phase_sec) * max(fps, 0.5)))
    if 3 <= static_count <= (n_valid - 4):
        static_frames = valid_frames[:static_count]
        speaking_frames = valid_frames[static_count:]
    else:
        static_frames = valid_frames
        speaking_frames = valid_frames

    # Cobertura por zona corporal
    face_pct = round(
        (sum(1 for f in valid_frames if f.get("face_detected") or f.get("head_pitch_deg") is not None) / n_valid)
        * 100.0,
        1,
    )
    shoulders_pct = round(
        (sum(1 for f in valid_frames if f.get("shoulders_visible")) / n_valid) * 100.0,
        1,
    )
    torso_pct = round(
        (sum(1 for f in valid_frames if f.get("torso_visible", f.get("shoulders_visible"))) / n_valid) * 100.0,
        1,
    )
    hips_pct = round(
        (sum(1 for f in valid_frames if f.get("hips_visible")) / n_valid) * 100.0,
        1,
    )
    hands_pct = round(
        (sum(1 for f in valid_frames if f.get("hands_visible")) / n_valid) * 100.0,
        1,
    )

    head_ok = ("head" not in user_excluded_set) and (face_pct >= ZONE_VISIBILITY_MIN_PCT)
    shoulders_ok = ("shoulders" not in user_excluded_set) and (shoulders_pct >= ZONE_VISIBILITY_MIN_PCT)
    torso_ok = ("torso" not in user_excluded_set) and (torso_pct >= ZONE_VISIBILITY_MIN_PCT)
    hips_ok = ("torso" not in user_excluded_set) and (hips_pct >= ZONE_VISIBILITY_MIN_PCT)
    hands_ok = ("hands" not in user_excluded_set) and (hands_pct >= ZONE_VISIBILITY_MIN_PCT)

    zone_flags = (
        ("head", head_ok),
        ("shoulders", shoulders_ok),
        ("torso", torso_ok),
        ("hands", hands_ok),
    )
    visible_zones: List[str] = [z for z, ok in zone_flags if ok]
    excluded_zones: List[str] = [z for z, ok in zone_flags if not ok]

    # Si no se detectó ninguna zona activa, o faltó el rostro cuando el vocero no excluyó cabeza
    if not visible_zones or (("head" not in user_excluded_set) and not head_ok):
        return {
            "status": "failed",
            "qualityStatus": "poor",
            "durationSeconds": est_duration,
            "framesAnalyzed": n_valid,
            "visibleZones": [],
            "excludedZones": list(ALL_BODY_ZONES),
            "baselineMetrics": None,
            "errorMessage": (
                "No se detectaron con suficiente claridad las zonas corporales seleccionadas. "
                "Ubica la cámara a la altura de los ojos con buena luz frontal y repite."
            ),
            "message": (
                "No pudimos observar con claridad las zonas seleccionadas. Ajusta el encuadre o la iluminación y vuelve a intentarlo."
            ),
        }

    metrics: Dict[str, Any] = {
        "version": "v2.0-session",
        "fps": round(float(fps), 2),
        "framesAnalyzed": n_valid,
        "staticPhaseFrames": len(static_frames),
        "speakingPhaseFrames": len(speaking_frames),
        "userExcludedZones": user_excluded,
        "coverage": {
            "facePct": face_pct,
            "shouldersPct": shoulders_pct,
            "torsoPct": torso_pct,
            "hipsPct": hips_pct,
            "handsPct": hands_pct,
        },
    }

    # 1. Cabeza y mentón
    if head_ok:
        pitch_all = _extract_numeric(valid_frames, "head_pitch_deg")
        pitch_speak = _extract_numeric(speaking_frames, "head_pitch_deg") or pitch_all
        roll_all = _extract_numeric(valid_frames, "head_roll_deg")
        roll_speak = _extract_numeric(speaking_frames, "head_roll_deg") or roll_all
        yaw_all = _extract_numeric(valid_frames, "head_yaw_deg")
        yaw_speak = _extract_numeric(speaking_frames, "head_yaw_deg") or yaw_all
        face_scales = _extract_numeric(valid_frames, "face_scale")
        head_x = _extract_numeric(speaking_frames, "head_center_x") or _extract_numeric(valid_frames, "head_center_x")
        head_y = _extract_numeric(speaking_frames, "head_center_y") or _extract_numeric(valid_frames, "head_center_y")

        pitch_med, _ = _median_and_mad(pitch_all)
        _, pitch_mad = _median_and_mad(pitch_speak)
        roll_med, _ = _median_and_mad(roll_all)
        _, roll_mad = _median_and_mad(roll_speak)
        yaw_med, _ = _median_and_mad(yaw_all)
        _, yaw_mad = _median_and_mad(yaw_speak)
        scale_med, _ = _median_and_mad(face_scales)

        head_sway_std = (
            math.hypot(float(np.std(head_x)), float(np.std(head_y)))
            if len(head_x) > 1 and len(head_y) == len(head_x)
            else 0.0
        )
        eye_contact_pct = round(
            (sum(1 for f in valid_frames if f.get("eye_contact")) / n_valid) * 100.0,
            1,
        )

        metrics["head"] = {
            "pitchMedianDeg": round(pitch_med, 2) if pitch_med is not None else 0.0,
            "pitchMadDeg": round(pitch_mad, 2),
            "pitchToleranceDeg": round(max(6.5, min(18.0, 2.5 * pitch_mad)), 2),
            "rollMedianDeg": round(roll_med, 2) if roll_med is not None else 0.0,
            "rollMadDeg": round(roll_mad, 2),
            "rollToleranceDeg": round(max(5.5, min(15.0, 2.5 * roll_mad)), 2),
            "yawMedianDeg": round(yaw_med, 2) if yaw_med is not None else 0.0,
            "yawMadDeg": round(yaw_mad, 2),
            "yawToleranceDeg": round(max(12.0, min(28.0, 2.5 * yaw_mad)), 2),
            "faceScaleMedian": round(scale_med, 4) if scale_med is not None else None,
            "swayStd": round(head_sway_std, 4),
            "eyeContactPct": eye_contact_pct,
        }

    # 2. Hombros y apertura
    if shoulders_ok:
        sh_tilts = _extract_numeric(valid_frames, "shoulder_tilt_deg")
        sh_tilts_speak = _extract_numeric(speaking_frames, "shoulder_tilt_deg") or sh_tilts
        sh_slopes = _extract_numeric(valid_frames, "shoulder_slope")
        sh_ratios = _extract_numeric(valid_frames, "shoulder_to_face_ratio")
        sh_ratios_speak = _extract_numeric(speaking_frames, "shoulder_to_face_ratio") or sh_ratios
        sh_widths = _extract_numeric(valid_frames, "shoulder_width_norm")
        sh_yaws = _extract_numeric(valid_frames, "shoulder_yaw_deg")

        tilt_med, _ = _median_and_mad(sh_tilts)
        _, tilt_mad = _median_and_mad(sh_tilts_speak)
        slope_med, _ = _median_and_mad(sh_slopes)
        ratio_med, _ = _median_and_mad(sh_ratios)
        _, ratio_mad = _median_and_mad(sh_ratios_speak)
        width_med, _ = _median_and_mad(sh_widths)
        sh_yaw_med, _ = _median_and_mad(sh_yaws)

        rel_ratio_mad = (ratio_mad / ratio_med) if (ratio_med and ratio_med > 0.1) else 0.0
        metrics["shoulders"] = {
            "tiltMedianDeg": round(tilt_med, 2) if tilt_med is not None else 0.0,
            "tiltMadDeg": round(tilt_mad, 2),
            "tiltToleranceDeg": round(max(3.5, min(10.0, 2.5 * tilt_mad)), 2),
            "slopeMedian": round(slope_med, 4) if slope_med is not None else 0.0,
            "widthMedian": round(width_med, 4) if width_med is not None else None,
            "widthToFaceMedian": round(ratio_med, 3) if ratio_med is not None else None,
            "widthToFaceMad": round(ratio_mad, 3),
            # Acortamiento relativo sostenido que evidencia encorvamiento/cierre de hombros
            "slouchDropThresholdPct": round(max(12.0, min(25.0, rel_ratio_mad * 220.0)), 1),
            "yawMedianDeg": round(sh_yaw_med, 2) if sh_yaw_med is not None else 0.0,
        }

    # 3. Tronco y postura
    if torso_ok:
        cx_all = _extract_numeric(valid_frames, "torso_center_x")
        cx_speak = _extract_numeric(speaking_frames, "torso_center_x") or cx_all
        cy_all = _extract_numeric(valid_frames, "torso_center_y")
        neck_all = _extract_numeric(valid_frames, "neck_head_drop_ratio")
        neck_speak = _extract_numeric(speaking_frames, "neck_head_drop_ratio") or neck_all
        torso_tilts = _extract_numeric(valid_frames, "torso_tilt_deg") if hips_ok else []

        cx_med, _ = _median_and_mad(cx_all)
        cy_med, _ = _median_and_mad(cy_all)
        sway_std = float(np.std(cx_speak)) if len(cx_speak) > 1 else 0.0
        neck_med, _ = _median_and_mad(neck_all)
        _, neck_mad = _median_and_mad(neck_speak)
        rel_neck_mad = (neck_mad / neck_med) if (neck_med and neck_med > 0.05) else 0.0

        torso_entry: Dict[str, Any] = {
            "centerXMedian": round(cx_med, 4) if cx_med is not None else 0.5,
            "centerYMedian": round(cy_med, 4) if cy_med is not None else None,
            "swayStd": round(sway_std, 4),
            "swayTolerance": round(max(0.022, min(0.075, 2.2 * sway_std)), 4),
            "shiftToleranceX": round(max(0.055, min(0.14, 3.0 * sway_std)), 4),
            "neckHeadDropMedian": round(neck_med, 4) if neck_med is not None else None,
            "neckDropThresholdPct": round(max(12.0, min(26.0, rel_neck_mad * 220.0)), 1),
            "hipsVisible": bool(hips_ok),
        }
        if hips_ok and torso_tilts:
            t_med, t_mad = _median_and_mad(torso_tilts)
            torso_entry["tiltMedianDeg"] = round(t_med, 2) if t_med is not None else 0.0
            torso_entry["tiltToleranceDeg"] = round(max(5.0, min(14.0, 2.5 * t_mad)), 2)
        metrics["torso"] = torso_entry

    # 4. Estabilidad y gestos (manos cuando sean visibles)
    if hands_ok:
        hands_active_pct = round(
            (sum(1 for f in valid_frames if f.get("hands_active")) / n_valid) * 100.0,
            1,
        )
        motions = _compute_hand_motion_series(speaking_frames) or _compute_hand_motion_series(valid_frames)
        motion_mean = float(np.mean(motions)) if motions else 0.0
        metrics["hands"] = {
            "visiblePct": hands_pct,
            "activePct": hands_active_pct,
            "motionMean": round(motion_mean, 4),
            "motionUpperTolerance": round(max(0.08, min(0.25, 2.8 * motion_mean)), 4),
        }

    # Determinar calidad global y mensaje claro sin jerga técnica (VISUM)
    framing_excluded = [z for z in excluded_zones if z not in user_excluded_set]
    if not framing_excluded:
        quality_status = "good"
        if user_excluded:
            excl_txt = _format_zone_list_es(user_excluded)
            message = (
                f"Tu referencia corporal está registrada respetando tus exclusiones ({excl_txt}). "
                "Durante la entrevista, VoxReady comparará únicamente las zonas activas respecto de tu postura inicial."
            )
        else:
            message = (
                "Tu referencia corporal está registrada. Durante los ejercicios, VoxReady analizará cambios "
                "relevantes respecto de esta postura inicial y te entregará recomendaciones para comunicar "
                "con mayor claridad y presencia. Puedes moverte y gesticular naturalmente."
            )
    else:
        quality_status = "partial"
        if framing_excluded == ["hands"]:
            message = (
                "Tu postura seleccionada quedó registrada. Como tus manos no se vieron en el encuadre, "
                "esa medición se excluirá sin penalizarte. Si quieres incluirlas, puedes ajustar la cámara y repetir."
            )
        else:
            missing_txt = _format_zone_list_es(framing_excluded)
            message = (
                f"Registramos tu referencia, pero {missing_txt} no se observó con suficiente claridad en el encuadre. "
                "Puedes ajustar la cámara y repetir, o continuar excluyendo esas mediciones sin penalización."
            )

    return {
        "status": "ready",
        "qualityStatus": quality_status,
        "durationSeconds": est_duration,
        "framesAnalyzed": n_valid,
        "visibleZones": visible_zones,
        "excludedZones": excluded_zones,
        "baselineMetrics": metrics,
        "errorMessage": None,
        "message": message,
    }


def compare_interview_to_baseline(
    interview_frame_details: Optional[Sequence[Dict[str, Any]]],
    baseline_record: Optional[Dict[str, Any]],
    *,
    turns: Optional[Sequence[Dict[str, Any]]] = None,
    frame_files: Optional[Sequence[str]] = None,
    adaptive_fps: float = 2.0,
) -> Optional[Dict[str, Any]]:
    """
    Compara la serie temporal de fotogramas de la entrevista contra la línea base personal
    de la sesión. Retorna ``None`` si la sesión no tiene línea base lista (fallback estándar).
    """
    if not isinstance(baseline_record, dict) or str(baseline_record.get("status") or "").lower() != "ready":
        return None
    bm = baseline_record.get("baselineMetrics")
    if not isinstance(bm, dict) or not bm:
        return None

    valid_frames = [f for f in (interview_frame_details or []) if isinstance(f, dict) and f.get("valid")]
    if len(valid_frames) < 3:
        return None

    visible_zones = list(baseline_record.get("visibleZones") or [])
    excluded_zones = list(baseline_record.get("excludedZones") or [])
    if not visible_zones:
        for z in ALL_BODY_ZONES:
            if z in bm:
                visible_zones.append(z)

    fps = max(0.5, float(adaptive_fps or 2.0))
    # 3 segundos continuos definen desviación sostenida (en clips muy cortos se acota al 50% de frames)
    min_run = min(max(2, int(round(SUSTAINED_DEVIATION_SECONDS * fps))), max(2, len(valid_frames) // 2))

    zone_scores: Dict[str, float] = {}
    sustained: Dict[str, float] = {}
    deltas: Dict[str, Optional[float]] = {}
    observations: List[str] = []

    # --- Variable 1: Cabeza y mentón ---
    head_ref = bm.get("head")
    if "head" in visible_zones and isinstance(head_ref, dict):
        ref_pitch = float(head_ref.get("pitchMedianDeg", 0.0))
        tol_pitch = float(head_ref.get("pitchToleranceDeg", 8.0))
        ref_roll = float(head_ref.get("rollMedianDeg", 0.0))
        tol_roll = float(head_ref.get("rollToleranceDeg", 6.5))
        ref_yaw = float(head_ref.get("yawMedianDeg", 0.0))
        tol_yaw = float(head_ref.get("yawToleranceDeg", 14.0))

        pitch_flags: List[bool] = []
        roll_flags: List[bool] = []
        yaw_flags: List[bool] = []
        pitch_vals: List[float] = []
        roll_vals: List[float] = []
        yaw_vals: List[float] = []

        for f in valid_frames:
            if f.get("head_pitch_deg") is not None:
                p = float(f["head_pitch_deg"])
                pitch_vals.append(p)
                pitch_flags.append(abs(p - ref_pitch) > tol_pitch)
            if f.get("head_roll_deg") is not None:
                r = float(f["head_roll_deg"])
                roll_vals.append(r)
                roll_flags.append(abs(r - ref_roll) > tol_roll)
            if f.get("head_yaw_deg") is not None:
                y = float(f["head_yaw_deg"])
                yaw_vals.append(y)
                yaw_flags.append(abs(y - ref_yaw) > tol_yaw)

        pitch_sus = _sustained_deviation_pct(pitch_flags, min_run)
        roll_sus = _sustained_deviation_pct(roll_flags, min_run)
        yaw_sus = _sustained_deviation_pct(yaw_flags, min_run)
        sustained["headPitchSustainedPct"] = pitch_sus
        sustained["headRollSustainedPct"] = roll_sus
        sustained["headYawSustainedPct"] = yaw_sus

        int_pitch_med, _ = _median_and_mad(pitch_vals)
        int_roll_med, _ = _median_and_mad(roll_vals)
        deltas["headPitchDeltaDeg"] = round(int_pitch_med - ref_pitch, 2) if int_pitch_med is not None else None
        deltas["headRollDeltaDeg"] = round(int_roll_med - ref_roll, 2) if int_roll_med is not None else None

        # Descuento continuo proporcional a la deriva media respecto a la tolerancia personal
        mean_pitch_dev = float(np.mean([abs(v - ref_pitch) for v in pitch_vals])) if pitch_vals else 0.0
        mean_roll_dev = float(np.mean([abs(v - ref_roll) for v in roll_vals])) if roll_vals else 0.0
        mean_yaw_dev = float(np.mean([abs(v - ref_yaw) for v in yaw_vals])) if yaw_vals else 0.0
        head_drift_ratio = (
            (0.45 * (mean_pitch_dev / max(tol_pitch, 1.0)))
            + (0.35 * (mean_roll_dev / max(tol_roll, 1.0)))
            + (0.20 * (mean_yaw_dev / max(tol_yaw, 1.0)))
        )
        head_drift_penalty = min(28.0, head_drift_ratio * 34.0)
        head_penalty = head_drift_penalty + (pitch_sus * 0.55) + (roll_sus * 0.50) + (yaw_sus * 0.35)
        zone_scores["head"] = round(max(20.0, min(100.0, 100.0 - head_penalty)), 1)

        if pitch_sus >= 20.0:
            direction = "hacia abajo" if (deltas["headPitchDeltaDeg"] or 0.0) > 0 else "hacia atrás"
            observations.append(
                f"Se observó una inclinación sostenida de la cabeza {direction} respecto de tu referencia inicial "
                f"durante el {pitch_sus:.0f}% del tiempo evaluado."
            )
        elif roll_sus >= 20.0:
            observations.append(
                f"Se detectó ladeo lateral sostenido de cabeza respecto de tu postura neutra ({roll_sus:.0f}% del tiempo)."
            )
        elif yaw_sus >= 25.0:
            observations.append(
                f"La orientación de la cabeza se mantuvo girada fuera del eje de cámara de forma sostenida ({yaw_sus:.0f}% del tiempo)."
            )
        else:
            observations.append(
                "Mantuviste la cabeza y el mentón alineados con tu referencia personal, con movimientos naturales sin desvíos persistentes."
            )

    # --- Variable 2: Hombros y apertura (incluye detección de encorvamiento) ---
    sh_ref = bm.get("shoulders")
    if "shoulders" in visible_zones and isinstance(sh_ref, dict):
        ref_tilt = float(sh_ref.get("tiltMedianDeg", 0.0))
        tol_tilt = float(sh_ref.get("tiltToleranceDeg", 4.5))
        ref_ratio = sh_ref.get("widthToFaceMedian")
        slouch_thresh_pct = float(sh_ref.get("slouchDropThresholdPct", 12.0))
        ref_sh_yaw = float(sh_ref.get("yawMedianDeg", 0.0))

        tilt_flags: List[bool] = []
        slouch_flags: List[bool] = []
        tilt_vals: List[float] = []
        ratio_vals: List[float] = []

        for f in valid_frames:
            if not f.get("shoulders_visible"):
                continue
            if f.get("shoulder_tilt_deg") is not None:
                t = float(f["shoulder_tilt_deg"])
                tilt_vals.append(t)
                tilt_flags.append(abs(t - ref_tilt) > tol_tilt)
            if ref_ratio and float(ref_ratio) > 0.1 and f.get("shoulder_to_face_ratio") is not None:
                cur_r = float(f["shoulder_to_face_ratio"])
                ratio_vals.append(cur_r)
                # Contrastar con orientación del torso para no confundir giro breve con encorvamiento
                cur_yaw = float(f["shoulder_yaw_deg"]) if f.get("shoulder_yaw_deg") is not None else ref_sh_yaw
                drop_pct = ((float(ref_ratio) - cur_r) / float(ref_ratio)) * 100.0
                slouch_flags.append((drop_pct >= slouch_thresh_pct) and (abs(cur_yaw - ref_sh_yaw) < 28.0))

        asym_sus = _sustained_deviation_pct(tilt_flags, min_run)
        slouch_sus = _sustained_deviation_pct(slouch_flags, min_run)
        sustained["shoulderAsymmetrySustainedPct"] = asym_sus
        sustained["shoulderSlouchSustainedPct"] = slouch_sus

        int_tilt_med, _ = _median_and_mad(tilt_vals)
        int_ratio_med, _ = _median_and_mad(ratio_vals)
        deltas["shoulderTiltDeltaDeg"] = round(int_tilt_med - ref_tilt, 2) if int_tilt_med is not None else None
        if ref_ratio and float(ref_ratio) > 0.1 and int_ratio_med is not None:
            deltas["shoulderOpennessChangePct"] = round(((int_ratio_med - float(ref_ratio)) / float(ref_ratio)) * 100.0, 1)
        else:
            deltas["shoulderOpennessChangePct"] = None

        mean_tilt_dev = float(np.mean([abs(v - ref_tilt) for v in tilt_vals])) if tilt_vals else 0.0
        mean_slouch_pct = (
            float(np.mean([max(0.0, ((float(ref_ratio) - v) / float(ref_ratio)) * 100.0) for v in ratio_vals]))
            if (ref_ratio and float(ref_ratio) > 0.1 and ratio_vals)
            else 0.0
        )
        sh_drift_penalty = min(24.0, ((mean_tilt_dev / max(tol_tilt, 1.0)) * 28.0) + (mean_slouch_pct * 1.1))
        sh_penalty = sh_drift_penalty + (asym_sus * 0.45) + (slouch_sus * 0.65)
        zone_scores["shoulders"] = round(max(20.0, min(100.0, 100.0 - sh_penalty)), 1)

        if slouch_sus >= 20.0:
            observations.append(
                f"Se observó un acortamiento sostenido en la apertura aparente de hombros ({slouch_sus:.0f}% del tiempo), "
                "señal compatible con encorvamiento respecto de tu postura calibrada."
            )
        elif asym_sus >= 20.0:
            observations.append(
                f"Se detectó desnivel sostenido en los hombros respecto de tu simetría inicial ({asym_sus:.0f}% del tiempo)."
            )
        else:
            observations.append(
                "Conservaste una apertura y simetría de hombros consistente con tu postura de referencia."
            )

    # --- Variable 3: Tronco y postura ---
    torso_ref = bm.get("torso")
    if "torso" in visible_zones and isinstance(torso_ref, dict):
        ref_cx = float(torso_ref.get("centerXMedian", 0.5))
        tol_shift_x = float(torso_ref.get("shiftToleranceX", 0.06))
        ref_neck = torso_ref.get("neckHeadDropMedian")
        neck_thresh_pct = float(torso_ref.get("neckDropThresholdPct", 14.0))
        hips_visible_ref = bool(torso_ref.get("hipsVisible", False))
        ref_torso_tilt = torso_ref.get("tiltMedianDeg")
        tol_torso_tilt = float(torso_ref.get("tiltToleranceDeg", 6.0))

        shift_flags: List[bool] = []
        neck_flags: List[bool] = []
        trunk_tilt_flags: List[bool] = []
        cx_devs: List[float] = []
        neck_drops_pct: List[float] = []

        for f in valid_frames:
            if not f.get("torso_visible", f.get("shoulders_visible")):
                continue
            if f.get("torso_center_x") is not None:
                dev_x = abs(float(f["torso_center_x"]) - ref_cx)
                cx_devs.append(dev_x)
                shift_flags.append(dev_x > tol_shift_x)
            if ref_neck and float(ref_neck) > 0.05 and f.get("neck_head_drop_ratio") is not None:
                cur_n = float(f["neck_head_drop_ratio"])
                drop_pct = ((float(ref_neck) - cur_n) / float(ref_neck)) * 100.0
                neck_drops_pct.append(max(0.0, drop_pct))
                neck_flags.append(drop_pct >= neck_thresh_pct)
            if hips_visible_ref and ref_torso_tilt is not None and f.get("torso_tilt_deg") is not None:
                trunk_tilt_flags.append(abs(float(f["torso_tilt_deg"]) - float(ref_torso_tilt)) > tol_torso_tilt)

        shift_sus = _sustained_deviation_pct(shift_flags, min_run)
        neck_sus = _sustained_deviation_pct(neck_flags, min_run)
        trunk_sus = _sustained_deviation_pct(trunk_tilt_flags, min_run) if trunk_tilt_flags else 0.0
        sustained["torsoShiftSustainedPct"] = shift_sus
        sustained["neckDropSustainedPct"] = neck_sus
        if hips_visible_ref:
            sustained["torsoTiltSustainedPct"] = trunk_sus

        mean_cx_dev = float(np.mean(cx_devs)) if cx_devs else 0.0
        mean_neck_drop = float(np.mean(neck_drops_pct)) if neck_drops_pct else 0.0
        torso_drift_penalty = min(24.0, ((mean_cx_dev / max(tol_shift_x, 0.01)) * 28.0) + (mean_neck_drop * 1.1))
        torso_penalty = torso_drift_penalty + (shift_sus * 0.45) + (neck_sus * 0.55) + (trunk_sus * 0.45)
        zone_scores["torso"] = round(max(20.0, min(100.0, 100.0 - torso_penalty)), 1)

        if neck_sus >= 20.0:
            observations.append(
                f"El eje cabeza-hombros se hundió de forma sostenida ({neck_sus:.0f}% del tiempo) frente a tu referencia erguida."
            )
        elif shift_sus >= 25.0 or trunk_sus >= 25.0:
            observations.append(
                "El tronco presentó desplazamientos sostenidos fuera de tu eje postural inicial."
            )

    # --- Variable 4: Estabilidad corporal y gestos (respeta zonas excluidas) ---
    evaluate_torso_sway = ("torso" in visible_zones) and isinstance(torso_ref, dict)
    evaluate_head_sway = ("head" in visible_zones) and isinstance(head_ref, dict)
    evaluate_hands = ("hands" in visible_zones) and isinstance(bm.get("hands"), dict)

    if evaluate_torso_sway or evaluate_head_sway or evaluate_hands:
        stability_penalty = 0.0
        if evaluate_torso_sway:
            int_cx = _extract_numeric(valid_frames, "torso_center_x")
            int_sway = float(np.std(int_cx)) if len(int_cx) > 1 else 0.0
            ref_sway_tol = float((torso_ref or {}).get("swayTolerance", 0.025))
            sway_ratio = round(int_sway / max(ref_sway_tol, 0.015), 2)
            deltas["bodySwayRatio"] = sway_ratio
            stability_penalty += min(16.0, sway_ratio * 16.0)
            if int_sway > ref_sway_tol:
                stability_penalty += min(38.0, ((int_sway - ref_sway_tol) / ref_sway_tol) * 30.0)
            if sway_ratio >= 1.6:
                observations.append(
                    "Se registraron oscilaciones repetidas del torso por encima de tu estabilidad base."
                )

        if evaluate_head_sway:
            int_hx = _extract_numeric(valid_frames, "head_center_x")
            int_hy = _extract_numeric(valid_frames, "head_center_y")
            int_head_sway = (
                math.hypot(float(np.std(int_hx)), float(np.std(int_hy)))
                if len(int_hx) > 1 and len(int_hy) == len(int_hx)
                else 0.0
            )
            ref_head_sway = float((head_ref or {}).get("swayStd", 0.015))
            head_sway_tol = max(0.025, 2.2 * ref_head_sway)
            head_sway_ratio = int_head_sway / max(head_sway_tol, 0.015)
            stability_penalty += min(14.0, head_sway_ratio * 14.0)
            if int_head_sway > head_sway_tol:
                stability_penalty += min(22.0, ((int_head_sway - head_sway_tol) / head_sway_tol) * 20.0)

        hands_ref = bm.get("hands")
        if evaluate_hands and isinstance(hands_ref, dict):
            int_motions = _compute_hand_motion_series(valid_frames)
            int_motion_mean = float(np.mean(int_motions)) if int_motions else 0.0
            motion_upper = float(hands_ref.get("motionUpperTolerance", 0.12))
            deltas["handMotionMean"] = round(int_motion_mean, 4)
            if int_motion_mean > motion_upper:
                stability_penalty += min(20.0, ((int_motion_mean - motion_upper) / motion_upper) * 25.0)
                observations.append(
                    "Los movimientos de manos superaron de forma reiterada tu rango natural basal, lo que puede distraer la atención del mensaje."
                )

        zone_scores["stability"] = round(max(20.0, min(100.0, 100.0 - stability_penalty)), 1)

    # Redistribuir pesos únicamente entre las zonas evaluadas (nunca penalizar zonas excluidas)
    base_weights = {"head": 0.35, "shoulders": 0.30, "torso": 0.20, "stability": 0.15}
    active_weights = {k: w for k, w in base_weights.items() if k in zone_scores}
    weight_sum = sum(active_weights.values()) or 1.0
    personalized_posture_score = round(
        sum(zone_scores[k] * (w / weight_sum) for k, w in active_weights.items()),
        1,
    )

    # Resumen compacto por turno si hay marcas temporales de turnos
    per_turn_notes: List[Dict[str, Any]] = []
    if turns and isinstance(turns, Sequence):
        files_list = list(frame_files or [])
        timed_frames: List[Tuple[float, Dict[str, Any]]] = []
        for idx, detail in enumerate(interview_frame_details or []):
            if not isinstance(detail, dict) or not detail.get("valid", True):
                continue
            fname = str(detail.get("frame_name") or "").strip()
            if not fname and idx < len(files_list):
                fname = Path(files_list[idx]).name
            match = re.search(r"frame_(\d+)", fname, re.IGNORECASE)
            frame_no = int(match.group(1)) if match else (idx + 1)
            ts_ms = ((max(1, frame_no) - 0.5) / fps) * 1000.0
            timed_frames.append((ts_ms, detail))

        for t_pos, turn in enumerate(turns, start=1):
            t_idx = int(turn.get("turnIndex") or turn.get("turn_index") or t_pos)
            start_ms = turn.get("startOffsetMs") if turn.get("startOffsetMs") is not None else turn.get("start_offset_ms")
            end_ms = turn.get("endOffsetMs") if turn.get("endOffsetMs") is not None else turn.get("end_offset_ms")
            if start_ms is None or end_ms is None or float(end_ms) <= float(start_ms):
                continue
            t_frames = [d for ts, d in timed_frames if float(start_ms) <= ts <= float(end_ms)]
            if len(t_frames) < 3:
                continue
            t_min_run = min(max(2, int(round(SUSTAINED_DEVIATION_SECONDS * fps))), max(2, len(t_frames) // 2))
            turn_flags: List[str] = []
            if isinstance(head_ref, dict) and "head" in visible_zones:
                rp = float(head_ref.get("pitchMedianDeg", 0.0))
                tp = float(head_ref.get("pitchToleranceDeg", 8.0))
                pf = [abs(float(f["head_pitch_deg"]) - rp) > tp for f in t_frames if f.get("head_pitch_deg") is not None]
                if _sustained_deviation_pct(pf, t_min_run) >= 35.0:
                    turn_flags.append("inclinación sostenida de cabeza")
            if isinstance(sh_ref, dict) and "shoulders" in visible_zones and sh_ref.get("widthToFaceMedian"):
                rr = float(sh_ref["widthToFaceMedian"])
                st = float(sh_ref.get("slouchDropThresholdPct", 12.0))
                sf = [
                    (((rr - float(f["shoulder_to_face_ratio"])) / rr) * 100.0) >= st
                    for f in t_frames
                    if f.get("shoulders_visible") and f.get("shoulder_to_face_ratio") is not None
                ]
                if _sustained_deviation_pct(sf, t_min_run) >= 35.0:
                    turn_flags.append("cierre sostenido de hombros")
            if turn_flags:
                per_turn_notes.append({"turnIndex": t_idx, "sustainedChanges": turn_flags})

    return {
        "mode": "personal_baseline",
        "status": "ready",
        "qualityStatus": baseline_record.get("qualityStatus") or "good",
        "visibleZones": visible_zones,
        "excludedZones": excluded_zones,
        "userExcludedZones": list(bm.get("userExcludedZones") or []),
        "personalizedPostureScore": personalized_posture_score,
        "zoneScores": zone_scores,
        "sustainedDeviations": sustained,
        "deltas": deltas,
        "observations": observations,
        "excludedNotice": _build_exclusion_notice(excluded_zones, bm.get("userExcludedZones")),
        "perTurnChanges": per_turn_notes,
    }
