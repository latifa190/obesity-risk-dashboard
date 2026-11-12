"""E7 — which inputs for the final model? Nested repeated CV on real adults (same folds for all options)."""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json, sys
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import risk_model as R
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, brier_score_loss
from scipy import stats
df, y = R.real_adults()
OPTS = {"demographics (3)": R.DEMOGRAPHIC, "demographics + activity (4)": R.DEMOGRAPHIC + ["faf"],
        "demographics + activity + transport (5)": R.DEMOGRAPHIC + ["faf", "mtrans"],
        "demographics + eating (8)": R.DEMOGRAPHIC + ["favc", "fcvc", "ncp", "caec", "ch2o"],
        "all 14": list(R.schema.FEATURE_ORDER)}
per = {k: [] for k in OPTS}; oof = {k: np.zeros((10, len(y))) for k in OPTS}
for r in range(10):
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=500 + r).split(df, y):
        for k, f in OPTS.items():
            C = R.select_C(df.iloc[tr], y[tr], f, seed=r)
            p = R.make_pipeline(f, C).fit(df.iloc[tr][f], y[tr]).predict_proba(df.iloc[te][f])[:, 1]
            oof[k][r, te] = p; per[k].append((roc_auc_score(y[te], p), brier_score_loss(y[te], p)))
out = {}
base = np.array([a for a, b in per["demographics (3)"]]); baseb = np.array([b for a, b in per["demographics (3)"]])
for k in OPTS:
    a = np.array([x for x, _ in per[k]]); b = np.array([x for _, x in per[k]])
    def ct(d):
        if d.var() == 0: return 1.0
        t = d.mean() / np.sqrt((1 / len(d) + 0.25) * d.var(ddof=1)); return float(2 * stats.t.sf(abs(t), len(d) - 1))
    out[k] = dict(auc=float(np.mean([roc_auc_score(y, oof[k][r]) for r in range(10)])),
                  brier=float(np.mean([brier_score_loss(y, oof[k][r]) for r in range(10)])),
                  auc_vs_demog=float((a - base).mean()), p_auc=ct(a - base),
                  brier_vs_demog=float((b - baseb).mean()), p_brier=ct(b - baseb))
    print(f"{k:42s} AUC={out[k]['auc']:.3f} Brier={out[k]['brier']:.4f}  vs demographics: AUC {out[k]['auc_vs_demog']:+.3f} (p={out[k]['p_auc']:.2f}), Brier {out[k]['brier_vs_demog']:+.4f} (p={out[k]['p_brier']:.2f})")
json.dump(out, open(str(RESULTS / "e7.json"), "w"), indent=1)
