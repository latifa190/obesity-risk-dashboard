import sys, warnings, json, math
import numpy as np, pandas as pd
from scipy import stats
warnings.filterwarnings("ignore")
sys.path.insert(0, sys.argv[1]); import binary_model as B
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, log_loss, brier_score_loss
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
df = B.load_candidate_data(); y = df.target.to_numpy(); out = {}
def D(**kw):
    d = pd.DataFrame({"male": (df.Gender == "Male").astype(float).values, "fh": (df.family_history_with_overweight == "yes").astype(float).values}, index=df.index)
    for k, v in kw.items(): d[k] = v
    return d
age = df.Age.values.astype(float); faf = df.FAF.values.astype(float)
designs = {"A deployed: age linear + FAF linear": D(age=age, faf=faf),
           "B age linear + any activity (yes/no)": D(age=age, active=(faf > 0).astype(float)),
           "C age + age^2 + FAF linear": D(age=age, age2=(age - age.mean())**2, faf=faf),
           "D log(age) + any activity": D(lage=np.log(age), active=(faf > 0).astype(float)),
           "E age capped at 40 + any activity": D(age=np.minimum(age, 40), active=(faf > 0).astype(float)),
           "F demographics only (age linear)": D(age=age)}
def dev(X):
    m = LogisticRegression(C=1e8, max_iter=20000).fit(StandardScaler().fit_transform(X), y); return 2 * log_loss(y, m.predict_proba(StandardScaler().fit_transform(X))[:, 1], normalize=False)
d_demo = dev(designs["F demographics only (age linear)"])
for nm, k in (("B age linear + any activity (yes/no)", 1), ("A deployed: age linear + FAF linear", 1)):
    s = d_demo - dev(designs[nm]); print(f"LRT vs demographics, {nm}: chi2={s:.2f} p={stats.chi2.sf(s, k):.4f}"); out["lrt " + nm] = dict(chi2=float(s), p=float(stats.chi2.sf(s, k)))
m = LogisticRegression(C=1e8, max_iter=20000).fit(designs["B age linear + any activity (yes/no)"], y)
orr = math.exp(m.coef_[0][list(designs["B age linear + any activity (yes/no)"].columns).index("active")])
rng = np.random.default_rng(0); bs = []
XB = designs["B age linear + any activity (yes/no)"]; ia = list(XB.columns).index("active")
for _ in range(2000):
    i = rng.integers(0, len(y), len(y)); bs.append(math.exp(LogisticRegression(C=1e8, max_iter=20000).fit(XB.iloc[i], y[i]).coef_[0][ia]))
print(f"any-activity adjusted odds ratio {orr:.2f} (bootstrap 95% CI {np.percentile(bs,2.5):.2f}-{np.percentile(bs,97.5):.2f})"); out["any_activity_or"] = dict(or_=orr, ci=[float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))])
cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=3); splits = list(cv.split(df, y)); per = {}
for nm, X in designs.items():
    rows = []; oof = np.zeros((10, len(y)))
    for i, (tr, te) in enumerate(splits):
        p = make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=5000)).fit(X.iloc[tr], y[tr]).predict_proba(X.iloc[te])[:, 1]
        rows.append((roc_auc_score(y[te], p), brier_score_loss(y[te], p), log_loss(y[te], p))); oof[i // 5, te] = p
    per[nm] = np.array(rows); pm = oof.mean(0); old = age >= 40
    out[nm] = dict(auc=float(per[nm][:, 0].mean()), brier=float(per[nm][:, 1].mean()), log_loss=float(per[nm][:, 2].mean()), pred_40plus=float(pm[old].mean()), obs_40plus=float(y[old].mean()), n_40plus=int(old.sum()))
    print(f"{nm:38s} AUC={out[nm]['auc']:.3f} Brier={out[nm]['brier']:.4f} LL={out[nm]['log_loss']:.4f} | age40+: predicted {pm[old].mean():.2f} observed {y[old].mean():.2f} (n={old.sum()})")
a = per["A deployed: age linear + FAF linear"]
for nm in designs:
    if nm.startswith("A"): continue
    d = per[nm][:, 2] - a[:, 2]; t = d.mean() / math.sqrt((1 / len(d) + 0.25) * d.var(ddof=1)); p = 2 * stats.t.sf(abs(t), len(d) - 1)
    print(f"   log loss {nm[:2]} minus A: {d.mean():+.4f} (corrected p={p:.2f})"); out[nm]["ll_vs_A"] = dict(diff=float(d.mean()), p=float(p))
json.dump(out, open("/home/claude/audit2/a2.json", "w"), indent=1)
