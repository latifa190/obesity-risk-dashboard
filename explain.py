"""Exact contributions of each model input for the logistic regression (log-odds scale).

Each contribution is coefficient x (this person's value minus the average survey adult's value),
so it says how the answer moves the estimate compared with the average adult. The contributions
plus the average adult's log-odds add up exactly to the model's log-odds. They describe
associations in the survey, not causes. Directions are always relative to BMI >= 25.
"""
import numpy as np
import pandas as pd

import schema


def _grouped(bundle, vector):
    a = dict(zip(schema.FEATURE_ORDER, vector))
    model = bundle['model']; pre = model.named_steps['pre']; lr = model.named_steps['classifier']
    X = pd.DataFrame([{'Age': a['age'], 'Gender': schema.OPTIONS['gender'][int(a['gender'])],
                       'family_history_with_overweight': 'yes' if int(a['family_history']) else 'no',
                       'FAF': int(a['faf'])}])
    z = pre.transform(X)
    z = np.asarray(z.toarray() if hasattr(z, 'toarray') else z)[0]
    centre = np.asarray(bundle.get('transformed_means', np.zeros_like(z)), dtype=float)
    contributions = (z - centre) * lr.coef_[0]
    grouped = {k: 0.0 for k in ('age', 'gender', 'family_history', 'faf')}
    for name, val in zip(pre.get_feature_names_out(), contributions):
        feat = ('gender' if 'Gender' in name else 'family_history' if 'family_history' in name
                else 'age' if 'Age' in name else 'faf')
        grouped[feat] += float(val)
    baseline = float(lr.intercept_[0] + centre @ lr.coef_[0])
    return a, grouped, baseline


def explain_prediction(bundle, vector, class_label=None, top_k=4):
    """Ranked inputs. `direction` is 'raises' or 'lowers' the estimate of BMI >= 25
    (class_label is accepted for compatibility and ignored)."""
    a, grouped, _ = _grouped(bundle, vector)
    ranked = sorted(grouped.items(), key=lambda kv: abs(kv[1]), reverse=True)
    return [{'feature': k, 'feature_name': schema.DISPLAY_NAMES[k], 'answer': schema.label_for(k, a[k]),
             'direction': 'raises' if v > 0 else 'lowers', 'relative_to': 'BMI_25_plus',
             'magnitude': round(abs(v), 4)} for k, v in ranked[:top_k]]


def contributions_and_baseline(bundle, vector):
    """(signed contributions per input, average-adult log-odds); they sum to the model's log-odds."""
    _, grouped, baseline = _grouped(bundle, vector)
    return grouped, baseline
