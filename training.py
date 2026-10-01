"""
training.py — the OFFLINE half. Run once by the team (laptop or Colab), never
by the hosted app.

    python training.py                     # full run: 10 x repeated stratified 5-fold
    python training.py --repeats 2         # quicker run while developing

Outputs
    models/model.pkl              frozen, calibrated model bundle (joblib)
    reports/ablation_results.json machine-readable results
    reports/ablation_results.md   results table for Section 6 of the report
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import scipy
import sklearn
from scipy.stats import wilcoxon
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import (GridSearchCV, RepeatedStratifiedKFold,
                                     StratifiedKFold, train_test_split)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

import schema

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "ObesityDataSet_raw_and_data_sinthetic.csv"
MODEL_PATH = ROOT / "models" / "model.pkl"
REPORT_DIR = ROOT / "reports"
SEED = 42
ORDINAL_INT_COLS = ["fcvc", "ncp", "ch2o", "tue", "faf"]

# Small grid, tuned ONLY inside training folds (nested CV in the ablation).
PARAM_GRID = {
    "rf__max_depth": [None, 12],
    "rf__min_samples_leaf": [1, 3],
}


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _looks_real(raw: pd.DataFrame) -> pd.Series:
    """Heuristic: the original survey answers are whole numbers, while the
    SMOTE-generated synthetic rows carry fractional values in the ordinal
    columns, age, height and weight. A row is tagged 'likely real' only if
    every one of those is a 'clean' survey-style value."""
    def is_int(s):
        return np.isclose(s, np.round(s))
    ok = is_int(raw["Age"])
    for c in ["FCVC", "NCP", "CH2O", "FAF", "TUE"]:
        ok &= is_int(raw[c])
    ok &= np.isclose(raw["Height"], np.round(raw["Height"], 2))
    ok &= np.isclose(raw["Weight"], np.round(raw["Weight"], 1))
    return pd.Series(np.asarray(ok, dtype=bool), index=raw.index)


def load_and_clean(csv_path: str | Path = DATA) -> pd.DataFrame:
    """Steps 1–5 of Stage 0. Returns one row per person with the 14 encoded
    features (columns = schema.FEATURE_ORDER), 'target', and 'likely_real'."""
    raw = pd.read_csv(csv_path)
    n0 = len(raw)
    raw = raw.drop_duplicates().reset_index(drop=True)          # step 2
    print(f"Loaded {n0} rows; {n0 - len(raw)} exact duplicates removed -> {len(raw)}")

    likely_real = _looks_real(raw)                              # step 4
    raw = raw.drop(columns=schema.UCI_DROPPED)                  # step 3

    df = raw.rename(columns=schema.UCI_COLUMN_MAP)
    for col, mapping in schema.RAW_VALUE_TO_CODE.items():        # step 5
        unknown = set(df[col].unique()) - set(mapping)
        if unknown:
            raise ValueError(f"Unexpected values in {col}: {unknown}")
        df[col] = df[col].map(mapping)
    for col in ORDINAL_INT_COLS:
        allowed = sorted(schema.OPTIONS[col])
        df[col] = df[col].round().clip(allowed[0], allowed[-1]).astype(int)
    df["age"] = df["age"].astype(float)

    out = df[schema.FEATURE_ORDER].copy()
    # Route every row through the shared encoder so training and serving
    # are guaranteed to use literally the same code path.
    out = pd.DataFrame([schema.encode_features(r) for r in out.to_dict("records")],
                       columns=schema.FEATURE_ORDER)
    out["target"] = df[schema.UCI_TARGET].values
    out["likely_real"] = likely_real.values
    print(f"Tagged {int(out['likely_real'].sum())} rows as likely-real "
          f"({out['likely_real'].mean():.0%})")
    return out


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
def make_pipeline(features: list[str], n_estimators: int = 300) -> Pipeline:
    nominal = [f for f in features if f in schema.NOMINAL_FEATURES]
    other = [f for f in features if f not in schema.NOMINAL_FEATURES]
    pre = ColumnTransformer(
        [("onehot", OneHotEncoder(categories=[sorted(schema.OPTIONS[f]) for f in nominal],
                                  handle_unknown="ignore", sparse_output=False), nominal),
         ("num", "passthrough", other)],
        verbose_feature_names_out=False,
    )
    rf = RandomForestClassifier(n_estimators=n_estimators, random_state=SEED,
                                class_weight="balanced", n_jobs=-1)
    return Pipeline([("pre", pre), ("rf", rf)])


def _score(y_true, y_pred) -> dict:
    return {"macro_f1": f1_score(y_true, y_pred, average="macro"),
            "balanced_accuracy": balanced_accuracy_score(y_true, y_pred)}


def run_ablation(df: pd.DataFrame, repeats: int = 10, n_estimators: int = 150) -> dict:
    """Trains M0–M5 on identical repeated stratified 5-fold splits of the
    training data, tuning hyperparameters only inside each training fold
    (nested CV). Returns per-model fold scores and summary statistics, plus
    the paired Wilcoxon signed-rank test for M4 vs M5."""
    X, y = df[schema.FEATURE_ORDER], df["target"]
    outer = RepeatedStratifiedKFold(n_splits=5, n_repeats=repeats, random_state=SEED)
    splits = list(outer.split(X, y))
    results: dict = {}
    for name, feats in schema.ABLATION_GROUPS.items():
        t0 = time.time()
        f1s, baccs = [], []
        for tr, te in splits:
            if not feats:
                m = DummyClassifier(strategy="most_frequent").fit(X.iloc[tr], y.iloc[tr])
                pred = m.predict(X.iloc[te])
            else:
                inner = StratifiedKFold(3, shuffle=True, random_state=SEED)
                gs = GridSearchCV(make_pipeline(feats, n_estimators), PARAM_GRID,
                                  scoring="f1_macro", cv=inner, n_jobs=1)
                gs.fit(X.iloc[tr][feats], y.iloc[tr])
                pred = gs.predict(X.iloc[te][feats])
            s = _score(y.iloc[te], pred)
            f1s.append(s["macro_f1"])
            baccs.append(s["balanced_accuracy"])
        results[name] = {
            "description": schema.ABLATION_DESCRIPTIONS[name],
            "features": feats,
            "macro_f1": f1s, "balanced_accuracy": baccs,
            "macro_f1_mean": float(np.mean(f1s)), "macro_f1_std": float(np.std(f1s)),
            "bacc_mean": float(np.mean(baccs)), "bacc_std": float(np.std(baccs)),
        }
        print(f"{name}: Macro-F1 {np.mean(f1s):.3f} ± {np.std(f1s):.3f} | "
              f"BAcc {np.mean(baccs):.3f}  ({time.time() - t0:.0f}s)")

    tests = {}
    for metric in ["macro_f1", "balanced_accuracy"]:
        a, b = np.array(results["M4"][metric]), np.array(results["M5"][metric])
        stat, p = wilcoxon(b, a, alternative="two-sided")
        tests[metric] = {"statistic": float(stat), "p_value": float(p),
                         "median_diff_M5_minus_M4": float(np.median(b - a)),
                         "n_pairs": int(len(a))}
    return {"models": results, "wilcoxon_M4_vs_M5": tests,
            "n_splits": len(splits), "repeats": repeats}


def tune_final(df: pd.DataFrame) -> dict:
    """Select hyperparameters for M5 using CV on the training set only."""
    gs = GridSearchCV(make_pipeline(schema.FEATURE_ORDER), PARAM_GRID,
                      scoring="f1_macro", cv=StratifiedKFold(5, shuffle=True, random_state=SEED),
                      n_jobs=1)
    gs.fit(df[schema.FEATURE_ORDER], df["target"])
    print(f"Selected params: {gs.best_params_} (CV Macro-F1 {gs.best_score_:.3f})")
    return gs.best_params_


def train_final_model(df: pd.DataFrame, params: dict | None = None) -> CalibratedClassifierCV:
    """Steps 7–8: fit M5 on all training data and calibrate its probabilities.
    ensemble=False -> one forest fitted on all the data plus a sigmoid
    calibrator learnt from cross-validated predictions. That single forest is
    what explain.py hands to SHAP."""
    pipe = make_pipeline(schema.FEATURE_ORDER)
    if params:
        pipe.set_params(**params)
    model = CalibratedClassifierCV(pipe, method="sigmoid", cv=5, ensemble=False)
    model.fit(df[schema.FEATURE_ORDER], df["target"])
    return model


def evaluate(model, df: pd.DataFrame) -> dict:
    pred = model.predict(df[schema.FEATURE_ORDER])
    s = _score(df["target"], pred)
    cm = confusion_matrix(df["target"], pred, labels=schema.CATEGORY_LABELS)
    return {**{k: float(v) for k, v in s.items()}, "n": int(len(df)),
            "confusion_matrix": cm.tolist(), "labels": schema.CATEGORY_LABELS}


def save_model(model, path: str | Path, version: str, extra: dict | None = None) -> None:
    bundle = {
        "model": model,
        "version": version,
        "trained_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "feature_order": list(schema.FEATURE_ORDER),
        "category_labels": list(schema.CATEGORY_LABELS),
        "library_versions": {"python": platform.python_version(),
                             "scikit-learn": sklearn.__version__,
                             "numpy": np.__version__, "pandas": pd.__version__,
                             "scipy": scipy.__version__},
        **(extra or {}),
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path, compress=3)
    print(f"Saved {path} (version {version})")


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def write_report(ablation: dict, test_all: dict, test_real: dict | None,
                 params: dict, version: str) -> None:
    REPORT_DIR.mkdir(exist_ok=True)
    (REPORT_DIR / "ablation_results.json").write_text(json.dumps(
        {"ablation": ablation, "test": test_all, "test_real_only": test_real,
         "params": params, "model_version": version}, indent=2, default=str))

    L = [f"# Results — model {version}\n",
         f"Repeated stratified 5-fold CV ({ablation['repeats']} repeats = "
         f"{ablation['n_splits']} folds) on the training split; hyperparameters "
         "tuned inside each training fold only.\n",
         "| Model | Features | Macro-F1 (mean ± sd) | Balanced accuracy (mean ± sd) |",
         "|---|---|---|---|"]
    for name, r in ablation["models"].items():
        L.append(f"| {name} | {r['description']} | {r['macro_f1_mean']:.3f} ± "
                 f"{r['macro_f1_std']:.3f} | {r['bacc_mean']:.3f} ± {r['bacc_std']:.3f} |")
    L.append("\n## M4 vs M5 — paired Wilcoxon signed-rank test\n")
    L.append("| Metric | Median difference (M5 − M4) | W | p-value |\n|---|---|---|---|")
    for m, t in ablation["wilcoxon_M4_vs_M5"].items():
        L.append(f"| {m} | {t['median_diff_M5_minus_M4']:+.4f} | {t['statistic']:.1f} | "
                 f"{t['p_value']:.2e} |")
    L.append("\nCaveat: CV folds share training data, so fold scores are not fully "
             "independent; the p-value should be read as indicative, not exact.\n")
    L.append(f"## Final model (M5) on held-out test set\n\nSelected parameters: `{params}`\n")
    L.append("| Test slice | n | Macro-F1 | Balanced accuracy |\n|---|---|---|---|")
    L.append(f"| All test rows | {test_all['n']} | {test_all['macro_f1']:.3f} | "
             f"{test_all['balanced_accuracy']:.3f} |")
    if test_real:
        L.append(f"| Likely-real rows only | {test_real['n']} | {test_real['macro_f1']:.3f} | "
                 f"{test_real['balanced_accuracy']:.3f} |")
    L.append("\n### Confusion matrix (all test rows; rows = true, columns = predicted)\n")
    short = ["Insuf", "Normal", "OW-I", "OW-II", "Ob-I", "Ob-II", "Ob-III"]
    L.append("| | " + " | ".join(short) + " |")
    L.append("|---" * (len(short) + 1) + "|")
    for lab, row in zip(short, test_all["confusion_matrix"]):
        L.append(f"| **{lab}** | " + " | ".join(str(v) for v in row) + " |")
    (REPORT_DIR / "ablation_results.md").write_text("\n".join(L) + "\n")
    print(f"Wrote {REPORT_DIR / 'ablation_results.md'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--skip-ablation", action="store_true")
    args = ap.parse_args()

    df = load_and_clean(DATA)
    train, test = train_test_split(df, test_size=0.2, stratify=df["target"],
                                   random_state=SEED)                       # step 6
    print(f"Train {len(train)} / test {len(test)}")

    ablation = (run_ablation(train, repeats=args.repeats) if not args.skip_ablation
                else {"models": {}, "wilcoxon_M4_vs_M5": {}, "n_splits": 0, "repeats": 0})
    params = tune_final(train)
    model = train_final_model(train, params)                                # steps 7–8

    test_all = evaluate(model, test)                                        # step 9
    real = test[test["likely_real"]]
    test_real = evaluate(model, real) if len(real) >= 20 else None
    print(f"Test Macro-F1 {test_all['macro_f1']:.3f}, BAcc {test_all['balanced_accuracy']:.3f}")
    if test_real:
        print(f"Real-only test (n={test_real['n']}): Macro-F1 {test_real['macro_f1']:.3f}")

    save_model(model, MODEL_PATH, args.version,
               extra={"params": params, "test_metrics": {k: test_all[k] for k in
                                                         ("macro_f1", "balanced_accuracy")}})
    if ablation["models"]:
        write_report(ablation, test_all, test_real, params, args.version)


if __name__ == "__main__":
    main()
