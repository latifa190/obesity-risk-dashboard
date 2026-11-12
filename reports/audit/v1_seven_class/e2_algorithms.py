"""E2 — Alternative algorithms under the trustworthy protocol (real-only test folds, 5x4 CV).

Target: 4 bands (under / healthy / overweight / obese). Each candidate is trained two ways:
  real  — real training rows only (no synthetic data)
  decon — real training rows + synthetic rows not derived from any test person
"""
from pathlib import Path
RESULTS = Path(__file__).with_name("results")
import json, sys
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from data import load, FEATURES, DEMOGRAPHIC
from harness import run, show, strip, corrected_ttest
import models as M


class OrdinalFH(BaseEstimator, ClassifierMixin):
    """Frank & Hall (2001) ordinal classifier: one binary model per threshold y > k."""
    def __init__(self, base):
        self.base = base

    def fit(self, X, y):
        self.classes_ = np.unique(y)
        self.models_ = [clone(self.base).fit(X, (y > k).astype(int)) for k in self.classes_[:-1]]
        return self

    def predict_proba(self, X):
        gt = np.column_stack([m.predict_proba(X)[:, 1] for m in self.models_])  # P(y > k)
        gt = np.minimum.accumulate(gt, axis=1)  # enforce monotone
        P = np.column_stack([1 - gt[:, 0]] + [gt[:, i - 1] - gt[:, i] for i in range(1, gt.shape[1])] + [gt[:, -1]])
        P = np.clip(P, 1e-6, 1)
        return P / P.sum(1, keepdims=True)


CANDIDATES = {
    "majority": M.majority,
    "demographics LR": lambda: M.logreg(DEMOGRAPHIC),
    "LR (C=1)": lambda: M.logreg(C=1.0),
    "LR (C=0.1)": lambda: M.logreg(C=0.1),
    "LR (C=0.1) unweighted": lambda: M.logreg(C=0.1, balanced=False),
    "ordinal LR (C=0.1)": lambda: OrdinalFH(M.logreg(C=0.1, balanced=False)),
    "decision tree (depth 4)": M.tree,
    "RF v1.2 (current)": M.rf_v12,
    "RF regularised (leaf 10, depth 8)": lambda: M.rf_v12(min_samples_leaf=10, max_depth=8),
    "extra trees (leaf 5)": lambda: M.extra(leaf=5),
    "hist gradient boosting": M.hgb,
    "SVM RBF": M.svm,
    "kNN (k=25)": M.knn,
    "categorical naive Bayes": M.nb,
    "MLP (32)": M.mlp,
}

df = load()
modes = sys.argv[1:] or ["real", "decon"]
res = {}
for mode in modes:
    for name, f in CANDIDATES.items():
        feats = DEMOGRAPHIC if name.startswith("demographics") else FEATURES
        r = run(df, f, mode=mode, target="band", features=feats, name=f"{name} [{mode}]")
        show(r); res[f"{name} [{mode}]"] = r

n_test = int(df.likely_real.sum() / 5); n_train = int(df.likely_real.sum() * 4 / 5)
tests = []
for mode in modes:
    base = res[f"RF v1.2 (current) [{mode}]"]; demo = res[f"demographics LR [{mode}]"]
    for name in CANDIDATES:
        r = res[f"{name} [{mode}]"]
        for ref_name, ref in (("RF v1.2", base), ("demographics LR", demo)):
            for key in ("macro_f1", "qwk", "log_loss", "auc_bmi25"):
                d, p = corrected_ttest(ref, r, key, n_train, n_test)
                tests.append(dict(mode=mode, model=name, vs=ref_name, key=key, diff=d, p=p))
json.dump({"results": {k: strip(v) for k, v in res.items()}, "tests": tests},
          open(fstr(RESULTS / "e2_{'_'.join(modes)}.json"), "w"), indent=1, default=float)
