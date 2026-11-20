"""Research-only binary BMI threshold classifier. No synthetic-row inference heuristic.

The provided CSV lacks provenance labels. Rows 0..497 are a *candidate* original
block, not verified original records. The bundled model is explicitly provisional.
"""
from __future__ import annotations
import json
import math
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.model_selection import RepeatedStratifiedKFold, cross_validate
from sklearn.metrics import roc_auc_score, brier_score_loss, balanced_accuracy_score, f1_score

ROOT = Path(__file__).parent
FEATURES = ['Age', 'Gender', 'family_history_with_overweight', 'FAF']
LABELS = ['BMI below 25', 'BMI 25 or above']
DATA = ROOT / 'data' / 'ObesityDataSet_raw_and_data_sinthetic.csv'
MODEL = ROOT / 'models' / 'binary_research_model.pkl'
REPORT = ROOT / 'reports' / 'binary_model_validation.json'


def any_activity(X):
    """Activity enters the model as 'any regular exercise' (1) vs 'none' (0).

    In the real adult respondents the share with BMI >= 25 was 51% for 'I don't exercise' and
    35%, 34% and 36% for the three higher answers: a step, not a gradient. Coding the answer as
    0-3 made the what-if panel show a steady benefit the data do not support. This coding was
    chosen after seeing that pattern, so it is exploratory until confirmed on new data
    (reports/audit/project_audit/a2.py; report Section 4.3.4)."""
    return (np.asarray(X, dtype=float) > 0).astype(float)


def load_candidate_data(path=DATA):
    raw = pd.read_csv(path)
    if len(raw) < 498:
        raise ValueError('Expected original UCI file with at least 498 ordered rows')
    # This is based on visible ordering only. DO NOT claim verified provenance.
    raw = raw.iloc[:498].drop_duplicates().copy()
    raw = raw[(raw.Age >= 20) & (raw.Age <= 61)].copy()
    if raw[FEATURES + ['Height', 'Weight']].isna().any().any():
        raise ValueError('Missing predictor or BMI label data')
    raw['FAF'] = raw['FAF'].round().clip(0, 3).astype(int)
    raw['target'] = (raw.Weight / raw.Height.pow(2) >= 25).astype(int)
    return raw


def pipeline(kind):
    prep = ColumnTransformer([
        ('categories', OneHotEncoder(handle_unknown='ignore'), ['Gender', 'family_history_with_overweight']),
        ('age', StandardScaler(), ['Age']),
        ('active', FunctionTransformer(any_activity, feature_names_out='one-to-one'), ['FAF']),
    ], sparse_threshold=0)
    if kind == 'Logistic Regression':
        model = LogisticRegression(max_iter=2000, random_state=42)
    elif kind == 'Random Forest':
        model = RandomForestClassifier(n_estimators=150, min_samples_leaf=5, random_state=42, n_jobs=1)
    elif kind == 'Gradient Boosting':
        model = HistGradientBoostingClassifier(max_iter=80, min_samples_leaf=15, random_state=42)
    else:
        raise ValueError(kind)
    return Pipeline([('pre', prep), ('classifier', model)])


def train(repeats=5):
    df = load_candidate_data()
    X, y = df[FEATURES], df.target
    cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=repeats, random_state=42)
    scoring = {'roc_auc': 'roc_auc', 'balanced_accuracy': 'balanced_accuracy',
               'macro_f1': 'f1_macro', 'neg_brier': 'neg_brier_score'}
    results = {}
    for kind in ['Logistic Regression', 'Random Forest', 'Gradient Boosting']:
        scores = cross_validate(pipeline(kind), X, y, cv=cv, scoring=scoring, n_jobs=1)
        results[kind] = {metric: {'mean': float(np.mean(scores['test_'+key]) * (-1 if key == 'neg_brier' else 1)),
                                   'sd': float(np.std(scores['test_'+key]))}
                         for metric, key in [('ROC AUC', 'roc_auc'), ('Balanced accuracy', 'balanced_accuracy'),
                                             ('Macro F1', 'macro_f1'), ('Brier score', 'neg_brier')]}
    # Algorithm comparison only. The deployed model is trained by tune_binary_model.py; this
    # function no longer overwrites models/binary_research_model.pkl.
    class_counts = {str(k): int(v) for k, v in y.value_counts().items()}
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps({'warning': 'UNVERIFIED source provenance; research prototype, not validated for deployment',
                                   'n': len(df), 'class_counts': class_counts,
                                   'cv': f'5 folds x {repeats} repeats, same splits per algorithm; no tuning',
                                   'results': results}, indent=2))
    return results


def predict(bundle, age, gender, family_history, activity):
    if isinstance(age, bool) or not isinstance(age, (int, float, np.integer, np.floating)) or not math.isfinite(float(age)) or not (20 <= age <= 61):
        raise ValueError('Research model supports ages 20–61 only')
    if gender not in ('Female', 'Male') or family_history not in ('yes', 'no') or isinstance(activity, bool) or not isinstance(activity, (int, np.integer)) or activity not in (0,1,2,3):
        raise ValueError('Invalid model input')
    x = pd.DataFrame([{'Age': age, 'Gender': gender,
                       'family_history_with_overweight': family_history, 'FAF': activity}])
    classes = list(bundle['model'].classes_)
    if 1 not in classes or 0 not in classes:
        raise ValueError('Model must contain both BMI threshold classes')
    p = float(bundle['model'].predict_proba(x)[0, classes.index(1)])
    if not math.isfinite(p) or not (0 <= p <= 1):
        raise ValueError('Model returned an invalid probability')
    return {'probability_bmi_25_plus': p, 'probability_below_25': 1-p}


def predict_interval(bundle, age, gender, family_history, activity):
    """95% range for the estimate, from bootstrap refits stored in the bundle (None if absent).
    It reflects how much the estimate would move with a different sample of 334 people."""
    boot = bundle.get('bootstrap')
    if not boot:
        return None
    x = pd.DataFrame([{'Age': age, 'Gender': gender,
                       'family_history_with_overweight': family_history, 'FAF': activity}])
    z = np.asarray(bundle['model'].named_steps['pre'].transform(x))[0]
    logits = np.asarray(boot['intercepts']) + np.asarray(boot['coefs']) @ z
    lo, hi = np.percentile(1 / (1 + np.exp(-logits)), [2.5, 97.5])
    return float(lo), float(hi)


if __name__ == '__main__':
    print(json.dumps(train(), indent=2))
