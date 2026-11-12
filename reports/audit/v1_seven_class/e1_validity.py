"""E1 — Is the reported performance trustworthy?

E1.1 project protocol (random 80/20 over all adult rows): score real vs synthetic test rows separately
E1.2 same model (v1.2 RF) on real-only test folds, trained with contaminated / decontaminated / real-only data
E1.3 baselines under the trustworthy protocol: majority class, demographics only
"""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json
import numpy as np
from sklearn.model_selection import train_test_split
from data import load, FEATURES, DEMOGRAPHIC, BAND_OF_LEVEL
from harness import run, show, strip, band_metrics, level_metrics, corrected_ttest
import models as M

df = load()
out = {}

# E1.1 project protocol, 5 seeds
rows = []
ad = df[df.age >= 20].reset_index(drop=True)
for seed in range(5):
    tr, te = train_test_split(np.arange(len(ad)), test_size=0.2, stratify=ad.target, random_state=seed)
    m = M.rf_v12().fit(ad.iloc[tr][FEATURES], ad.level.values[tr])
    P = m.predict_proba(ad.iloc[te][FEATURES])
    for part, sel in (("all", np.ones(len(te), bool)), ("synthetic", ~ad.likely_real.values[te]),
                      ("real", ad.likely_real.values[te])):
        y = ad.level.values[te][sel]
        r = level_metrics(y, P[sel]); r.update(band_metrics(BAND_OF_LEVEL[y], P[sel] @ np.eye(4)[BAND_OF_LEVEL]))
        rows.append(dict(seed=seed, part=part, n=int(sel.sum()), **r))
out["E1.1_project_protocol"] = rows
for part in ("all", "synthetic", "real"):
    g = [r for r in rows if r["part"] == part]
    print(f"E1.1 {part:9s} n≈{np.mean([r['n'] for r in g]):.0f}  acc7={np.mean([r['acc7'] for r in g]):.3f}  "
          f"macroF1_7={np.mean([r['macro_f1_7'] for r in g]):.3f}  band_acc={np.mean([r['acc'] for r in g]):.3f}")

# E1.2 trustworthy protocol
adult = lambda d: d.age >= 20
res = {}
for mode in ("all", "decon"):
    res[mode] = run(df, M.rf_v12, mode=mode, target="level", name=f"RF v1.2, 7-class, train={mode}")
    show(res[mode])
    res[mode + "_adulttest"] = run(df, M.rf_v12, mode=mode, target="level", test_filter=adult,
                                    name=f"RF v1.2, 7-class, train={mode}, adult test")
    show(res[mode + "_adulttest"])
res["real_band"] = run(df, M.rf_v12, mode="real", target="band", name="RF v1.2, 4-band, train=real")
show(res["real_band"])
res["decon_band"] = run(df, M.rf_v12, mode="decon", target="band", name="RF v1.2, 4-band, train=decon")
show(res["decon_band"])

# E1.3 baselines
res["majority"] = run(df, M.majority, mode="real", target="band", name="majority class (prior)")
show(res["majority"])
res["demog_lr"] = run(df, lambda: M.logreg(DEMOGRAPHIC), mode="real", target="band", features=DEMOGRAPHIC,
                      name="demographics only, LR, train=real")
show(res["demog_lr"])
res["demog_rf_decon"] = run(df, lambda: M.rf_v12(DEMOGRAPHIC), mode="decon", target="level", features=DEMOGRAPHIC,
                            name="demographics only, RF, 7-class, decon")
show(res["demog_rf_decon"])

n_test = int(df.likely_real.sum() / 5); n_train = int(df.likely_real.sum() * 4 / 5)
for a, b in (("decon", "all"), ("demog_rf_decon", "decon"), ("demog_lr", "real_band"), ("majority", "real_band")):
    for key in ("macro_f1", "log_loss"):
        d, p = corrected_ttest(res[a], res[b], key, n_train, n_test)
        print(f"  {b} minus {a}: {key} diff={d:+.3f}  corrected p={p:.3f}")
        out.setdefault("tests", []).append(dict(a=a, b=b, key=key, diff=d, p=p))
out["E1.2"] = {k: strip(v) for k, v in res.items()}
out["calibration_fallbacks"] = M.FALLBACKS["n"]; print("calibration fallbacks:", M.FALLBACKS["n"])
json.dump(out, open(str(RESULTS / "e1.json"), "w"), indent=1, default=float)
