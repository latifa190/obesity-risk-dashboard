"""E5 — Thorough validation of the defensible candidate: logistic regression for BMI >= 25 trained on real rows.

10x5 repeated CV on real rows; bootstrap CIs; calibration table; subgroups (adults, gender, age);
coefficient stability (bootstrap sign agreement); robustness to one-step answer changes; C selection by inner CV.
"""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss, log_loss
from sklearn.model_selection import StratifiedKFold, GridSearchCV
from data import load, FEATURES, DEMOGRAPHIC
from harness import ece
import models as M
import schema

df = load()
real = df[df.likely_real].reset_index(drop=True)
y = (real.band >= 2).astype(int).values
out = {}
CANDS = {"demographics": DEMOGRAPHIC, "all 14": FEATURES,
         "demographics + eating + activity": DEMOGRAPHIC + ["favc", "fcvc", "ncp", "caec", "ch2o", "faf", "tue", "mtrans"]}


def make(feats, C):
    return M.logreg(feats, C=C, balanced=False)


# nested CV: choose C inside each training fold
oof = {name: np.zeros((10, len(real))) for name in CANDS}
chosen = {name: [] for name in CANDS}
for rep in range(10):
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=100 + rep).split(real, y):
        for name, feats in CANDS.items():
            gs = GridSearchCV(make(feats, 1.0), {"m__C": [0.01, 0.03, 0.1, 0.3, 1.0]}, scoring="neg_log_loss",
                              cv=StratifiedKFold(5, shuffle=True, random_state=rep)).fit(real.iloc[tr][feats], y[tr])
            chosen[name].append(gs.best_params_["m__C"])
            oof[name][rep, te] = gs.predict_proba(real.iloc[te][feats])[:, 1]

rng = np.random.default_rng(0)
summ = {}
for name in CANDS:
    P = oof[name]
    aucs = [roc_auc_score(y, P[r]) for r in range(10)]
    pm = P.mean(0)
    boot = []
    for _ in range(2000):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            boot.append(roc_auc_score(y[i], pm[i]))
    summ[name] = dict(auc=float(np.mean(aucs)), auc_sd_repeats=float(np.std(aucs)),
                      auc_ci95=[float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
                      brier=float(np.mean([brier_score_loss(y, P[r]) for r in range(10)])),
                      log_loss=float(np.mean([log_loss(y, P[r]) for r in range(10)])),
                      ece=float(np.mean([ece(np.maximum(P[r], 1 - P[r]), (P[r] >= .5) == y) for r in range(10)])),
                      C_chosen=pd.Series(chosen[name]).value_counts().to_dict())
    print(f"{name:36s} AUC={summ[name]['auc']:.3f} (95% CI {summ[name]['auc_ci95'][0]:.3f}-{summ[name]['auc_ci95'][1]:.3f})  "
          f"Brier={summ[name]['brier']:.3f}  ECE={summ[name]['ece']:.3f}  C={summ[name]['C_chosen']}")
# paired bootstrap of AUC difference (all 14 - demographics), on repeat-averaged OOF
d = []
for _ in range(2000):
    i = rng.integers(0, len(y), len(y))
    d.append(roc_auc_score(y[i], oof["all 14"].mean(0)[i]) - roc_auc_score(y[i], oof["demographics"].mean(0)[i]))
summ["diff_all14_minus_demographics"] = dict(mean=float(np.mean(d)), ci95=[float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))],
                                             share_positive=float(np.mean(np.array(d) > 0)))
print("AUC(all 14) - AUC(demographics):", summ["diff_all14_minus_demographics"])
out["cv"] = summ

# calibration table and subgroups for 'all 14'
pm = oof["all 14"].mean(0)
cal = []
for lo, hi in [(0, .2), (.2, .35), (.35, .5), (.5, .65), (.65, 1)]:
    m = (pm >= lo) & (pm < hi)
    if m.sum():
        cal.append(dict(range=f"{lo:.2f}-{hi:.2f}", n=int(m.sum()), mean_pred=float(pm[m].mean()), observed=float(y[m].mean())))
out["calibration_all14"] = cal
print("calibration:", [(c["range"], c["n"], round(c["mean_pred"], 2), round(c["observed"], 2)) for c in cal])
groups = {"adults 20+": real.age >= 20, "under 20": real.age < 20, "female": real.gender == 0, "male": real.gender == 1,
          "age 26+": real.age >= 26}
sub = {}
for g, m in groups.items():
    m = m.values
    sub[g] = dict(n=int(m.sum()), prevalence=float(y[m].mean()), auc_all14=float(roc_auc_score(y[m], pm[m])),
                  auc_demographics=float(roc_auc_score(y[m], oof["demographics"].mean(0)[m])),
                  mean_pred=float(pm[m].mean()))
    print(f"  {g:12s} n={sub[g]['n']:3d} prev={sub[g]['prevalence']:.2f} AUC all14={sub[g]['auc_all14']:.3f} demog={sub[g]['auc_demographics']:.3f} mean pred={sub[g]['mean_pred']:.2f}")
out["subgroups"] = sub

# coefficient stability: bootstrap refits at C=0.1, sign agreement per feature (standardised / one-hot)
names, coefs = None, []
for b in range(500):
    i = rng.integers(0, len(y), len(y))
    m = make(FEATURES, 0.1).fit(real.iloc[i][FEATURES], y[i])
    names = list(m.named_steps["pre"].get_feature_names_out()); coefs.append(m.named_steps["m"].coef_[0])
coefs = np.array(coefs)
stab = {n: dict(mean=float(coefs[:, j].mean()), sign_agreement=float(max((coefs[:, j] > 0).mean(), (coefs[:, j] < 0).mean())),
                ci95=[float(np.percentile(coefs[:, j], 2.5)), float(np.percentile(coefs[:, j], 97.5))]) for j, n in enumerate(names)}
out["coefficients_bootstrap_C0.1"] = stab
print("coefficients (standardised; + raises chance of BMI>=25):")
for n, v in sorted(stab.items(), key=lambda kv: -abs(kv[1]["mean"])):
    flag = "" if v["ci95"][0] > 0 or v["ci95"][1] < 0 else "  (CI includes 0)"
    print(f"  {n:16s} {v['mean']:+.3f}  CI [{v['ci95'][0]:+.2f}, {v['ci95'][1]:+.2f}]  sign agree {v['sign_agreement']:.0%}{flag}")

# robustness: one-step answer change on real adults with the final C=0.1 model fit on all real rows
final = make(FEATURES, 0.1).fit(real[FEATURES], y)
ra = real[real.age >= 20]; p0 = final.predict_proba(ra[FEATURES])[:, 1]
rob = {}
for f in FEATURES:
    opts = sorted(schema.OPTIONS[f]) if f != "age" else None
    deltas = []
    for s in (+1, -1):
        X = ra[FEATURES].copy()
        X[f] = (X[f] + 2 * s).clip(schema.AGE_MIN, schema.AGE_MAX) if f == "age" else (X[f] + s).clip(opts[0], opts[-1])
        deltas.append(np.abs(final.predict_proba(X)[:, 1] - p0))
    rob[f] = dict(mean_abs_change=float(np.mean(deltas)), max_abs_change=float(np.max(deltas)))
out["one_step_change_prob"] = rob
print("one-step change -> mean |change in probability|:", {f: round(v["mean_abs_change"], 3) for f, v in sorted(rob.items(), key=lambda kv: -kv[1]["mean_abs_change"])})
json.dump(out, open(str(RESULTS / "e5.json"), "w"), indent=1, default=float)
