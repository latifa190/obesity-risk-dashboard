"""
assessment.py — Stages 5–7 and 10 as plain functions (no Streamlit, no
database), so they can be unit-tested and so the what-if path provably
cannot write anything.
"""
from __future__ import annotations

import schema
from explain import explain_prediction
from inference import predict


def build_answers(profile: dict, activity_level: int) -> dict:
    """Stage 5 input: 13 profile answers + 1 resolved activity value."""
    answers = {f: profile.get(f) for f in schema.PROFILE_FEATURES}
    answers[schema.ACTIVITY_FEATURE] = int(activity_level)
    return answers


def missing_profile_fields(profile: dict | None) -> list[str]:
    if not profile:
        return [schema.DISPLAY_NAMES[f] for f in schema.PROFILE_FEATURES] + \
               ["Usual physical activity"]
    probs = schema.validate_answers(profile, schema.PROFILE_FEATURES)
    if profile.get("usual_activity_level") not in schema.OPTIONS["faf"]:
        probs.append("Usual physical activity is missing")
    return probs


def run_assessment(bundle: dict, answers: dict, activity_source: str,
                   activity_days_used: int) -> dict:
    """Stages 5–7. Returns the record that Stage 8 saves (but does not save it)."""
    bools = [f for f in schema.FEATURE_ORDER if isinstance(answers.get(f), bool)]
    if bools:   # True/False would silently become 1/0
        raise ValueError(f"Answers must be numbers, not True/False: {', '.join(bools)}")
    if isinstance(answers.get("age"), bool) or not isinstance(answers.get("age"), (int, float)) \
            or not 20 <= answers["age"] <= 61:
        raise ValueError("This research model supports ages 20–61. Older assessments remain available in History.")
    vector = schema.encode_features(answers)                      # Stage 5
    pred = predict(bundle, vector)                                # Stage 6
    factors = explain_prediction(bundle, vector, pred["predicted_class"])  # Stage 7
    return {
        "activity_level_used": answers[schema.ACTIVITY_FEATURE],
        "activity_source": activity_source,
        "activity_days_used": activity_days_used,
        "predicted_class": pred["predicted_class"],
        "probabilities": pred["probabilities"],
        "confidence_label": pred["confidence"],
        "top_factors": factors,
        "profile_snapshot": {f: answers[f] for f in schema.FEATURE_ORDER},
        "model_version": bundle["version"],
    }


def same_inputs(new: dict, saved: dict | None) -> bool:
    """True when a fresh result was produced from exactly the same inputs and model version as a
    saved one. The questionnaire is final, so pressing the button again without a new exercise
    answer would only add an identical copy to History; the assessment page skips saving it."""
    if not saved:
        return False
    keys = ("model_version", "activity_level_used", "activity_source", "activity_days_used")
    if any(new.get(k) != saved.get(k) for k in keys):
        return False
    a, b = new.get("profile_snapshot") or {}, saved.get("profile_snapshot") or {}
    if set(a) != set(b):
        return False
    try:   # values come back from the database as JSON numbers, e.g. 23 vs 23.0
        return all(float(a[k]) == float(b[k]) for k in a)
    except (TypeError, ValueError):
        return a == b


def simulate(bundle: dict, answers: dict, changes: dict) -> dict:
    """Stage 10 (what-if): re-runs Stages 6–7 on a modified COPY of the
    answers. Takes no store and returns nothing that is persisted."""
    modified = {**answers, **changes}
    vector = schema.encode_features(modified)
    pred = predict(bundle, vector)
    pred["top_factors"] = explain_prediction(bundle, vector, pred["predicted_class"])
    return pred
