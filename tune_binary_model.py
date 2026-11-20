"""Leakage-safe, calibration-safe tuning of the binary BMI >= 25 logistic regression.

Run: python tune_binary_model.py      (about 1 minute)

Why this design (see report Section 6.3.2 and reports/audit/tuning_review/):
  * The dashboard SHOWS the predicted probability ("about N in 10"), so the model is tuned on
    log loss, which rewards correct probabilities. Tuning on ROC-AUC ignores calibration.
  * No class weighting. "balanced" weights shift every probability towards 50% (the earlier
    tuned model averaged 0.49 against a true rate of 0.41), overstating risk for users.
  * Only the regularisation strength C is tuned. With four inputs, wider grids (L1/L2, solvers,
    large C) gave no better ranking and picked different settings in almost every fold.
  * Outer 5-fold x 10 repeats, inner 5-fold; the untuned model and an age/gender/family-history
    model are evaluated on the SAME outer folds so differences are paired and testable.

Source provenance is NOT formally verified. The first 498 rows are the dataset's ordered
candidate original block (every answer a whole number; synthetic, fractional rows start at 499).
"""
from __future__ import annotations

import json
import math
from collections import Counter

import joblib
import numpy as np
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, brier_score_loss, confusion_matrix,
                             f1_score, log_loss, roc_auc_score)
from sklearn.model_selection import GridSearchCV, RepeatedStratifiedKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from binary_model import FEATURES, MODEL, ROOT, load_candidate_data, pipeline

BOOTSTRAPS = 500

REPORT = ROOT / 'reports' / 'binary_tuned_nested_cv.json'
GRID = {'classifier__C': [0.01, 0.03, 0.1, 0.3, 1.0, 3.0]}
SCORING = 'neg_log_loss'
DEMOGRAPHIC = ['Age', 'Gender', 'family_history_with_overweight']
OUTER_SPLITS, OUTER_REPEATS, INNER_SPLITS = 5, 10, 5
SEED = 42


def demographic_pipeline():
    pre = ColumnTransformer([('categories', OneHotEncoder(handle_unknown='ignore'), ['Gender', 'family_history_with_overweight']),
                             ('numeric', StandardScaler(), ['Age'])], sparse_threshold=0)
    return Pipeline([('pre', pre), ('classifier', LogisticRegression(max_iter=2000, random_state=SEED))])


def four_level_pipeline():
    """The previous coding (activity as 0-3, linear), kept only as a comparator."""
    pre = ColumnTransformer([('categories', OneHotEncoder(handle_unknown='ignore'), ['Gender', 'family_history_with_overweight']),
                             ('numeric', StandardScaler(), ['Age', 'FAF'])], sparse_threshold=0)
    return Pipeline([('pre', pre), ('classifier', LogisticRegression(max_iter=2000, random_state=SEED))])


def search(seed):
    return GridSearchCV(pipeline('Logistic Regression'), GRID, scoring=SCORING,
                        cv=StratifiedKFold(n_splits=INNER_SPLITS, shuffle=True, random_state=seed), refit=True, n_jobs=1)


def calibration(prob, truth):
    """Calibration slope (ideal 1) and calibration-in-the-large (mean predicted minus observed, ideal 0)."""
    p = np.clip(prob, 1e-6, 1 - 1e-6)
    lp = np.log(p / (1 - p)).reshape(-1, 1)
    slope = float(LogisticRegression(C=1e6, max_iter=1000).fit(lp, truth).coef_[0][0])
    return slope, float(prob.mean() - truth.mean())


def corrected_t(d, test_share=1 / OUTER_SPLITS):
    """Nadeau & Bengio (2003) corrected resampled t-test for repeated k-fold differences."""
    d = np.asarray(d); J = len(d)
    if d.var() == 0:
        return 1.0
    t = d.mean() / math.sqrt((1 / J + test_share / (1 - test_share)) * d.var(ddof=1))
    return float(2 * stats.t.sf(abs(t), J - 1))


def _age_scale(m):
    sc = m.named_steps['pre'].named_transformers_['age']
    return float(sc.mean_[0]), float(sc.scale_[0])


def _coefs_for_deployed_transform(m_b, deployed):
    """A resampled model's coefficients on the deployed model's transformed columns
    (the two differ only in how age is standardised)."""
    names = list(m_b.named_steps['pre'].get_feature_names_out())
    coef = m_b.named_steps['classifier'].coef_[0].copy()
    (_, s_b), (_, s_d) = _age_scale(m_b), _age_scale(deployed)
    coef[names.index('age__Age')] *= s_d / s_b
    return coef.tolist()


def _intercept_for_deployed_transform(m_b, deployed):
    names = list(m_b.named_steps['pre'].get_feature_names_out())
    c_age = m_b.named_steps['classifier'].coef_[0][names.index('age__Age')]
    (mu_b, s_b), (mu_d, _) = _age_scale(m_b), _age_scale(deployed)
    return float(m_b.named_steps['classifier'].intercept_[0] + c_age * (mu_d - mu_b) / s_b)


def evaluate_and_train():
    df = load_candidate_data()
    X, y = df[FEATURES], df['target'].to_numpy()
    outer = RepeatedStratifiedKFold(n_splits=OUTER_SPLITS, n_repeats=OUTER_REPEATS, random_state=SEED)
    per_fold = {'tuned': [], 'untuned': [], 'demographics_only': [], 'four_level_activity': []}
    oof = np.zeros((OUTER_REPEATS, len(y)))
    confusion = np.zeros((2, 2), dtype=int)
    selections = []
    for i, (tr, te) in enumerate(outer.split(X, y)):
        s = search(100 + i).fit(X.iloc[tr], y[tr])
        selections.append(s.best_params_['classifier__C'])
        probs = {'tuned': s.predict_proba(X.iloc[te])[:, 1],
                 'untuned': pipeline('Logistic Regression').fit(X.iloc[tr], y[tr]).predict_proba(X.iloc[te])[:, 1],
                 'demographics_only': demographic_pipeline().fit(df.iloc[tr][DEMOGRAPHIC], y[tr]).predict_proba(df.iloc[te][DEMOGRAPHIC])[:, 1],
                 'four_level_activity': four_level_pipeline().fit(X.iloc[tr], y[tr]).predict_proba(X.iloc[te])[:, 1]}
        truth = y[te]
        for name, prob in probs.items():
            pred = (prob >= 0.5).astype(int)
            per_fold[name].append({'roc_auc': roc_auc_score(truth, prob), 'brier_score': brier_score_loss(truth, prob),
                                   'log_loss': log_loss(truth, prob, labels=[0, 1]), 'accuracy': accuracy_score(truth, pred),
                                   'balanced_accuracy': balanced_accuracy_score(truth, pred),
                                   'macro_f1': f1_score(truth, pred, average='macro')})
        oof[i // OUTER_SPLITS, te] = probs['tuned']
        confusion += confusion_matrix(truth, (probs['tuned'] >= 0.5).astype(int), labels=[0, 1])

    summary = lambda rows: {k: {'mean': float(np.mean([r[k] for r in rows])), 'sd': float(np.std([r[k] for r in rows]))}
                            for k in rows[0]}
    slopes, citl = zip(*(calibration(oof[r], y) for r in range(OUTER_REPEATS)))
    pooled_auc = [roc_auc_score(y, oof[r]) for r in range(OUTER_REPEATS)]
    rng = np.random.default_rng(SEED); pm = oof.mean(0); boot = []
    for _ in range(2000):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() != y[idx].max():
            boot.append(roc_auc_score(y[idx], pm[idx]))
    bins = []
    for lo, hi in [(0, .2), (.2, .35), (.35, .5), (.5, .65), (.65, 1.01)]:
        m = (pm >= lo) & (pm < hi)
        if m.any():
            bins.append({'range': f'{lo:.2f}-{min(hi, 1):.2f}', 'n': int(m.sum()),
                         'mean_predicted': float(pm[m].mean()), 'observed': float(y[m].mean())})
    comparisons = {}
    for ref in ('untuned', 'demographics_only', 'four_level_activity'):
        for k in ('roc_auc', 'brier_score', 'log_loss'):
            d = [a[k] - b[k] for a, b in zip(per_fold['tuned'], per_fold[ref])]
            comparisons[f'tuned_minus_{ref}_{k}'] = {'mean_difference': float(np.mean(d)), 'corrected_p': corrected_t(d)}

    final = search(SEED).fit(X, y)
    model = final.best_estimator_
    p_train = model.predict_proba(X)[:, 1]
    # Bootstrap refits at the chosen C, re-expressed on the deployed transform, so the app can
    # show each user a range and not just a point estimate.
    rng_b = np.random.default_rng(SEED); b_int, b_coef = [], []
    while len(b_int) < BOOTSTRAPS:
        idx = rng_b.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        m_b = pipeline('Logistic Regression').set_params(**final.best_params_).fit(X.iloc[idx], y[idx])
        b_coef.append(_coefs_for_deployed_transform(m_b, model))
        b_int.append(_intercept_for_deployed_transform(m_b, model))
    rate_by_answer = {int(k): float(v) for k, v in df.groupby('FAF')['target'].mean().items()}
    bundle = {'model': model, 'features': FEATURES, 'version': 'binary-research-3',
              'bootstrap': {'intercepts': b_int, 'coefs': b_coef, 'n': BOOTSTRAPS},
              'transformed_means': np.asarray(model.named_steps['pre'].transform(X)).mean(axis=0).tolist(),
              'activity_coding': 'any regular exercise (answers 1-3) vs none (answer 0); exploratory',
              'provenance_verified': False, 'sample_size': len(df),
              'description': 'Candidate original block (rows 1-498, whole-number answers), adults 20-61',
              'class_balance': {str(k): int(v) for k, v in df['target'].value_counts().items()},
              'base_rate': float(y.mean()),
              'tuning': {'method': 'GridSearchCV', 'scoring': SCORING, 'best_params': final.best_params_,
                         'class_weight': None}}
    report = {
        'warning': 'UNVERIFIED provenance: first 498 rows assumed candidate original block (all answers whole numbers; '
                   'synthetic fractional rows start at row 499); research prototype only, not clinically validated',
        'sample_size': int(len(df)), 'class_counts': bundle['class_balance'], 'base_rate': bundle['base_rate'],
        'features': FEATURES, 'feature_selection': 'Four pre-specified features; NOT CV-selected',
        'activity_coding': {'coding': 'any regular exercise (answers 1-3) vs none (answer 0)',
                            'status': 'exploratory: chosen after inspecting the pattern below; needs confirmation on new data',
                            'observed_bmi25_rate_by_answer': rate_by_answer},
        'four_level_activity_outer_fold_metrics': summary(per_fold['four_level_activity']),
        'validation': f'Nested repeated stratified CV: outer {OUTER_SPLITS} folds x {OUTER_REPEATS} repeats; '
                      f'inner {INNER_SPLITS}-fold GridSearchCV on {SCORING}; untuned and demographics-only models on the same folds',
        'tuning_grid': GRID, 'class_weight': None,
        'outer_fold_metrics': summary(per_fold['tuned']),
        'untuned_outer_fold_metrics': summary(per_fold['untuned']),
        'demographics_only_outer_fold_metrics': summary(per_fold['demographics_only']),
        'paired_comparisons': comparisons,
        'pooled_roc_auc': {'mean': float(np.mean(pooled_auc)), 'bootstrap_95ci': [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]},
        'calibration': {'slope_mean': float(np.mean(slopes)), 'mean_predicted_minus_observed': float(np.mean(citl)),
                        'bins': bins},
        'aggregate_out_of_fold_confusion_matrix': {
            'labels': ['BMI_below_25', 'BMI_25_plus'], 'matrix': confusion.tolist(), 'threshold': 0.5,
            'note': f'Counts aggregate across outer folds and {OUTER_REPEATS} repeats; each person appears once per repeat. '
                    'At a 0.5 threshold the model misses most people with BMI >= 25, so the app shows the probability, not a yes/no label.'},
        'final_best_params': final.best_params_, 'final_inner_cv_best_log_loss': float(-final.best_score_),
        'final_mean_predicted_on_training': float(p_train.mean()),
        'outer_selected_C_frequencies': {str(k): v for k, v in sorted(Counter(selections).items())},
        'limitations': ['Provenance of first 498 records not formally verified', 'No independent external or UAE test dataset',
                        'Only four pre-specified predictors; accuracy comes mostly from age, gender and family history',
                        'Associations from a cross-sectional survey; activity effects are not causal',
                        'Not clinically validated risk']
    }
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding='utf-8')
    MODEL.parent.mkdir(exist_ok=True)
    joblib.dump(bundle, MODEL)
    return report


if __name__ == '__main__':
    r = evaluate_and_train()
    m = r['outer_fold_metrics']
    print(f"Tuned (log loss, no class weight): AUC {m['roc_auc']['mean']:.3f}, Brier {m['brier_score']['mean']:.4f}, "
          f"log loss {m['log_loss']['mean']:.4f}")
    print(f"Untuned: AUC {r['untuned_outer_fold_metrics']['roc_auc']['mean']:.3f}; "
          f"demographics only: AUC {r['demographics_only_outer_fold_metrics']['roc_auc']['mean']:.3f}")
    print(f"Pooled AUC {r['pooled_roc_auc']['mean']:.3f} (95% CI {r['pooled_roc_auc']['bootstrap_95ci'][0]:.3f}-"
          f"{r['pooled_roc_auc']['bootstrap_95ci'][1]:.3f}); calibration slope {r['calibration']['slope_mean']:.2f}; "
          f"mean predicted - observed {r['calibration']['mean_predicted_minus_observed']:+.3f}")
    print('Paired comparisons:', json.dumps(r['paired_comparisons'], indent=1))
    print('Final C:', r['final_best_params'], '| selected C across outer folds:', r['outer_selected_C_frequencies'])
