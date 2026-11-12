"""E6 — train on all real ages vs real adults only; test on real adults (the app's users)."""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json, numpy as np
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, brier_score_loss
from data import load, FEATURES
from harness import ece
import models as M
df = load(); real = df[df.likely_real].reset_index(drop=True); y = (real.band >= 2).astype(int).values
adult = (real.age >= 20).values
res = {"all ages": [], "adults only": []}
for rep in range(10):
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=200 + rep).split(real, y):
        te = te[adult[te]]
        for name, trn in (("all ages", tr), ("adults only", tr[adult[tr]])):
            m = M.logreg(FEATURES, C=0.1, balanced=False).fit(real.iloc[trn][FEATURES], y[trn])
            p = m.predict_proba(real.iloc[te][FEATURES])[:, 1]
            res[name].append((roc_auc_score(y[te], p), brier_score_loss(y[te], p)))
out = {k: dict(auc=float(np.mean([a for a, b in v])), brier=float(np.mean([b for a, b in v]))) for k, v in res.items()}
d = np.array([a for a, b in res["adults only"]]) - np.array([a for a, b in res["all ages"]])
J = len(d); from scipy import stats; t = d.mean() / np.sqrt((1/J + 0.25) * d.var(ddof=1))
out["auc_diff_adults_minus_all"] = dict(diff=float(d.mean()), p=float(2 * stats.t.sf(abs(t), J - 1)))
print(out); json.dump(out, open(str(RESULTS / "e6.json"), "w"), indent=1)
