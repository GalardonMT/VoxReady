"""Pruebas unitarias para Fase 3: baseline_analyzer, /analyze-baseline, puntaje Expresión y narrativa VISUM."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

WORKER_DIR = Path(__file__).resolve().parents[1]
if str(WORKER_DIR) not in sys.path:
    sys.path.insert(0, str(WORKER_DIR))

from core.baseline_analyzer import compute_body_baseline, compare_interview_to_baseline
from core.narrative_generator import generate_visum_report
from core.pipeline_orchestrator import process_baseline_clip
from core.report_builder import calculate_expression_area_score, sanitize_report_json
import main as worker_main


def _frame(
    *,
    frame_name: str = "",
    face: bool = True,
    shoulders: bool = True,
    hips: bool = False,
    hands: bool = True,
    pitch: float = 3.0,
    roll: float = 0.0,
    yaw: float = 0.0,
    sh_tilt: float = 0.5,
    sh_ratio: float = 3.5,
    sh_yaw: float = 0.0,
    torso_x: float = 0.50,
    neck_drop: float = 0.62,
    l_wrist=None,
    r_wrist=None,
    eye: bool = True,
):
    return {
        **({"frame_name": frame_name} if frame_name else {}),
        "valid": True,
        "eye_contact": eye,
        "pose_detected": shoulders,
        "face_detected": face,
        "shoulders_visible": shoulders,
        "torso_visible": shoulders,
        "hips_visible": hips,
        "hands_visible": hands,
        "hands_active": hands,
        "shoulder_slope": abs(sh_tilt) / 50.0,
        "shoulder_tilt_deg": sh_tilt if shoulders else None,
        "shoulder_width_norm": 0.45 if shoulders else None,
        "shoulder_to_face_ratio": sh_ratio if (shoulders and face) else None,
        "shoulder_yaw_deg": sh_yaw if shoulders else None,
        "torso_center_x": torso_x,
        "torso_center_y": 0.50 if shoulders else None,
        "torso_tilt_deg": 0.0 if (hips and shoulders) else None,
        "neck_head_drop_ratio": neck_drop if (shoulders and face) else None,
        "head_pitch_deg": pitch if face else None,
        "head_roll_deg": roll if face else None,
        "head_yaw_deg": yaw if face else None,
        "head_center_x": 0.50 if face else None,
        "head_center_y": 0.24 if face else None,
        "face_scale": 0.14 if face else None,
        "left_wrist_xy": l_wrist if l_wrist is not None else ([0.62, 0.80] if hands else None),
        "right_wrist_xy": r_wrist if r_wrist is not None else ([0.38, 0.80] if hands else None),
    }


def _build_reference_frames(*, hands: bool = True, shoulders: bool = True, count: int = 24):
    frames = []
    for i in range(count):
        # Primeros 6 frames tranquilos, luego ligera naturalidad hablando
        wiggle = 0.0 if i < 6 else ((i % 3) - 1) * 1.2
        dx = 0.0 if i < 6 else ((i % 3) - 1) * 0.004
        frames.append(
            _frame(
                frame_name=f"frame_{i+1:05d}.jpg",
                shoulders=shoulders,
                hands=hands,
                pitch=3.0 + wiggle,
                roll=0.5 + (wiggle * 0.5),
                yaw=wiggle * 1.5,
                sh_tilt=0.5 + (wiggle * 0.3),
                sh_ratio=3.5 + (dx * 5.0),
                torso_x=0.50 + dx,
                neck_drop=0.62 + (dx * 0.5),
                l_wrist=[0.62 + dx, 0.80 - abs(dx)] if hands else None,
                r_wrist=[0.38 - dx, 0.80 - abs(dx)] if hands else None,
            )
        )
    return frames


def test_compute_body_baseline_good_partial_and_failed_cases():
    # 1. Encuadre completo (rostro, hombros, tronco y manos)
    good = compute_body_baseline(_build_reference_frames(hands=True, shoulders=True), fps=1.0)
    assert good["status"] == "ready"
    assert good["qualityStatus"] == "good"
    assert good["visibleZones"] == ["head", "shoulders", "torso", "hands"]
    assert good["excludedZones"] == []
    assert good["baselineMetrics"]["head"]["pitchMedianDeg"] == pytest.approx(3.0, abs=0.5)
    assert good["baselineMetrics"]["shoulders"]["widthToFaceMedian"] == pytest.approx(3.5, abs=0.05)

    # 2. Plano medio sin manos -> manos excluidas sin fallar
    no_hands = compute_body_baseline(_build_reference_frames(hands=False, shoulders=True), fps=1.0)
    assert no_hands["status"] == "ready"
    assert no_hands["qualityStatus"] == "partial"
    assert no_hands["visibleZones"] == ["head", "shoulders", "torso"]
    assert no_hands["excludedZones"] == ["hands"]
    assert "hands" not in no_hands["baselineMetrics"]

    # 3. Pocos fotogramas válidos o sin rostro -> failed / poor
    too_short = compute_body_baseline([_frame() for _ in range(3)], fps=1.0)
    assert too_short["status"] == "failed"
    assert too_short["qualityStatus"] == "poor"

    no_face = compute_body_baseline([_frame(face=False) for _ in range(12)], fps=1.0)
    assert no_face["status"] == "failed"
    assert no_face["qualityStatus"] == "poor"


def test_compare_interview_distinguishes_brief_gestures_from_sustained_slouching():
    baseline = compute_body_baseline(_build_reference_frames(hands=False, shoulders=True), fps=1.0)

    # Entrevista 1: alineada con referencia + 2 gestos breves aislados de 1-2 frames (NO deben penalizar)
    aligned_frames = []
    for i in range(20):
        brief_nod = (i in (4, 12))  # 1 frame aislado (0.5s a 2 FPS)
        aligned_frames.append(
            _frame(
                frame_name=f"frame_{i+1:05d}.jpg",
                hands=False,
                pitch=18.0 if brief_nod else 3.5,
                roll=0.5,
                yaw=18.0 if brief_nod else 1.0,
                sh_tilt=0.8,
                sh_ratio=3.45,
                torso_x=0.502,
                neck_drop=0.61,
            )
        )
    comp_good = compare_interview_to_baseline(aligned_frames, baseline, adaptive_fps=2.0)
    assert comp_good is not None
    assert comp_good["mode"] == "personal_baseline"
    assert comp_good["sustainedDeviations"]["headPitchSustainedPct"] == 0.0
    assert comp_good["sustainedDeviations"]["shoulderSlouchSustainedPct"] == 0.0
    assert comp_good["personalizedPostureScore"] >= 88.0
    assert comp_good["excludedZones"] == ["hands"]
    assert comp_good["excludedNotice"] is not None

    # Entrevista 2: encorvamiento y mentón caído SOSTENIDOS durante 12 frames (con 1 frame de jitter al medio)
    slouched_frames = []
    for i in range(20):
        slouch = (4 <= i < 16) and (i != 10)  # 1 frame aislado de jitter NO debe borrar la racha sostenida
        slouched_frames.append(
            _frame(
                frame_name=f"frame_{i+1:05d}.jpg",
                hands=False,
                pitch=22.0 if slouch else 3.5,
                roll=1.0,
                sh_tilt=1.0,
                sh_ratio=2.65 if slouch else 3.45,  # -24% de apertura aparente -> encorvamiento sostenido
                torso_x=0.50,
                neck_drop=0.45 if slouch else 0.61,
            )
        )
    turns = [
        {"turn_index": 1, "start_offset_ms": 0, "end_offset_ms": 2000},
        {"turn_index": 2, "start_offset_ms": 2000, "end_offset_ms": 8000},
    ]
    comp_slouch = compare_interview_to_baseline(slouched_frames, baseline, turns=turns, adaptive_fps=2.0)
    assert comp_slouch is not None
    assert comp_slouch["sustainedDeviations"]["headPitchSustainedPct"] >= 50.0
    assert comp_slouch["sustainedDeviations"]["shoulderSlouchSustainedPct"] >= 50.0
    assert comp_slouch["personalizedPostureScore"] < 68.0
    assert comp_slouch["personalizedPostureScore"] < (comp_good["personalizedPostureScore"] - 25.0)
    assert any("encorvamiento" in obs.lower() for obs in comp_slouch["observations"])
    assert any(t["turnIndex"] == 2 for t in comp_slouch["perTurnChanges"])

    # Verificar puntaje Expresión: con manos excluidas en calibración, aplica base neutra (50)
    # para no castigar con 0 como antes (63.3) ni inflar artificialmente a 98-100
    vision_summary = {
        "eye_contact_pct": 90.0,
        "shoulder_stability_score": 95.0,
        "body_sway_std": 0.005,
        "hands_visible_pct": 0.0,
        "hands_active_pct": 0.0,
    }
    score_legacy = calculate_expression_area_score(vision_summary)
    score_personal = calculate_expression_area_score(vision_summary, baseline_comparison=comp_good)
    assert score_legacy["score"] == pytest.approx(63.3, abs=0.5)
    assert 76.0 <= score_personal["score"] <= 86.0
    assert score_personal["metrics"]["manos_excluidas"] is True


def test_process_baseline_clip_always_deletes_temporary_blob_uk_gdpr(tmp_path):
    session_id = "A1B2C3D4-E5F6-47A8-B9C0-112233445566"
    lower_id = session_id.lower()
    blob_path = f"baselines/{lower_id}.webm"

    fake_frames = [str(tmp_path / f"frame_{i:05d}.jpg") for i in range(1, 13)]
    for fp in fake_frames:
        Path(fp).write_bytes(b"\xff\xd8\xff\xd9")

    deleted_calls = []
    upserted_calls = []

    class _FakeDB:
        def upsert_session_body_baseline(self, **kwargs):
            upserted_calls.append(kwargs)

    class _FakeVision:
        def __init__(self, **_k):
            pass

        def analyze_frames(self, _paths, fps=1.0):
            return {"frame_details": _build_reference_frames(hands=True, count=12)}

    with (
        patch("core.pipeline_orchestrator.SQL_CONN_STR", "Server=fake;"),
        patch("core.pipeline_orchestrator.DatabaseService", return_value=_FakeDB()),
        patch("core.pipeline_orchestrator.download_blob", return_value=("recordings", blob_path)),
        patch("core.pipeline_orchestrator.probe_media_duration", return_value=24.5),
        patch("core.pipeline_orchestrator.extract_baseline_frames", return_value=fake_frames),
        patch("core.pipeline_orchestrator.VisionClient", _FakeVision),
        patch(
            "core.pipeline_orchestrator.delete_baseline_blob_best_effort",
            side_effect=lambda c, b: deleted_calls.append((c, b)) or True,
        ),
    ):
        res = process_baseline_clip(
            session_id=session_id,
            client_id="33333333-3333-4333-8333-333333333333",
            blob_path=blob_path,
        )

    assert res["status"] == "ready"
    assert res["sessionId"] == lower_id
    assert len(upserted_calls) == 1
    assert upserted_calls[0]["status"] == "ready"
    assert deleted_calls == [("recordings", blob_path)]

    # Incluso cuando falla la descarga/análisis, el blob temporal se limpia en finally
    deleted_on_error = []
    with (
        patch("core.pipeline_orchestrator.SQL_CONN_STR", ""),
        patch("core.pipeline_orchestrator.download_blob", side_effect=RuntimeError("blob corrupt")),
        patch(
            "core.pipeline_orchestrator.delete_baseline_blob_best_effort",
            side_effect=lambda c, b: deleted_on_error.append((c, b)) or True,
        ),
    ):
        err_res = process_baseline_clip(
            session_id=session_id,
            client_id="33333333-3333-4333-8333-333333333333",
            blob_path=blob_path,
        )
    assert err_res["status"] == "failed"
    assert len(deleted_on_error) == 1
    assert deleted_on_error[0][1] == blob_path

    # Ruta ajena rechazada explícitamente
    with pytest.raises(ValueError):
        process_baseline_clip(
            session_id=session_id,
            client_id="33333333-3333-4333-8333-333333333333",
            blob_path="recordings/other.webm",
        )


def test_sanitize_report_and_visum_prompt_include_baseline_comparison():
    baseline_comp = {
        "mode": "personal_baseline",
        "status": "ready",
        "qualityStatus": "partial",
        "visibleZones": ["head", "shoulders", "torso"],
        "excludedZones": ["hands"],
        "personalizedPostureScore": 84.5,
        "zoneScores": {"head": 90.0, "shoulders": 78.0, "torso": 85.0, "stability": 88.0},
        "observations": ["Mantuviste la cabeza alineada con tu postura inicial."],
        "excludedNotice": "Manos excluidas sin penalización.",
    }
    sanitized = sanitize_report_json(
        session_id="s1",
        overall_score=82,
        area_scores={"expression": 87, "voice": 80, "coherence": 81, "empathy": 80},
        vision_metrics={"eye_contact_pct": 89.0, "shoulder_stability_score": 90.0, "total_frames_analyzed": 20},
        audio_metrics={},
        judge_metrics={},
        body_baseline_comparison=baseline_comp,
    )
    assert sanitized["metrics"]["vision"]["bodyBaseline"]["mode"] == "personal_baseline"
    assert sanitized["metrics"]["vision"]["bodyBaseline"]["personalizedPostureScore"] == 84.5

    # Capturar payload enviado al LLM de Síntesis VISUM
    captured_messages = []

    class _FakeCompletions:
        def create(self, **kwargs):
            captured_messages.append(kwargs["messages"])
            raise RuntimeError("stop-after-capture")

    fake_client = MagicMock(spec=["chat"])
    fake_client.chat = MagicMock()
    fake_client.chat.completions = _FakeCompletions()

    generate_visum_report(
        client=fake_client,
        model_name="test-model",
        scenario_info={"title": "Crisis Test"},
        consolidated_json={
            "score_global": 82.0,
            "comparacion_linea_base_corporal": baseline_comp,
            "evaluacion_areas": {
                "expresion": {"score": 87.0, "modo_postura": "personal_baseline"},
                "tono_voz": {"score": 80.0},
                "contenido": {"score": 81.0},
                "empatia": {"score": 80.0},
            },
        },
    )
    assert captured_messages
    user_msg = captured_messages[0][1]["content"]
    assert "comparacion_linea_base_corporal" in user_msg
    assert "personal_baseline" in user_msg


def test_worker_analyze_baseline_endpoint_dispatches_to_processor():
    req = worker_main.BaselineRequest(
        sessionId="a1b2c3d4-e5f6-47a8-b9c0-112233445566",
        clientId="33333333-3333-4333-8333-333333333333",
        blobPath="baselines/a1b2c3d4-e5f6-47a8-b9c0-112233445566.webm",
        excludedZones=["hands"],
    )
    with patch("main.process_baseline_clip", return_value={"sessionId": req.sessionId, "status": "ready"}) as mocked:
        out = asyncio.run(worker_main.analyze_baseline(req))
    assert out == {"sessionId": req.sessionId, "status": "ready"}
    mocked.assert_called_once()
    assert mocked.call_args.kwargs["user_excluded_zones"] == ["hands"]


def test_user_excluded_zones_respected_even_when_visible_and_supports_head_exclusion():
    # 1. El vocero excluye manos manualmente aunque aparezcan 100% visibles en cámara
    bl_no_hands = compute_body_baseline(
        _build_reference_frames(hands=True, shoulders=True),
        fps=1.0,
        user_excluded_zones=["hands"],
    )
    assert bl_no_hands["status"] == "ready"
    assert bl_no_hands["qualityStatus"] == "good"
    assert bl_no_hands["visibleZones"] == ["head", "shoulders", "torso"]
    assert bl_no_hands["excludedZones"] == ["hands"]
    assert "hands" not in bl_no_hands["baselineMetrics"]
    assert bl_no_hands["baselineMetrics"]["userExcludedZones"] == ["hands"]

    comp_no_hands = compare_interview_to_baseline(
        _build_reference_frames(hands=True, shoulders=True, count=16),
        bl_no_hands,
        adaptive_fps=2.0,
    )
    assert comp_no_hands is not None
    assert "por tu elección" in (comp_no_hands["excludedNotice"] or "").lower()
    assert "hands" in comp_no_hands["excludedZones"]

    # 2. Accesibilidad: el vocero excluye cabeza y mentón pero conserva hombros y torso
    bl_no_head = compute_body_baseline(
        _build_reference_frames(hands=False, shoulders=True),
        fps=1.0,
        user_excluded_zones=["head", "hands"],
    )
    assert bl_no_head["status"] == "ready"
    assert bl_no_head["qualityStatus"] == "good"
    assert bl_no_head["visibleZones"] == ["shoulders", "torso"]
    assert bl_no_head["excludedZones"] == ["head", "hands"]
    assert "head" not in bl_no_head["baselineMetrics"]

    # En la entrevista aunque cambie mucho pitch/roll de cabeza, NO penaliza porque cabeza fue excluida
    head_tilted_interview = [
        _frame(pitch=35.0, roll=25.0, sh_tilt=0.5, sh_ratio=3.5, torso_x=0.50, neck_drop=0.62, hands=False)
        for _ in range(16)
    ]
    comp_no_head = compare_interview_to_baseline(head_tilted_interview, bl_no_head, adaptive_fps=2.0)
    assert comp_no_head is not None
    assert "head" not in comp_no_head["zoneScores"]
    assert comp_no_head["personalizedPostureScore"] >= 85.0

    # 3. Excluir las 4 zonas devuelve skipped limpio
    bl_all_excluded = compute_body_baseline(
        _build_reference_frames(hands=True, shoulders=True),
        fps=1.0,
        user_excluded_zones=["head", "shoulders", "torso", "hands"],
    )
    assert bl_all_excluded["status"] == "skipped"
