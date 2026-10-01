"""
explain.py — per-prediction SHAP explanations.

The deployed model is CalibratedClassifierCV(ensemble=False) wrapping one
Pipeline(preprocessing -> RandomForest). SHAP's TreeExplainer runs on that
single forest. Contributions are in the forest's (pre-calibration) probability
units for the predicted class; the sigmoid calibration is monotonic per
class, so the direction of each factor is unchanged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import shap

import schema

_EXPLAINERS: dict[int, tuple] = {}


def _parts(bundle: dict):
    key = id(bundle["model"])
    if key not in _EXPLAINERS:
        pipe = bundle["model"].calibrated_classifiers_[0].estimator
        pre, rf = pipe.named_steps["pre"], pipe.named_steps["rf"]
        names = list(pre.get_feature_names_out())
        owner = []
        for n in names:
            if n in schema.FEATURE_ORDER:
                owner.append(n)
            else:
                owner.append(next(f for f in schema.NOMINAL_FEATURES if n.startswith(f + "_")))
        _EXPLAINERS[key] = (pre, rf, shap.TreeExplainer(rf), owner)
    return _EXPLAINERS[key]


def shap_for_class(bundle: dict, feature_vector: list[float], class_label: str):
    """Returns (per_question_contributions: dict, base_value: float,
    forest_probability: float) for one class, one-hot columns summed back."""
    pre, rf, explainer, owner = _parts(bundle)
    X = pre.transform(pd.DataFrame([feature_vector], columns=schema.FEATURE_ORDER))
    ci = list(rf.classes_).index(class_label)
    sv = np.asarray(explainer.shap_values(X))        # (1, n_cols, n_classes)
    if sv.ndim == 3:
        col_vals = sv[0, :, ci]
    else:                                            # older shap: list per class
        col_vals = np.asarray(explainer.shap_values(X)[ci])[0]
    base = float(np.atleast_1d(explainer.expected_value)[ci])
    per_q = {f: 0.0 for f in schema.FEATURE_ORDER}
    for f, v in zip(owner, col_vals):
        per_q[f] += float(v)
    forest_p = float(rf.predict_proba(X)[0, ci])
    return per_q, base, forest_p


def explain_prediction(bundle: dict, feature_vector: list[float],
                       class_label: str | None = None, top_k: int = 5) -> list[dict]:
    """Returns the top factors, each {feature, feature_name, answer, direction,
    magnitude}, ranked by size, toward the predicted (or given) class."""
    if class_label is None:
        from inference import predict
        class_label = predict(bundle, feature_vector)["predicted_class"]
    per_q, _, _ = shap_for_class(bundle, feature_vector, class_label)
    answers = schema.decode_vector(feature_vector)
    ranked = sorted(per_q.items(), key=lambda kv: abs(kv[1]), reverse=True)
    return [{"feature": f, "feature_name": schema.DISPLAY_NAMES[f],
             "answer": schema.label_for(f, answers[f]),
             "direction": "raises" if v > 0 else "lowers",
             "magnitude": round(abs(v), 4)}
            for f, v in ranked[:top_k] if abs(v) > 1e-9]
