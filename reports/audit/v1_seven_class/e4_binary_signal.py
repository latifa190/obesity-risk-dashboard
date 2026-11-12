"""E4 — Is there a demonstrable habit signal in REAL respondents, and what is the most defensible target?

E4.1 Univariate association of each answer with BMI >= 25 in real rows (chi-square, Holm-adjusted)
E4.2 Likelihood-ratio test: does adding the 11 habit answers to age + gender + family history improve an
     (unpenalised) logistic model of BMI >= 25 on real rows?  (in-sample statistical evidence)
E4.3 Out-of-sample: binary BMI>=25 models, real vs decon training, with synthetic rows re-weighted so the
     training class mix matches the real one (prior correction); habits vs demographics, corrected t-tests
"""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from data import load, FEATURES, DEMOGRAPHIC, HABITS
from harness import folds, train_index, ece, corrected_ttest
from sklearn.metrics import roc_auc_score, brier_score_loss
import models as M
import schema

df = load()
real = df[df.likely_real].copy()
real["above"] = (real.band >= 2).astype(int)
df["above"] = (df.band >= 2).astype(int)
out = {}

# E4.1
rows = []
for f in FEATURES:
    x = real[f] if f != "age" else pd.cut(real.age, [0, 19, 22, 26, 100], labels=["<20", "20-22", "23-26", "27+"])
    tab = pd.crosstab(x, real.above)
    tab = tab[tab.sum(1) >= 5]
    chi2, p, dof, _ = stats.chi2_contingency(tab)
    n = tab.values.sum(); v = np.sqrt(chi2 / (n * (min(tab.shape) - 1)))
    share = (tab[1] / tab.sum(1)).round(2).to_dict()
    rows.append(dict(feature=f, chi2=chi2, dof=dof, p=p, cramers_v=v, share_bmi25_by_answer={str(k): v for k, v in share.items()}))
ps = np.array([r["p"] for r in rows]); order = np.argsort(ps); holm = np.empty_like(ps)
running = 0
for rank, i in enumerate(order):
    running = max(running, (len(ps) - rank) * ps[i]); holm[i] = min(1, running)
for r, h in zip(rows, holm):
    r["p_holm"] = float(h)
out["E4.1_univariate"] = rows
print("E4.1 association with BMI>=25 in real rows (n=%d, %.0f%% above):" % (len(real), 100 * real.above.mean()))
for r in sorted(rows, key=lambda r: r["p"]):
    print(f"  {r['feature']:15s} V={r['cramers_v']:.2f} p={r['p']:.1e} holm={r['p_holm']:.3f}  {r['share_bmi25_by_answer']}")

# E4.2 likelihood ratio test (one-hot nominal, others numeric), unpenalised
def design(cols):
    X = real[cols].copy().astype(float)
    for c in cols:
        if c in schema.NOMINAL_FEATURES or c in ("caec", "calc"):
            X = pd.concat([X.drop(columns=c), pd.get_dummies(real[c], prefix=c, drop_first=True).astype(float)], axis=1)
    return X
def deviance(cols):
    X = design(cols); m = LogisticRegression(C=1e6, max_iter=10000).fit(X, real.above)
    return 2 * log_loss(real.above, m.predict_proba(X)[:, 1], normalize=False), X.shape[1]
d0, k0 = deviance(DEMOGRAPHIC); d1, k1 = deviance(FEATURES)
lr_stat = d0 - d1; p_lr = stats.chi2.sf(lr_stat, k1 - k0)
out["E4.2_lrt"] = dict(stat=lr_stat, df=k1 - k0, p=p_lr)
print(f"E4.2 LR test habits beyond demographics: chi2={lr_stat:.1f}, df={k1-k0}, p={p_lr:.2e}")
for grp, cols in {"eating": ["favc", "fcvc", "ncp", "caec", "ch2o"], "activity/screen/transport": ["faf", "tue", "mtrans"],
                  "smoke/scc/alcohol": ["smoke", "scc", "calc"]}.items():
    dg, kg = deviance(DEMOGRAPHIC + cols)
    out.setdefault("E4.2_groups", {})[grp] = dict(stat=d0 - dg, df=kg - k0, p=float(stats.chi2.sf(d0 - dg, kg - k0)))
    print(f"   + {grp:28s} chi2={d0-dg:.1f} df={kg-k0} p={stats.chi2.sf(d0-dg, kg-k0):.2e}")

# E4.3 binary models out of sample
p_real = real.above.mean()
def run_bin(make, mode, feats, reweight=False, name=""):
    per, oof = [], {}
    for r, f, te in folds(df):
        tr = train_index(df, te, mode)
        d = df.iloc[tr]; y = d.above.values
        w = np.ones(len(d))
        if reweight:  # match the real class mix: weight classes so weighted prevalence == real prevalence
            p_tr = y.mean()
            w = np.where(y == 1, p_real / p_tr, (1 - p_real) / (1 - p_tr))
        m = make()
        try:
            m.fit(d[feats], y, **({f"{m.steps[-1][0]}__sample_weight": w} if hasattr(m, "steps") else {"sample_weight": w}))
        except TypeError:
            m.fit(d[feats], y)
        p = m.predict_proba(df.iloc[te][feats])[:, 1]
        yt = df.above.values[te]
        per.append(dict(auc=roc_auc_score(yt, p), brier=brier_score_loss(yt, p), log_loss=log_loss(yt, p, labels=[0, 1])))
        oof.setdefault(r, np.full(len(df), np.nan))[te] = p
    sel = df.likely_real.values; y = df.above.values[sel]
    pooled = []
    for r, p in oof.items():
        pp = p[sel]
        pooled.append(dict(auc=roc_auc_score(y, pp), brier=brier_score_loss(y, pp), log_loss=log_loss(y, pp),
                           ece=ece(np.maximum(pp, 1 - pp), (pp >= 0.5) == y), mean_pred=float(pp.mean()),
                           sens50=float((pp[y == 1] >= 0.5).mean()), spec50=float((pp[y == 0] < 0.5).mean())))
    s = {k: float(np.mean([x[k] for x in pooled])) for k in pooled[0]}
    print(f"  {name:48s} AUC={s['auc']:.3f} Brier={s['brier']:.3f} logloss={s['log_loss']:.3f} ECE={s['ece']:.3f} "
          f"mean p={s['mean_pred']:.2f} (real {p_real:.2f})", flush=True)
    return dict(name=name, per_fold=per, summary=s, oof=oof)

lr = lambda C=0.1, feats=FEATURES: (lambda: M.logreg(feats, C=C, balanced=False))
CANDS = [
    ("baseline: prevalence only", M.majority, "real", ["age"], False),
    ("demographics LR", lr(1.0, DEMOGRAPHIC), "real", DEMOGRAPHIC, False),
    ("all 14 LR C=1", lr(1.0), "real", FEATURES, False),
    ("all 14 LR C=0.1", lr(0.1), "real", FEATURES, False),
    ("all 14 LR C=0.03", lr(0.03), "real", FEATURES, False),
    ("all 14 L1-LR C=0.1", lambda: M.Pipeline([("pre", M._pre(FEATURES, True)), ("m", LogisticRegression(penalty="l1", C=0.1, solver="liblinear"))]), "real", FEATURES, False),
    ("RF (leaf 5) real", lambda: M.rf_v12(calibrate=False, min_samples_leaf=5, class_weight=None), "real", FEATURES, False),
    ("HGB real", lambda: M.hgb(depth=2, leaf=20, iters=100), "real", FEATURES, False),
    ("demographics LR, decon+reweight", lr(1.0, DEMOGRAPHIC), "decon", DEMOGRAPHIC, True),
    ("all 14 LR C=0.1, decon", lr(0.1), "decon", FEATURES, False),
    ("all 14 LR C=0.1, decon+reweight", lr(0.1), "decon", FEATURES, True),
    ("RF v1.2 settings, decon", lambda: M.rf_v12(calibrate=False, class_weight=None), "decon", FEATURES, False),
    ("RF v1.2 settings, decon+reweight", lambda: M.rf_v12(calibrate=False, class_weight=None), "decon", FEATURES, True),
    ("RF v1.2 settings, contaminated (as project)", lambda: M.rf_v12(calibrate=False, class_weight=None), "all", FEATURES, True),
]
res = {}
print("E4.3 binary BMI>=25, real test folds:")
for name, make, mode, feats, rw in CANDS:
    res[name] = run_bin(make, mode, feats, rw, name)
n_test = int(len(real) / 5); n_train = len(real) - n_test
tests = []
for a, b in [("demographics LR", "all 14 LR C=0.1"), ("demographics LR", "all 14 LR C=0.03"),
             ("demographics LR", "all 14 L1-LR C=0.1"), ("demographics LR", "RF v1.2 settings, decon+reweight"),
             ("demographics LR, decon+reweight", "all 14 LR C=0.1, decon+reweight"),
             ("demographics LR", "HGB real"), ("baseline: prevalence only", "demographics LR"),
             ("RF v1.2 settings, decon+reweight", "RF v1.2 settings, contaminated (as project)")]:
    for key in ("auc", "brier"):
        d, p = corrected_ttest(res[a], res[b], key, n_train, n_test)
        tests.append(dict(a=a, b=b, key=key, diff=d, p=p))
        print(f"  {b} minus {a}: {key} {d:+.3f} (corrected p={p:.3f})")
out["E4.3"] = {k: {kk: vv for kk, vv in v.items() if kk != "oof"} for k, v in res.items()}
out["E4.3_tests"] = tests
json.dump(out, open(str(RESULTS / "e4.json"), "w"), indent=1, default=float)
