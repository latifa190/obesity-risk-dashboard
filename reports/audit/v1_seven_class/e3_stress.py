"""E3 — Stress tests of the shipped v1.2 model and the RF recipe."""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json
import joblib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import f1_score
from data import PROJECT, load, FEATURES, DEMOGRAPHIC, HABITS, BAND_OF_LEVEL, LEVELS
from harness import run, folds, band_metrics, level_metrics, train_index
import models as M
import schema

df = load()
real = df[df.likely_real]
out = {}
bundle = joblib.load(str(PROJECT / "models" / "model.pkl"))
shipped = bundle["model"]
lv = np.array([LEVELS.index(c) for c in shipped.classes_])


def exp_level(model, X):
    return model.predict_proba(X[FEATURES]) @ lv


# 1. One-step answer changes on real adult rows (realistic input noise: misremembering by one option)
ra = real[real.age >= 20]
base_p = shipped.predict_proba(ra[FEATURES]); base_pred = lv[base_p.argmax(1)]
flip = {}
for f in FEATURES:
    if f == "age":
        steps = [(+2,), (-2,)]
    else:
        steps = [(+1,), (-1,)]
    rates, band_rates, dprob = [], [], []
    for (s,) in steps:
        X = ra[FEATURES].copy()
        if f in schema.NOMINAL_FEATURES or f in ("gender", "family_history", "favc", "smoke", "scc"):
            opts = sorted(schema.OPTIONS[f]); X[f] = [opts[(opts.index(v) + s) % len(opts)] for v in X[f]]
        elif f == "age":
            X[f] = (X[f] + s).clip(schema.AGE_MIN, schema.AGE_MAX)
        else:
            opts = sorted(schema.OPTIONS[f]); X[f] = X[f].clip(opts[0] - s if s < 0 else opts[0], None)
            X[f] = (X[f] + s).clip(opts[0], opts[-1])
        p = shipped.predict_proba(X); pred = lv[p.argmax(1)]
        rates.append(np.mean(pred != base_pred)); band_rates.append(np.mean(BAND_OF_LEVEL[pred] != BAND_OF_LEVEL[base_pred]))
        dprob.append(np.abs(p - base_p).sum(1).mean() / 2)
    flip[f] = dict(class_flip=float(np.mean(rates)), band_flip=float(np.mean(band_rates)), tv_distance=float(np.mean(dprob)))
out["one_step_changes"] = flip
print("one-step answer change -> share of predictions that change (class / band):")
for f, v in sorted(flip.items(), key=lambda kv: -kv[1]["class_flip"]):
    print(f"  {f:15s} {v['class_flip']:.2f} / {v['band_flip']:.2f}")

# 2. Habit direction on REAL adult rows: mean predicted level for each answer option
pdp = {}
for f in HABITS:
    vals = {}
    for o in sorted(schema.OPTIONS[f]):
        X = ra[FEATURES].copy(); X[f] = o
        vals[str(o)] = float(exp_level(shipped, X).mean())
    pdp[f] = vals
out["partial_dependence_real_adults"] = pdp
print("mean predicted level (0 Insufficient .. 6 Obesity III) by answer, real adults:")
for f, v in pdp.items():
    print(f"  {f:8s}", {k: round(x, 2) for k, x in v.items()}, "| options:",
          {o: schema.OPTION_LABELS[f][o] if hasattr(schema, 'OPTION_LABELS') else o for o in sorted(schema.OPTIONS[f])} if False else "")
# observed (raw) mean level by answer in real data, for comparison
obs = {f: {str(o): float(real.level[real[f] == o].mean()) if (real[f] == o).sum() >= 5 else None
           for o in sorted(schema.OPTIONS[f])} for f in HABITS}
out["observed_mean_level_real"] = obs

# 3. Fractional-age signal: share of synthetic rows whose prediction changes when age is rounded
syn = df[~df.likely_real & (df.age >= 20)]
X = syn[FEATURES].copy(); X["age"] = X["age"].round()
chg = float(np.mean(shipped.predict(syn[FEATURES]) != shipped.predict(X)))
out["rounding_age_changes_synthetic_predictions"] = chg
print(f"rounding fractional ages changes {chg:.1%} of synthetic predictions")

# 4. Confidence: real vs synthetic rows, and on unusual (older) adults
conf = {"real": float(shipped.predict_proba(real[FEATURES]).max(1).mean()),
        "synthetic": float(shipped.predict_proba(df[~df.likely_real][FEATURES]).max(1).mean())}
older = real[real.age >= 35]
conf["real_age35plus_n"] = int(len(older))
conf["real_age35plus"] = float(shipped.predict_proba(older[FEATURES]).max(1).mean()) if len(older) else None
out["mean_top_probability"] = conf
print("mean top probability:", conf)

# 5. Seed / split stability of the RF v1.2 recipe (decon, 7-class) and subgroup performance
res = run(df, M.rf_v12, mode="decon", target="level", name="RF v1.2 decon")
oof = np.nanmean(np.stack(list(res["oof"].values())), axis=0)  # average over repeats
sel = df.likely_real.values
P = oof[sel]; y = df.level.values[sel]; d = df[sel]
groups = {"female": d.gender.values == 0, "male": d.gender.values == 1,
          "age <20": d.age.values < 20, "age 20-25": (d.age.values >= 20) & (d.age.values < 26),
          "age 26+": d.age.values >= 26, "family history yes": d.family_history.values == 1,
          "family history no": d.family_history.values == 0}
sub = {}
for g, m in groups.items():
    b = band_metrics(BAND_OF_LEVEL[y[m]], P[m] @ np.eye(4)[BAND_OF_LEVEL]) if len(set(BAND_OF_LEVEL[y[m]])) > 1 else {}
    sub[g] = dict(n=int(m.sum()), band_acc=b.get("acc"), band_macro_f1=b.get("macro_f1"), auc_bmi25=b.get("auc_bmi25"),
                  share_above_25=float((BAND_OF_LEVEL[y[m]] >= 2).mean()))
out["subgroups_decon_rf"] = sub
print("subgroups (decontaminated RF v1.2):")
for g, v in sub.items():
    print(f"  {g:20s} n={v['n']:3d}  band acc={v['band_acc'] or float('nan'):.3f}  macroF1={v['band_macro_f1'] or float('nan'):.3f}"
          f"  AUC25={v['auc_bmi25'] or float('nan'):.3f}  share BMI>=25={v['share_above_25']:.2f}")
# per-class recall on real rows (7 levels)
pred = P.argmax(1)
out["per_class_recall_real_decon"] = {LEVELS[k]: dict(n=int((y == k).sum()), recall=float((pred[y == k] == k).mean()) if (y == k).any() else None)
                                      for k in range(7)}
print("per-class recall (real rows, decon):", {k[:12]: (v["n"], round(v["recall"], 2)) for k, v in out["per_class_recall_real_decon"].items()})
cm = pd.crosstab(pd.Series(y, name="true"), pd.Series(pred, name="pred"))
out["confusion_real_decon"] = cm.to_dict()
print(cm)

# reliability of top-label confidence on real rows
conf_top = P.max(1); correct = pred == y
bins = np.linspace(0, 1, 6); rel = []
for lo, hi in zip(bins[:-1], bins[1:]):
    m = (conf_top > lo) & (conf_top <= hi)
    if m.sum() >= 10:
        rel.append(dict(bin=f"{lo:.1f}-{hi:.1f}", n=int(m.sum()), mean_conf=float(conf_top[m].mean()), accuracy=float(correct[m].mean())))
out["reliability_real_decon"] = rel
print("reliability (7-class top label, real rows):", rel)

# stability across repeats: agreement of predicted band between repeats
preds = [np.stack(list(res["oof"].values()))[r][sel].argmax(1) for r in range(len(res["oof"]))]
agree = np.mean([np.mean(preds[i] == preds[j]) for i in range(len(preds)) for j in range(i + 1, len(preds))])
out["repeat_agreement_7class"] = float(agree)
print(f"same person, different training folds: 7-class prediction agreement {agree:.2f}")
out["repeat_spread"] = {k: res["summary"][k] for k in ("macro_f1", "auc_bmi25", "acc7")}

# 6. Permutation importance on real test folds (decon RF, band macro-F1), grouped
imp = {g: [] for g in ("demographics", "eating", "other habits", "activity+screen+transport")}
groups_f = {"demographics": DEMOGRAPHIC, "eating": ["favc", "fcvc", "ncp", "caec", "ch2o"],
            "other habits": ["smoke", "scc", "calc"], "activity+screen+transport": ["faf", "tue", "mtrans"]}
single = {f: [] for f in FEATURES}
rng = np.random.default_rng(0)
for r, f, te in folds(df)[:10]:
    tr = train_index(df, te, "decon")
    m = M.rf_v12().fit(df.iloc[tr][FEATURES], df.level.values[tr])
    Xte = df.iloc[te][FEATURES]; yb = df.band.values[te]
    score = lambda X: f1_score(yb, BAND_OF_LEVEL[m.predict(X)], average="macro")
    base = score(Xte)
    for g, cols in groups_f.items():
        X = Xte.copy(); perm = rng.permutation(len(X))
        for c in cols: X[c] = X[c].values[perm]
        imp[g].append(base - score(X))
    for c in FEATURES:
        X = Xte.copy(); X[c] = X[c].values[rng.permutation(len(X))]
        single[c].append(base - score(X))
out["perm_importance_groups"] = {g: (float(np.mean(v)), float(np.std(v))) for g, v in imp.items()}
out["perm_importance_single"] = {g: (float(np.mean(v)), float(np.std(v)), float(np.mean(np.array(v) > 0))) for g, v in single.items()}
print("grouped permutation importance (drop in band macro-F1, real test folds):", {g: tuple(round(x, 3) for x in v) for g, v in out["perm_importance_groups"].items()})
print("single features (mean, sd, share of folds > 0):")
for c, v in sorted(out["perm_importance_single"].items(), key=lambda kv: -kv[1][0]):
    print(f"  {c:15s} {v[0]:+.3f} ± {v[1]:.3f}  ({v[2]:.0%})")

# 7. Learning curve on real-only training (band, LR and RF)
lc = {}
for frac in (0.25, 0.5, 0.75, 1.0):
    for name, f in (("LR C=0.1", lambda: M.logreg(C=0.1)), ("RF v1.2", M.rf_v12)):
        rng2 = np.random.default_rng(1)
        filt = (lambda d, fr=frac: pd.Series(rng2.random(len(d)) < fr, index=d.index)) if frac < 1 else None
        r = run(df, f, mode="real", target="band", train_filter=filt, name=f"{name} {frac:.0%}")
        lc[f"{name} {frac:.0%}"] = dict(train_rows=r["mean_train_rows"], **{k: r["summary"][k] for k in ("macro_f1", "auc_bmi25", "log_loss")})
        print(f"learning curve {name} {frac:.0%} rows={r['mean_train_rows']:.0f} macroF1={r['summary']['macro_f1'][0]:.3f} AUC25={r['summary']['auc_bmi25'][0]:.3f}")
out["learning_curve_real"] = lc
json.dump(out, open(str(RESULTS / "e3.json"), "w"), indent=1, default=float)
