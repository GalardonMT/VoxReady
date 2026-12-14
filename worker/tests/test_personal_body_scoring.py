"""Personal posture replaces absolute posture and unavailable channels carry no grade."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.body_scoring import calculate_personal_scores, personal_expression, weighted_available
from core.report_builder import ReportBuilder, calculate_expression_area_score, compute_turn_vision_metrics, evaluate_metric_bands, sanitize_report_json


def summary(score=80, **extra):
    return {"body_continuity": {"scoringVersion": "continuity-draft-v1", "global": {
        "bodyScore": score, "status": "partial" if score is not None else "unavailable",
        "evaluatedZones": ["head", "shoulders"] if score is not None else [], "excludedZones": ["torso"],
    }, "turns": {"1": {"bodyScore": score, "status": "partial"}}}, **extra}


def test_personal_body_has_no_absolute_angle_or_sway_penalty():
    vision = summary(80, eye_contact_pct=100, hands_visible_pct=50, hands_active_pct=50,
                     shoulder_stability_score=0, body_sway_std=999)
    result = calculate_expression_area_score(vision)
    assert result["score"] == 79
    assert result["status"] == "partial"
    assert result["metrics"]["estabilidad_postural"] == 80
    assert result["metrics"]["balanceo_torso_std"] is None


def test_missing_posture_renormalizes_available_expression_components():
    result = personal_expression(summary(None, eye_contact_pct=100, hands_visible_pct=50, hands_active_pct=50))
    assert result["score"] == pytest.approx(78.57)
    assert result["weights"] == pytest.approx({"eye_contact": 4 / 7, "gesticulation": 3 / 7})
    assert result["metrics"]["estabilidad_postural"] is None


def test_missing_vision_is_not_zero_expression_and_global_reweights_available_areas():
    result = calculate_personal_scores(summary(None), 80, 60, 5,
                                      {"expression": .25, "voice": .25, "coherence": .25, "empathy": .25})
    assert result["expression"] is None and result["empathy"] == 100
    assert result["empathyEvaluation"]["weights"] == {"verbal": 1}
    assert result["global"] == 80
    assert result["areaWeights"] == pytest.approx({"voice": 1 / 3, "coherence": 1 / 3, "empathy": 1 / 3})


def test_detector_absence_overrides_synthetic_zero_summaries_but_observed_zero_is_real():
    assert personal_expression(summary(None, eye_contact_pct=0, hands_visible_pct=0, hands_active_pct=0,
                                       visual_availability={"eye_contact": False, "gesticulation": False}))["score"] is None
    assert personal_expression(summary(None, eye_contact_pct=0))["score"] == 0
    assert weighted_available({"one": None}, {"one": 1})["score"] is None


def test_short_or_unobserved_turns_never_reuse_global_posture_or_estimated_time():
    vision = summary(90, shoulder_stability_score=100)
    vision["body_continuity"]["turns"]["1"]["bodyScore"] = None
    vision["frame_details"] = [{"valid": True, "pose_detected": True, "shoulder_slope": 0}]
    turns = compute_turn_vision_metrics(vision, [{"turn_index": 1, "start_offset_ms": 0, "end_offset_ms": 2000}])
    assert turns[1]["shoulderStabilityScore"] is None
    assert turns[1]["eyeContactPct"] is None and turns[1]["framesAnalyzed"] == 0


def test_personal_bands_do_not_reintroduce_old_posture_or_sway_thresholds():
    bands = evaluate_metric_bands(summary(50, shoulder_stability_score=0, body_sway_std=100))
    assert "vision.posture" not in bands and "vision.sway_tolerance" not in bands


def test_alternative_builder_and_sanitizer_preserve_nulls_without_a_default_posture():
    vision = summary(None)
    report = ReportBuilder.build_consolidated_report('session', 'blob', vision,
        {"metrics": {"score_wpm": 80, "score_fluidez": 80, "score_diccion": 80}},
        {"puntaje_global_100": 60, "reconocimiento_afectados": {"nivel": 5}})
    assert report["puntuacion_global"]["areas"]["expression"] is None
    assert report["metricas_vision"]["posture_stability_score"] is None
    clean = sanitize_report_json('session', consolidated_report=report)
    assert clean["scoreExpresion"] is None
    assert clean["metrics"]["vision"]["shoulderStabilityScore"] is None
    assert clean["metrics"]["vision"]["bodySwayStd"] is None
    assert clean["metrics"]["vision"]["bodyContinuity"]["global"]["bodyScore"] is None
    json.dumps(clean, allow_nan=False)


def test_all_areas_unavailable_stay_null_in_sanitizer():
    scores = calculate_personal_scores(summary(None), None, None, None, {"expression": .25, "voice": .25, "coherence": .25, "empathy": .25})
    assert scores["global"] is None and scores["status"] == "unavailable"
    clean = sanitize_report_json('session', overall_score=None,
        area_scores={"expression": None, "voice": None, "coherence": None, "empathy": None}, vision_metrics=summary(None))
    assert clean["overallScore"] is None and clean["scoreExpresion"] is None


def test_legacy_posture_still_uses_existing_formula():
    result = calculate_expression_area_score({"eye_contact_pct": 100, "shoulder_stability_score": 100,
        "body_sway_std": .05, "hands_visible_pct": 100, "hands_active_pct": 100})
    assert result["score"] == 88
