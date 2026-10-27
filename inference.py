"""
inference.py — loads the frozen model and turns a feature vector into a
prediction. Never retrains anything.
"""
from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd

import schema

DEFAULT_MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

# Fixed confidence rule (documented in the report):
#   top probability >= 0.60 -> "High", >= 0.40 -> "Moderate", otherwise "Low".
HIGH, MODERATE = 0.60, 0.40


class ModelLoadError(RuntimeError):
    """The model file is missing, corrupt, or doesn't match schema.py."""


def load_model(path: str | Path = DEFAULT_MODEL_PATH) -> dict:
    """Load the model bundle. In the app this is wrapped with
    st.cache_resource so it runs once per app lifetime, not per request.
    Raises ModelLoadError (caught by app.py) instead of crashing."""
    path = Path(path)
    if not path.exists():
        raise ModelLoadError(f"Model file not found at {path}")
    try:
        bundle = joblib.load(path)
    except Exception as e:  # unpickling / version problems
        raise ModelLoadError(f"Model file could not be loaded: {e}") from e
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise ModelLoadError("Model file has an unexpected format")
    if bundle.get("feature_order") != schema.FEATURE_ORDER:
        raise ModelLoadError("Model was trained with a different feature schema")
    # The forest was trained with n_jobs=-1. Multi-threaded prediction sums the
    # trees in a varying order, so probabilities can differ in the last decimal
    # between calls. One thread makes predictions bit-for-bit repeatable (and a
    # single-row prediction gains nothing from threads on Streamlit Cloud).
    for cc in getattr(bundle["model"], "calibrated_classifiers_", []):
        est = getattr(cc, "estimator", None)
        if hasattr(est, "named_steps") and "rf" in est.named_steps:
            est.named_steps["rf"].n_jobs = 1
    return bundle


def _frame(feature_vector: list[float]) -> pd.DataFrame:
    if len(feature_vector) != len(schema.FEATURE_ORDER):
        raise ValueError(f"Expected {len(schema.FEATURE_ORDER)} features, "
                         f"got {len(feature_vector)}")
    return pd.DataFrame([feature_vector], columns=schema.FEATURE_ORDER)


def confidence_label(top_probability: float) -> str:
    if top_probability >= HIGH:
        return "High"
    if top_probability >= MODERATE:
        return "Moderate"
    return "Low"


def predict(bundle: dict, feature_vector: list[float]) -> dict:
    """Returns {probabilities: {label: p} in CATEGORY_LABELS order,
    predicted_class: str, confidence: str}."""
    model = bundle["model"]
    proba = model.predict_proba(_frame(feature_vector))[0]
    by_class = dict(zip(model.classes_, proba))
    probs = {c: float(by_class.get(c, 0.0)) for c in schema.CATEGORY_LABELS}
    predicted = max(probs, key=probs.get)
    return {"probabilities": probs, "predicted_class": predicted,
            "confidence": confidence_label(probs[predicted])}
