"""E9 — Member 1's tuned binary model vs alternatives, identical 10x5 folds on the same 334 adults.

Usage: python e9_tuning.py <project_root>
"""
import json, math, sys, warnings
from pathlib import Path
import numpy as np
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss, log_loss, balanced_accuracy_score
from sklearn.model_selection import GridSearchCV, RepeatedStratifiedKFold, StratifiedKFold
warnings.filterwarnings("ignore")
ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
import binary_model as B
import tune_binary_model as TB

df = B.load_candidate_data(); X, y = df[B.FEATURES], df["target"].to_numpy()
prev = y.mean()
DEMO = ["Age", "Gender", "family_history_with_overweight"]


def demo_pipe():
    from sklearn.compose import ColumnTransformer
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from sklearn.pipeline import Pipeline
    pre = ColumnTransformer([("c", OneHotEncoder(handle_unknown="ignore"), ["Gender", "family_history_with_overweight"]),
                             ("n", StandardScaler(), ["Age"])], sparse_threshold=0)
    return Pipeline([("pre", pre), ("classifier", LogisticRegression(max_iter=2000))])


GRID_NOWEIGHT = [dict(g, classifier__class_weight=[None]) for g in TB.GRID]
GRID_C_LOGLOSS = {"classifier__C": [0.01, 0.03, 0.1, 0.3, 1, 3]}
METHODS = {
    "A untuned LR (previous model)": lambda tr, s: B.pipeline("Logistic Regression").fit(X.iloc[tr], y[tr]),
    "B member tuned (AUC, incl. balanced)": lambda tr, s: GridSearchCV(B.pipeline("Logistic Regression"), TB.GRID, scoring="roc_auc",
                                                    cv=StratifiedKFold(3, shuffle=True, random_state=s)).fit(X.iloc[tr], y[tr]),
    "C member grid, no class weight": lambda tr, s: GridSearchCV(B.pipeline("Logistic Regression"), GRID_NOWEIGHT, scoring="roc_auc",
                                              cv=StratifiedKFold(3, shuffle=True, random_state=s)).fit(X.iloc[tr], y[tr]),
    "D C tuned on log loss, no weight": lambda tr, s: GridSearchCV(B.pipeline("Logistic Regression"), GRID_C_LOGLOSS, scoring="neg_log_loss",
                                                cv=StratifiedKFold(5, shuffle=True, random_state=s)).fit(X.iloc[tr], y[tr]),
    "E demographics only (3 inputs)": lambda tr, s: demo_pipe().fit(df.iloc[tr][DEMO], y[tr]),
    "F prevalence only": None,
}


def cal_slope_intercept(p, yy):
    lp = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
    m = LogisticRegression(C=1e6).fit(lp.reshape(-1, 1), yy)
    slope = float(m.coef_[0][0])
    # calibration-in-the-large: intercept with slope fixed at 1 (offset); approximate by mean logit difference
    obs = np.log(yy.mean() / (1 - yy.mean())); pred = np.log(p.mean() / (1 - p.mean()))
    return slope, float(obs - pred)


def ece(p, yy, bins=10):
    edges = np.quantile(p, np.linspace(0, 1, bins + 1)); e = 0
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, bins - 1)
    for b in range(bins):
        m = idx == b
        if m.any(): e += m.mean() * abs(yy[m].mean() - p[m].mean())
    return float(e)


cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=7)
splits = list(cv.split(X, y))
oof = {k: np.zeros((10, len(y))) for k in METHODS}
fold_scores = {k: [] for k in METHODS}
chosen = {k: [] for k in METHODS}
for i, (tr, te) in enumerate(splits):
    r = i // 5
    for name, f in METHODS.items():
        if f is None:
            p = np.full(len(te), y[tr].mean())
        else:
            m = f(tr, i)
            if hasattr(m, "best_params_"): chosen[name].append(json.dumps(m.best_params_, sort_keys=True))
            Xt = df.iloc[te][DEMO] if name.startswith("E") else X.iloc[te]
            p = m.predict_proba(Xt)[:, 1]
        oof[name][r, te] = p
        fold_scores[name].append(dict(auc=roc_auc_score(y[te], p) if f else 0.5, brier=brier_score_loss(y[te], p),
                                      log_loss=log_loss(y[te], p, labels=[0, 1])))

out = {"n": int(len(y)), "prevalence": float(prev), "methods": {}}
for name in METHODS:
    P = oof[name]; rows = []
    for r in range(10):
        p = P[r]; slope, citl = cal_slope_intercept(p, y)
        pred = (p >= 0.5).astype(int)
        rows.append(dict(auc=roc_auc_score(y, p) if METHODS[name] else 0.5, brier=brier_score_loss(y, p), log_loss=log_loss(y, p),
                         ece=ece(p, y), cal_slope=slope, cal_in_large=citl, mean_pred=float(p.mean()),
                         bal_acc=balanced_accuracy_score(y, pred), sens=float(pred[y == 1].mean()), spec=float(1 - pred[y == 0].mean()),
                         acc=float((pred == y).mean())))
    s = {k: float(np.mean([x[k] for x in rows])) for k in rows[0]}
    s["auc_sd_repeats"] = float(np.std([x["auc"] for x in rows]))
    if chosen[name]:
        from collections import Counter
        c = Counter(chosen[name]); s["distinct_param_sets"] = len(c); s["most_common"] = c.most_common(2)
    out["methods"][name] = s
    print(f"{name:40s} AUC={s['auc']:.3f}±{s['auc_sd_repeats']:.3f} Brier={s['brier']:.4f} LL={s['log_loss']:.4f} ECE={s['ece']:.3f} "
          f"slope={s['cal_slope']:.2f} mean_p={s['mean_pred']:.2f} (prev {prev:.2f}) balAcc={s['bal_acc']:.3f} sens={s['sens']:.2f} spec={s['spec']:.2f}"
          + (f" params:{s['distinct_param_sets']} sets" if 'distinct_param_sets' in s else ""), flush=True)

# corrected paired t-tests vs A
tests = []
base = fold_scores["A untuned LR (previous model)"]
J = len(base)
for name in METHODS:
    for key in ("auc", "brier", "log_loss"):
        d = np.array([b[key] for b in fold_scores[name]]) - np.array([a[key] for a in base])
        if d.var() == 0: continue
        t = d.mean() / math.sqrt((1 / J + 0.25) * d.var(ddof=1)); p = 2 * stats.t.sf(abs(t), J - 1)
        tests.append(dict(model=name, key=key, diff_vs_A=float(d.mean()), p=float(p)))
        if name.startswith(("B", "C", "D", "E")):
            print(f"  {name[:34]:34s} {key:8s} vs A: {d.mean():+.4f} (corrected p={p:.3f})")
out["tests_vs_A"] = tests

# shipped model: what does it display for typical people vs the untuned / calibrated ones?
import joblib
shipped = joblib.load(ROOT / "models" / "binary_research_model.pkl")["model"]
p_ship = shipped.predict_proba(X)[:, 1]
out["shipped_model"] = dict(params=str(shipped.named_steps["classifier"].get_params()), mean_pred_on_training=float(p_ship.mean()),
                            share_shown_as_25plus=float((p_ship >= 0.5).mean()), actual_prevalence=float(prev))
print("shipped model: mean predicted", round(p_ship.mean(), 3), "vs actual", round(prev, 3), "| share labelled BMI 25+:", round((p_ship >= .5).mean(), 2))
json.dump(out, open("/home/claude/audit/results/e9.json", "w"), indent=1, default=str)
