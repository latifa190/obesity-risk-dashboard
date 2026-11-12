"""Project audit, new experiments on the deployed model (read-only). Usage: python a1.py <project_root>"""
import json, sys, warnings, math
import numpy as np, pandas as pd, joblib
from scipy import stats
warnings.filterwarnings("ignore")
ROOT = sys.argv[1]; sys.path.insert(0, ROOT)
import binary_model as B
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, log_loss
from sklearn.model_selection import RepeatedStratifiedKFold
out = {}
raw = pd.read_csv(B.DATA); first = raw.iloc[:498]
df = B.load_candidate_data(); X, y = df[B.FEATURES], df.target.to_numpy()
bundle = joblib.load(B.MODEL); model = bundle["model"]

# 1. data handling
out["data"] = dict(rows_first_block=498, exact_duplicates_removed=int(first.duplicated().sum()),
    adults=int(len(df)), positives=int(y.sum()),
    dup_on_model_inputs_and_label=int(df.duplicated(subset=B.FEATURES + ["target"]).sum()),
    distinct_input_profiles=int(len(df.drop_duplicates(subset=B.FEATURES))),
    label_vs_dataset_class_agreement=float(((~df.NObeyesdad.isin(["Insufficient_Weight", "Normal_Weight"])).astype(int) == df.target).mean()),
    age_quantiles={str(q): float(df.Age.quantile(q)) for q in (0.5, 0.75, 0.9, 0.95)},
    n_age_30plus=int((df.Age >= 30).sum()), n_age_40plus=int((df.Age >= 40).sum()), n_age_50plus=int((df.Age >= 50).sum()),
    faf_counts={int(k): int(v) for k, v in df.FAF.value_counts().sort_index().items()},
    gender_counts=df.Gender.value_counts().to_dict(),
    underweight_in_negative_class=int(((df.Weight / df.Height**2) < 18.5).sum()))
print("DATA", json.dumps(out["data"], indent=0))

# 2. precision of an individual estimate: bootstrap the whole fit (C fixed at deployed value)
C = model.named_steps["classifier"].C
profiles = {"woman 22, no FH, active 4-5 d": (22, "Female", "no", 3), "man 24, no FH, 2-4 d": (24, "Male", "no", 2),
            "man 29, FH, 1-2 d": (29, "Male", "yes", 1), "woman 30, FH, none": (30, "Female", "yes", 0),
            "man 45, FH, none": (45, "Male", "yes", 0), "woman 55, FH, 1-2 d": (55, "Female", "yes", 1)}
P = pd.DataFrame([dict(Age=a, Gender=g, family_history_with_overweight=f, FAF=x) for a, g, f, x in profiles.values()])
rng = np.random.default_rng(0); boots = []; coefs = []
for _ in range(2000):
    i = rng.integers(0, len(y), len(y))
    m = B.pipeline("Logistic Regression"); m.set_params(classifier__C=C).fit(X.iloc[i], y[i])
    boots.append(m.predict_proba(P)[:, 1]); coefs.append(m.named_steps["classifier"].coef_[0])
boots = np.array(boots); coefs = np.array(coefs)
names = list(model.named_steps["pre"].get_feature_names_out())
out["individual_precision"] = {}
for j, k in enumerate(profiles):
    lo, hi = np.percentile(boots[:, j], [2.5, 97.5]); p = float(model.predict_proba(P.iloc[[j]])[0, 1])
    out["individual_precision"][k] = dict(shown=p, ci95=[float(lo), float(hi)], width_points=float(100 * (hi - lo)))
    print(f"PRECISION {k:32s} shown {p:.0%}  95% CI {lo:.0%}-{hi:.0%}  (width {100*(hi-lo):.0f} pts)")
out["coef_ci"] = {n: dict(deployed=float(model.named_steps["classifier"].coef_[0][j]), ci95=[float(np.percentile(coefs[:, j], 2.5)), float(np.percentile(coefs[:, j], 97.5))]) for j, n in enumerate(names)}
print("COEF", {n: (round(v["deployed"], 2), [round(x, 2) for x in v["ci95"]]) for n, v in out["coef_ci"].items()})

# 3. likelihood-ratio tests on the adult sample (unpenalised): FAF; age non-linearity; FAF as categories
def dev(cols_df):
    m = LogisticRegression(C=1e8, max_iter=10000).fit(cols_df, y)
    return 2 * log_loss(y, m.predict_proba(cols_df)[:, 1], normalize=False), cols_df.shape[1]
base = pd.DataFrame({"age": (df.Age - df.Age.mean()) / df.Age.std(), "male": (df.Gender == "Male").astype(float).values,
                     "fh": (df.family_history_with_overweight == "yes").astype(float).values}, index=df.index)
full = base.assign(faf=df.FAF.values.astype(float))
def lrt(small, big, name):
    d0, k0 = dev(small); d1, k1 = dev(big); s = d0 - d1; p = float(stats.chi2.sf(s, k1 - k0))
    out.setdefault("lrt", {})[name] = dict(chi2=float(s), df=k1 - k0, p=p); print(f"LRT {name}: chi2={s:.2f} df={k1-k0} p={p:.3f}")
lrt(base, full, "add FAF to age+gender+FH")
lrt(full, full.assign(age2=full.age**2), "add age squared")
lrt(full, pd.concat([base, pd.get_dummies(df.FAF, prefix="faf", drop_first=True).astype(float)], axis=1), "FAF categories vs linear")
lrt(full, full.assign(ax=full.age * full.male, fx=full.fh * full.male), "gender interactions")
ols = LogisticRegression(C=1e8, max_iter=10000).fit(full, y)
print("FAF odds ratio per level (unpenalised):", round(float(np.exp(ols.coef_[0][3])), 3))
out["faf_or_per_level"] = float(np.exp(ols.coef_[0][3]))
print("observed BMI>=25 rate by FAF:", {int(k): (int(n), round(float(r), 2)) for k, n, r in zip(*[df.groupby("FAF").target.agg(["size", "mean"]).reset_index()[c] for c in ("FAF", "size", "mean")])})
print("observed rate by age band:", df.groupby(pd.cut(df.Age, [19, 22, 25, 30, 40, 61])).target.agg(["size", "mean"]).round(2).to_dict("index"))

# 4. Riley et al. (2020) minimum sample size for model development
n, k = len(y), 4
ll0 = -log_loss(y, np.full(n, y.mean()), normalize=False); ll1 = -log_loss(y, ols.predict_proba(full)[:, 1], normalize=False)
r2cs = 1 - math.exp(2 * (ll0 - ll1) / n); maxr2 = 1 - math.exp(2 * ll0 / n)
S = 0.9; n1 = k / ((S - 1) * math.log(1 - r2cs / S))
n2 = (1.96 / 0.05) ** 2 * y.mean() * (1 - y.mean())
Svh = r2cs / (r2cs + 0.05 * maxr2); n3 = k / ((Svh - 1) * math.log(1 - r2cs / Svh))
out["riley"] = dict(r2_cox_snell=r2cs, max_r2=maxr2, nagelkerke=r2cs / maxr2, n_shrinkage_0p9=n1, n_intercept_pm0p05=n2, n_optimism_0p05=n3, actual_n=n, events_per_parameter=float(y.sum() / k))
print("RILEY", {a: round(b, 3) for a, b in out["riley"].items()})

# 5. out-of-fold subgroup calibration and discrimination (10x5 CV, C fixed)
cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=11); oof = np.zeros((10, n))
for i, (tr, te) in enumerate(cv.split(X, y)):
    m = B.pipeline("Logistic Regression"); m.set_params(classifier__C=C).fit(X.iloc[tr], y[tr]); oof[i // 5, te] = m.predict_proba(X.iloc[te])[:, 1]
pm = oof.mean(0); out["subgroups"] = {}
groups = {"women": df.Gender.values == "Female", "men": df.Gender.values == "Male", "age 20-22": df.Age.values <= 22,
          "age 23-29": (df.Age.values > 22) & (df.Age.values < 30), "age 30+": df.Age.values >= 30,
          "family history": df.family_history_with_overweight.values == "yes", "no family history": df.family_history_with_overweight.values == "no"}
for g, msk in groups.items():
    auc = roc_auc_score(y[msk], pm[msk]) if 0 < y[msk].mean() < 1 else float("nan")
    out["subgroups"][g] = dict(n=int(msk.sum()), observed=float(y[msk].mean()), mean_predicted=float(pm[msk].mean()), auc=float(auc))
    print(f"SUB {g:18s} n={msk.sum():3d} observed {y[msk].mean():.2f} predicted {pm[msk].mean():.2f} AUC {auc:.2f}")
# 6. what does the 'level' label do? share of people per level and observed rate
lvl = np.where(pm >= 0.51, "higher", np.where(pm <= 0.31, "lower", "similar"))
out["levels"] = {l: dict(n=int((lvl == l).sum()), observed=float(y[lvl == l].mean())) for l in ("lower", "similar", "higher")}
print("LEVELS", out["levels"])
# 7. range of displayed values the model can produce
grid = pd.DataFrame([dict(Age=a, Gender=g, family_history_with_overweight=f, FAF=x) for a in range(20, 62) for g in ("Female", "Male") for f in ("yes", "no") for x in range(4)])
pg = model.predict_proba(grid)[:, 1]
eff = [float(model.predict_proba(pd.DataFrame([dict(Age=a, Gender=g, family_history_with_overweight=f, FAF=0)]))[0, 1] - model.predict_proba(pd.DataFrame([dict(Age=a, Gender=g, family_history_with_overweight=f, FAF=3)]))[0, 1]) for a in (22, 30, 45) for g in ("Female", "Male") for f in ("yes", "no")]
out["display_range"] = dict(min=float(pg.min()), max=float(pg.max()), whatif_0_vs_3_points=[float(100 * min(eff)), float(100 * max(eff))])
print("DISPLAY", out["display_range"])
json.dump(out, open("/home/claude/audit2/a1.json", "w"), indent=1, default=str)
