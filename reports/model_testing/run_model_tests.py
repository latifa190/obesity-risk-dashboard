"""Model testing for the final dashboard model (binary-research-3).

Run from the project root:   python reports/model_testing/run_model_tests.py      (~3 minutes)

PART A  Genuine evaluation: the 334 real adult survey respondents, nested repeated cross-validation.
        This is the ONLY part that measures predictive performance.
PART B  Synthetic behaviour scenarios. Profiles are INVENTED test inputs, informed by published UAE
        figures where they exist (sources in model_testing_report.md). They test how the model and the
        dashboard behave. They have no true outcome, so they say NOTHING about accuracy, and they are
        never used for training or tuning.
PART C  Dashboard reflects the model: the real app (Streamlit AppTest) is driven for synthetic
        profiles and the numbers it displays are compared with direct model calls.

Outputs go to reports/model_testing/results/.
"""
from __future__ import annotations

import json
import math
import re
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = Path(__file__).with_name("results")
OUT.mkdir(exist_ok=True)

import binary_model as B           # noqa: E402
import bmi                         # noqa: E402
import guidance                    # noqa: E402
import schema                      # noqa: E402
import tune_binary_model as T      # noqa: E402
from explain import contributions_and_baseline, explain_prediction   # noqa: E402
from inference import load_model, predict   # noqa: E402
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, brier_score_loss, confusion_matrix,  # noqa: E402
                             matthews_corrcoef, precision_recall_fscore_support, roc_auc_score)
from sklearn.model_selection import RepeatedStratifiedKFold  # noqa: E402

RESULTS: dict = {}
bundle = load_model()
RESULTS["model_version"] = bundle["version"]
GENDER = {0: "Female", 1: "Male"}


def model_p(age, gender, fh, faf):
    return B.predict(bundle, age, gender, fh, faf)["probability_bmi_25_plus"]


# =====================================================================================
# PART A — genuine evaluation (real respondents only)
# =====================================================================================
def part_a():
    df = B.load_candidate_data()
    X, y = df[B.FEATURES], df["target"].to_numpy()
    reps, k = 10, 5
    cv = RepeatedStratifiedKFold(n_splits=k, n_repeats=reps, random_state=T.SEED)
    oof = np.zeros((reps, len(y)))
    for i, (tr, te) in enumerate(cv.split(X, y)):
        s = T.search(100 + i).fit(X.iloc[tr], y[tr])          # C tuned inside the training fold only
        oof[i // k, te] = s.predict_proba(X.iloc[te])[:, 1]
    np.save(OUT / "oof_probabilities.npy", oof)

    per_rep, cm_total = [], np.zeros((2, 2), int)
    for r in range(reps):
        p = oof[r]; pred = (p >= 0.5).astype(int)
        prec, rec, f1, sup = precision_recall_fscore_support(y, pred, labels=[0, 1], zero_division=0)
        pw, rw, fw, _ = precision_recall_fscore_support(y, pred, average="weighted", zero_division=0)
        cm_total += confusion_matrix(y, pred, labels=[0, 1])
        per_rep.append(dict(accuracy=accuracy_score(y, pred), balanced_accuracy=balanced_accuracy_score(y, pred),
                            mcc=matthews_corrcoef(y, pred), auc=roc_auc_score(y, p), brier=brier_score_loss(y, p),
                            precision_below25=prec[0], recall_below25=rec[0], f1_below25=f1[0],
                            precision_25plus=prec[1], recall_25plus=rec[1], f1_25plus=f1[1],
                            macro_precision=prec.mean(), macro_recall=rec.mean(), macro_f1=f1.mean(),
                            weighted_precision=pw, weighted_recall=rw, weighted_f1=fw))
    summary = {m: dict(mean=float(np.mean([d[m] for d in per_rep])), sd=float(np.std([d[m] for d in per_rep])))
               for m in per_rep[0]}
    # majority-class baseline (always "BMI below 25") for context
    base_pred = np.zeros_like(y)
    summary["baseline_always_below25_accuracy"] = float(accuracy_score(y, base_pred))
    summary["baseline_always_below25_macro_f1"] = float(np.mean(precision_recall_fscore_support(
        y, base_pred, labels=[0, 1], zero_division=0)[2]))

    # the dashboard does not show a yes/no class; it shows a level. How do the levels behave?
    pm = oof.mean(0)
    lv = np.where(pm >= T_HIGH, "higher", np.where(pm <= T_LOW, "lower", "similar"))
    levels = {l: dict(n=int((lv == l).sum()), observed_bmi25=float(y[lv == l].mean()),
                      mean_estimate=float(pm[lv == l].mean())) for l in ("lower", "similar", "higher")}

    # subgroups (pooled out-of-fold; bootstrap CIs; flagged when too small)
    rng = np.random.default_rng(1)
    age = df["Age"].to_numpy(); g = df["Gender"].to_numpy(); fh = df["family_history_with_overweight"].to_numpy()
    act = (df["FAF"].to_numpy() > 0)
    groups = {"all": np.ones(len(y), bool), "women": g == "Female", "men": g == "Male",
              "age 20-24": age < 25, "age 25-29": (age >= 25) & (age < 30), "age 30-39": (age >= 30) & (age < 40),
              "age 40-61": age >= 40, "family history yes": fh == "yes", "family history no": fh == "no",
              "no regular exercise": ~act, "some regular exercise": act}
    sub = {}
    for name, m in groups.items():
        yy, pp = y[m], pm[m]
        npos, nneg = int(yy.sum()), int((1 - yy).sum())
        enough = min(npos, nneg) >= 15 and m.sum() >= 50
        rec = dict(n=int(m.sum()), n_bmi25=npos, observed=float(yy.mean()), mean_estimate=float(pp.mean()),
                   calibration_gap=float(pp.mean() - yy.mean()), enough_for_conclusions=bool(enough))
        if npos >= 5 and nneg >= 5:
            rec["auc"] = float(roc_auc_score(yy, pp))
            boots = []
            for _ in range(2000):
                i = rng.integers(0, m.sum(), m.sum())
                if yy[i].min() != yy[i].max():
                    boots.append(roc_auc_score(yy[i], pp[i]))
            rec["auc_ci95"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
            pred = (pp >= 0.5).astype(int)
            rec["recall_25plus"] = float(pred[yy == 1].mean()); rec["specificity"] = float(1 - pred[yy == 0].mean())
        gaps = []
        for _ in range(2000):
            i = rng.integers(0, m.sum(), m.sum()); gaps.append(pp[i].mean() - yy[i].mean())
        rec["calibration_gap_ci95"] = [float(np.percentile(gaps, 2.5)), float(np.percentile(gaps, 97.5))]
        sub[name] = rec
    RESULTS["A_genuine"] = dict(n=int(len(y)), n_bmi25=int(y.sum()), repeats=reps, folds=k,
                                metrics_at_0_5=summary, confusion_matrix_summed_over_repeats=cm_total.tolist(),
                                confusion_matrix_note=f"rows = true (below 25, 25+), columns = predicted; summed over {reps} repeats, "
                                                      f"each person counted once per repeat",
                                display_levels=levels, subgroups=sub)


# =====================================================================================
# PART B — synthetic behaviour scenarios (NOT evidence of accuracy)
# =====================================================================================
FULL = ["favc", "fcvc", "ncp", "caec", "smoke", "ch2o", "scc", "calc", "mtrans", "tue"]
ARCHETYPES = [
    # name, age, gender(0 F,1 M), family history, habits (favc,fcvc,ncp,caec,smoke,ch2o,scc,calc,mtrans,tue), faf, height cm, weight kg
    ("Student, active, no family history", 21, 0, 0, (0, 3, 3, 1, 0, 2, 0, 0, 4, 1), 3, 162, 54),
    ("Student, inactive, high screen time, family history", 21, 0, 1, (1, 2, 3, 1, 0, 2, 0, 0, 0, 2), 0, 160, 52),
    ("Young man, gym 4-5 days, high-calorie diet", 24, 1, 0, (1, 2, 4, 2, 0, 3, 0, 0, 0, 1), 3, 178, 84),
    ("Young man, inactive, family history", 26, 1, 1, (1, 1, 3, 2, 0, 1, 0, 1, 0, 2), 0, 175, 92),
    ("Office worker woman 30s, walks to work", 34, 0, 1, (0, 3, 3, 1, 0, 2, 1, 0, 4, 1), 1, 158, 63),
    ("Office worker man 30s, car, no exercise", 36, 1, 1, (1, 2, 3, 2, 1, 2, 0, 1, 0, 2), 0, 174, 95),
    ("Man 40s, started exercising, still heavy", 45, 1, 1, (0, 3, 3, 1, 0, 3, 1, 0, 0, 1), 2, 176, 102),
    ("Woman 40s, inactive, family history", 44, 0, 1, (1, 2, 3, 1, 0, 1, 0, 0, 0, 2), 0, 160, 80),
    ("Woman 55, active, no family history", 55, 0, 0, (0, 3, 3, 0, 0, 3, 1, 0, 4, 0), 3, 162, 60),
    ("Man 55, inactive, family history", 55, 1, 1, (1, 1, 3, 3, 1, 1, 0, 2, 0, 2), 0, 172, 98),
    ("Man 61 (upper age limit), some exercise", 61, 1, 0, (0, 2, 3, 1, 0, 2, 0, 0, 0, 1), 1, 170, 78),
    ("Woman 20 (lower age limit), underweight", 20, 0, 0, (0, 2, 2, 1, 0, 1, 0, 0, 3, 2), 0, 165, 48),
    ("Healthy habits but obese (conflicting)", 30, 1, 1, (0, 3, 3, 0, 0, 3, 1, 0, 4, 0), 3, 172, 104),
    ("Poor habits but healthy weight (conflicting)", 23, 0, 0, (1, 1, 4, 3, 1, 1, 0, 2, 0, 2), 0, 165, 55),
    ("Muscular man, high BMI, very active", 28, 1, 0, (0, 3, 4, 1, 0, 3, 1, 0, 2, 0), 3, 180, 98),
    ("Borderline BMI 24.9 woman", 29, 0, 1, (1, 2, 3, 1, 0, 2, 0, 0, 0, 1), 1, 160, 63.7),
]


def scenario_row(name, age, g, fh, habits, faf, h, w):
    answers = dict(zip(FULL, habits)); answers.update(age=age, gender=g, family_history=fh, faf=faf)
    vec = schema.encode_features(answers)
    r = predict(bundle, vec)
    p, (lo, hi) = r["probabilities"]["BMI_25_plus"], r["interval"]
    factors = explain_prediction(bundle, vec)
    b = bmi.bmi(w, h); key, label = bmi.category(b)
    gd = guidance.habit_guidance(answers)
    return dict(SYNTHETIC=True, profile=name, age=age, gender=GENDER[g], family_history="yes" if fh else "no",
                exercise=schema.OPTIONS["faf"][faf], height_cm=h, weight_kg=w, measured_bmi=round(b, 1),
                bmi_category=label, measured_bmi_25plus=b >= 25, estimate=round(p, 3), range_low=round(lo, 3),
                range_high=round(hi, 3), shown_as=f"about {round(p * 10)} in 10", level=_level(p),
                top_inputs="; ".join(f"{f['feature_name']} {f['direction']}" for f in factors),
                guidance_to_look_at=sum(i["status"] == guidance.IMPROVE for i in gd),
                guidance_in_line=sum(i["status"] == guidance.GOOD for i in gd))


T_LOW, T_HIGH = 0.31, 0.51       # the dashboard's lower / similar / higher cut-offs (ui.bmi25_level)


def _level(p):
    return "higher" if p >= T_HIGH else "lower" if p <= T_LOW else "similar"


def part_b():
    # B1 archetypes
    arch = pd.DataFrame([scenario_row(*a) for a in ARCHETYPES])
    arch.to_csv(OUT / "synthetic_archetypes.csv", index=False)
    mismatch = arch[(arch.level == "lower") & arch.measured_bmi_25plus | (arch.level == "higher") & ~arch.measured_bmi_25plus]
    RESULTS["B1_archetypes"] = dict(n=len(arch), rows=arch.to_dict("records"),
                                    level_vs_measured_disagreements=mismatch.profile.tolist())

    # B2 interaction grid: age x gender x family history x activity
    grid = []
    for age in (20, 25, 30, 35, 40, 45, 50, 55, 61):
        for g in ("Female", "Male"):
            for fh in ("no", "yes"):
                for faf in (0, 1):
                    p = model_p(age, g, fh, faf); lo, hi = B.predict_interval(bundle, age, g, fh, faf)
                    grid.append(dict(SYNTHETIC=True, age=age, gender=g, family_history=fh, exercise="any" if faf else "none",
                                     estimate=p, low=lo, high=hi, width=hi - lo))
    G = pd.DataFrame(grid); G.to_csv(OUT / "synthetic_interaction_grid.csv", index=False)
    checks = {}
    piv = G.pivot_table(index=["gender", "family_history", "exercise"], columns="age", values="estimate")
    checks["estimate_rises_with_age_in_every_group"] = bool((piv.diff(axis=1).iloc[:, 1:] > 0).all().all())
    fhd = G[G.family_history == "yes"].estimate.values - G[G.family_history == "no"].estimate.values
    checks["family_history_raises_estimate_everywhere"] = bool((fhd > 0).all())
    gd = G[G.gender == "Male"].estimate.values - G[G.gender == "Female"].estimate.values
    checks["male_higher_than_female_everywhere"] = bool((gd > 0).all())
    ad = G[G.exercise == "none"].estimate.values - G[G.exercise == "any"].estimate.values
    checks["no_exercise_raises_estimate_everywhere"] = bool((ad > 0).all())
    checks["effect_points"] = dict(
        exercise=[float(100 * ad.min()), float(100 * ad.max())], family_history=[float(100 * fhd.min()), float(100 * fhd.max())],
        male_vs_female=[float(100 * gd.min()), float(100 * gd.max())],
        age_20_to_61=[float(100 * (piv[61] - piv[20]).min()), float(100 * (piv[61] - piv[20]).max())])
    checks["estimate_span"] = [float(G.estimate.min()), float(G.estimate.max())]
    w = G.groupby("age").width.mean()
    checks["mean_range_width_points_by_age"] = {int(a): float(100 * v) for a, v in w.items()}
    # exercise levels 1-3 must give identical estimates (activity coded as any vs none)
    same = [len({round(model_p(a, g, f, x), 12) for x in (1, 2, 3)}) == 1 for a in (20, 40, 61) for g in GENDER.values() for f in ("yes", "no")]
    checks["exercise_levels_1_to_3_identical"] = bool(all(same))
    RESULTS["B2_interactions"] = checks

    # B3 the 10 answers outside the model must not change the estimate (but do change guidance)
    rng = np.random.default_rng(7); max_diff, guid_changed = 0.0, 0
    for _ in range(2000):
        base = dict(age=int(rng.integers(20, 62)), gender=int(rng.integers(0, 2)), family_history=int(rng.integers(0, 2)),
                    faf=int(rng.integers(0, 4)))
        a1 = {**base, **{f: int(rng.choice(list(schema.OPTIONS[f]))) for f in FULL}}
        a2 = {**base, **{f: int(rng.choice(list(schema.OPTIONS[f]))) for f in FULL}}
        p1 = predict(bundle, schema.encode_features(a1))["probabilities"]["BMI_25_plus"]
        p2 = predict(bundle, schema.encode_features(a2))["probabilities"]["BMI_25_plus"]
        max_diff = max(max_diff, abs(p1 - p2))
        guid_changed += guidance.habit_guidance(a1) != guidance.habit_guidance(a2)
    RESULTS["B3_non_model_answers"] = dict(pairs=2000, max_estimate_difference=max_diff, guidance_differed_in=guid_changed)

    # B4 invalid, missing and extreme inputs
    ok = dict(age=30, gender=0, family_history=1, faf=1, **{f: min(schema.OPTIONS[f]) for f in FULL})
    cases = {"age 19 (below range)": {**ok, "age": 19}, "age 62 (above range)": {**ok, "age": 62},
             "age 20.5 (non-integer)": {**ok, "age": 20.5}, "age as text": {**ok, "age": "thirty"},
             "age NaN": {**ok, "age": float("nan")}, "age missing": {k: v for k, v in ok.items() if k != "age"},
             "gender code 2": {**ok, "gender": 2}, "exercise code 4": {**ok, "faf": 4}, "exercise -1": {**ok, "faf": -1},
             "exercise as bool": {**ok, "faf": True}, "family history missing": {k: v for k, v in ok.items() if k != "family_history"},
             "habit code out of range (tue=5)": {**ok, "tue": 5}}
    outcomes = {}
    from assessment import run_assessment
    for name, ans in cases.items():
        try:
            run_assessment(bundle, ans, "typed", 0); outcomes[name] = "ACCEPTED"
        except Exception as e:                                   # noqa: BLE001
            outcomes[name] = f"rejected ({type(e).__name__})"
    RESULTS["B4_invalid_inputs"] = outcomes
    p20 = model_p(20, "Female", "no", 0); p61 = model_p(61, "Male", "yes", 0)
    RESULTS["B4_boundaries"] = dict(age20=p20, age61=p61, age20_5=model_p(20.5, "Female", "no", 0))

    # B5 measured-BMI boundaries (Weight & BMI page)
    bcases = {"BMI 18.49": 18.49, "BMI 18.5": 18.5, "BMI 24.99": 24.99, "BMI 25.0": 25.0, "BMI 29.99": 29.99,
              "BMI 30.0": 30.0, "BMI 34.99": 34.99, "BMI 35": 35.0, "BMI 40": 40.0}
    bout = {k: bmi.category(v)[1] for k, v in bcases.items()}
    invalid = {}
    for label, (h, w) in {"height 119 cm": (119, 70), "height 231 cm": (231, 70), "weight 24 kg": (170, 24),
                          "weight 351 kg": (170, 351), "height 0": (0, 70), "weight NaN": (170, float("nan"))}.items():
        try:
            bmi.bmi(w, h); invalid[label] = "ACCEPTED"
        except bmi.BodyDataError:
            invalid[label] = "rejected"
    RESULTS["B5_bmi"] = dict(categories=bout, invalid=invalid)

    # B6 explanation consistency: signs and exact sums for every grid profile
    bad_sign, max_sum_err = 0, 0.0
    for r in grid:
        g = 1 if r["gender"] == "Male" else 0
        for faf in (0, 1):
            ans = dict(age=r["age"], gender=g, family_history=1 if r["family_history"] == "yes" else 0, faf=faf,
                       **{f: min(schema.OPTIONS[f]) for f in FULL})
            v = schema.encode_features(ans)
            contrib, base = contributions_and_baseline(bundle, v)
            p = predict(bundle, v)["probabilities"]["BMI_25_plus"]
            max_sum_err = max(max_sum_err, abs(base + sum(contrib.values()) - math.log(p / (1 - p))))
            other = schema.encode_features({**ans, "faf": 1 - faf})
            q = predict(bundle, other)["probabilities"]["BMI_25_plus"]
            faf_dir = next(f for f in explain_prediction(bundle, v) if f["feature"] == "faf")["direction"]
            # 'raises' must mean the estimate is above the alternative activity answer
            if (faf_dir == "raises") != (p > q):
                bad_sign += 1
    RESULTS["B6_explanations"] = dict(profiles=len(grid) * 2, activity_direction_mismatches=bad_sign,
                                      max_sum_error_log_odds=max_sum_err)

    # B7 UAE-informed synthetic population: plausibility check under population shift (NOT validation)
    def population(n, p_male, p_fh, p_none, seed):
        r = np.random.default_rng(seed)
        bands = [(20, 24, .14), (25, 34, .34), (35, 44, .28), (45, 54, .16), (55, 61, .08)]   # assumption, see report
        idx = r.choice(len(bands), n, p=[b[2] for b in bands])
        ages = np.array([r.integers(bands[i][0], bands[i][1] + 1) for i in idx])
        male = r.random(n) < p_male; fh = r.random(n) < p_fh; none = r.random(n) < p_none
        X = pd.DataFrame({"Age": ages, "Gender": np.where(male, "Male", "Female"),
                          "family_history_with_overweight": np.where(fh, "yes", "no"), "FAF": np.where(none, 0, 1)})
        return X, bundle["model"].predict_proba(X)[:, 1]
    pop = {}
    for label, pf, pn in (("central (FH 50%, no exercise 50%)", .5, .5), ("FH 30%", .3, .5), ("FH 70%", .7, .5),
                          ("no exercise 30%", .5, .3), ("no exercise 70%", .5, .7)):
        X, p = population(20000, 0.5, pf, pn, 11)
        lv = pd.Series([_level(v) for v in p]).value_counts(normalize=True).to_dict()
        pop[label] = dict(mean_estimate=float(p.mean()), men=float(p[X.Gender == "Male"].mean()),
                          women=float(p[X.Gender == "Female"].mean()), levels={k: float(v) for k, v in lv.items()})
    pop["published_UAE_BMI25"] = dict(men=0.707, women=0.711, population="Emirati nationals aged 18-69, measured",
                                      source="UAE National Health Survey 2017-18 (WHO STEPS), via World Obesity Observatory")
    X, p = population(20000, 0.5, .5, .5, 11)
    pd.concat([X.assign(SYNTHETIC=True), pd.Series(p, name="estimate")], axis=1).head(500).to_csv(
        OUT / "synthetic_uae_population_sample.csv", index=False)
    RESULTS["B7_uae_population"] = pop


# =====================================================================================
# PART C — the dashboard displays what the model computes
# =====================================================================================
def part_c():
    import os
    import tempfile
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    import storage
    rows = []
    for a in ARCHETYPES:
        name, age, g, fh, habits, faf, h, w = a
        tmp = tempfile.mkdtemp()
        st.cache_resource.clear(); os.chdir(ROOT)
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
        at.secrets["app"] = {"dev_auth": True}; at.secrets["database"] = {"url": f"sqlite:///{tmp}/app.db"}
        at.run(); at.button[0].click().run()
        s = storage.UserStore(storage.make_engine(f"sqlite:///{tmp}/app.db"), "dev:test-user-a")
        ans = dict(zip(FULL, habits)); ans.update(age=age, gender=g, family_history=fh, usual_activity_level=faf)
        s.save_profile(ans)
        at.switch_page("app_pages/assessment.py").run()
        next(b for b in at.button if b.label in ("Get my assessment", "Update my assessment")).click().run()
        md = " ".join(m.value for m in at.markdown)
        import ui
        shown = re.search(r"700;color:[^']+'>([^<]+) people like you have BMI", md)
        rng = re.search(r"([Ll]ikely range [^·<]+?) ·", md)
        arrows = re.findall(r"(raises|lowers) the estimate</span> · <b>([^<]+)</b>", md)
        saved = s.get_latest_assessment()
        p = model_p(age, GENDER[g], "yes" if fh else "no", faf)
        lo, hi = B.predict_interval(bundle, age, GENDER[g], "yes" if fh else "no", faf)
        exp = {f["feature_name"]: f["direction"] for f in explain_prediction(bundle, schema.encode_features({**ans, "faf": faf}))}
        guide = [x.value for x in at.subheader if "General guidance" in x.value]
        rows.append(dict(SYNTHETIC=True, profile=name, exceptions=len(at.exception),
                         displayed_headline=shown.group(1) if shown else None,
                         expected_headline=ui.in_ten(p)[0].upper() + ui.in_ten(p)[1:],
                         saved_probability=saved["probabilities"]["BMI_25_plus"], model_probability=p,
                         displayed_range=rng.group(1).strip().lower() if rng else None,
                         expected_range=ui.range_text((lo, hi)),
                         explanation_matches=dict((n, d) for d, n in arrows) == exp,
                         guidance_shown=bool(guide)))
    C = pd.DataFrame(rows); C.to_csv(OUT / "dashboard_vs_model.csv", index=False)
    C["number_ok"] = C.displayed_headline == C.expected_headline
    C["saved_ok"] = (C.saved_probability - C.model_probability).abs() < 1e-12
    C["range_ok"] = C.displayed_range == C.expected_range
    RESULTS["C_dashboard"] = dict(profiles=len(C), all_ok=bool((C.exceptions == 0).all() and C.number_ok.all() and C.saved_ok.all()
                                                                and C.range_ok.all() and C.explanation_matches.all() and C.guidance_shown.all()),
                                  failures=C[~(C.number_ok & C.saved_ok & C.range_ok & C.explanation_matches)].profile.tolist(),
                                  rows=C.to_dict("records"))


if __name__ == "__main__":
    part_a(); print("PART A done", flush=True)
    part_b(); print("PART B done", flush=True)
    part_c(); print("PART C done", flush=True)
    (OUT / "results.json").write_text(json.dumps(RESULTS, indent=1, default=float))
    print(json.dumps({k: v for k, v in RESULTS.items() if k not in ("B1_archetypes",)}, indent=1, default=float)[:6000])
