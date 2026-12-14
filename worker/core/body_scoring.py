"""Nullable personal-body scoring; omitted observations never become zero scores."""

from math import isfinite


def observed_score(value):
    return float(value) if type(value) in (int, float) and isfinite(value) and 0 <= value <= 100 else None


def weighted_available(values, weights):
    available = {key: observed_score(value) for key, value in values.items()}
    usable = {key: float(weights.get(key, 0)) for key, value in available.items()
              if value is not None and type(weights.get(key)) in (int, float)
              and isfinite(weights[key]) and weights[key] > 0}
    total = sum(usable.values())
    normalized = {key: weight / total for key, weight in usable.items()} if total else {}
    return {"score": round(sum(available[key] * weight for key, weight in normalized.items()), 2) if normalized else None,
            "weights": normalized, "status": "unavailable" if not normalized else "valid" if len(normalized) == len(values) else "partial"}


def personal_expression(summary):
    continuity = summary["body_continuity"]
    body = observed_score((continuity.get("global") or {}).get("bodyScore"))
    availability = summary.get("visual_availability", {})
    eye = observed_score(summary.get("eye_contact_pct", summary.get("contacto_visual_porcentaje")))
    hands_visible = observed_score(summary.get("hands_visible_pct"))
    hands_active = observed_score(summary.get("hands_active_pct"))
    if availability.get("eye_contact") is False:
        eye = None
    # Both measures belong to the existing gesticulation definition; no imputation.
    hands = (hands_visible + hands_active) / 2 if hands_visible is not None and hands_active is not None else None
    if availability.get("gesticulation") is False:
        hands = None
    result = weighted_available({"eye_contact": eye, "body": body, "gesticulation": hands},
                                {"eye_contact": .4, "body": .3, "gesticulation": .3})
    if result["status"] == "valid" and (continuity.get("global") or {}).get("status") != "valid":
        result["status"] = "partial"
    return {**result, "metrics": {"contacto_visual_pct": eye, "estabilidad_postural": body,
            "manos_visibles_pct": hands_visible if hands is not None else None,
            "gesticulacion_activa_pct": hands_active if hands is not None else None,
            "balanceo_torso_std": None}, "bodyContinuity": continuity}


def personal_empathy(expression, victim_level):
    verbal = ((float(victim_level) - 1) / 4) * 100 if type(victim_level) in (int, float) and isfinite(victim_level) and 1 <= victim_level <= 5 else None
    return weighted_available({"verbal": verbal, "nonverbal": expression}, {"verbal": .6, "nonverbal": .4})


def calculate_personal_scores(summary, score_verbal, score_estrategico, victim_level, weights):
    expression = personal_expression(summary)
    empathy = personal_empathy(expression["score"], victim_level)
    scores = {"expression": expression["score"], "voice": observed_score(score_verbal),
              "coherence": observed_score(score_estrategico), "empathy": empathy["score"]}
    overall = weighted_available(scores, weights)
    return {**scores, "global": overall["score"], "areaWeights": overall["weights"],
            "expressionEvaluation": expression, "empathyEvaluation": empathy,
            "status": "unavailable" if overall["score"] is None else "partial" if expression["status"] != "valid" or empathy["status"] != "valid" else overall["status"]}
