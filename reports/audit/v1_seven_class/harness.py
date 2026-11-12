"""Evaluation harness: repeated stratified K-fold over the REAL rows.

Test folds contain real survey respondents only. Training sets:
  all    every other row, including synthetic rows made from test people (contaminated)
  decon  real training rows + synthetic rows whose BOTH traced parents are in training
  real   real training rows only
Metrics are computed on pooled out-of-fold predictions (one per real row per repeat),
then averaged over repeats; per-fold scores are kept for corrected paired t-tests.
"""
from __future__ import annotations
import math, time
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import (accuracy_score, f1_score, balanced_accuracy_score, cohen_kappa_score,
                             log_loss, roc_auc_score, matthews_corrcoef)
from data import load, FEATURES, BAND_OF_LEVEL

K, REPEATS = 5, 4
BANDS = ["Under", "Healthy", "Overweight", "Obese"]


def folds(df, repeats=REPEATS, k=K, seed=0):
    real = np.where(df.likely_real)[0]
    out = []
    for r in range(repeats):
        skf = StratifiedKFold(k, shuffle=True, random_state=seed + r)
        for f, (_, te) in enumerate(skf.split(real, df.band.values[real])):
            out.append((r, f, real[te]))
    return out


def train_index(df, test_idx, mode):
    test = np.zeros(len(df), bool); test[test_idx] = True
    real = df.likely_real.values
    if mode == "real":
        keep = real & ~test
    elif mode == "all":
        keep = ~test
    elif mode == "decon":
        pa, pb = df.parent_a.values, df.parent_b.values
        bad = np.zeros(len(df), bool)
        syn = ~real
        bad[syn] = test[pa[syn].astype(int)] | test[pb[syn].astype(int)]
        keep = ~test & ~bad
    else:
        raise ValueError(mode)
    return np.where(keep)[0]


def ece(conf, correct, bins=10):
    edges = np.linspace(0, 1, bins + 1); e = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            e += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(e)


def band_metrics(y, P):
    """y: true band 0..3; P: (n,4) probabilities."""
    P = np.clip(P, 1e-9, 1); P = P / P.sum(1, keepdims=True)
    pred = P.argmax(1); onehot = np.eye(4)[y]
    above = (y >= 2).astype(int); p_above = P[:, 2:].sum(1)
    pred_above = (pred >= 2).astype(int)
    return dict(acc=accuracy_score(y, pred), macro_f1=f1_score(y, pred, average="macro", labels=range(4)),
                bacc=balanced_accuracy_score(y, pred), mcc=matthews_corrcoef(y, pred),
                qwk=cohen_kappa_score(y, pred, weights="quadratic"),
                log_loss=log_loss(y, P, labels=range(4)), brier=float(((P - onehot) ** 2).sum(1).mean()),
                ece=ece(P.max(1), pred == y),
                auc_bmi25=roc_auc_score(above, p_above),
                sens_bmi25=float(pred_above[above == 1].mean()), spec_bmi25=float(1 - pred_above[above == 0].mean()),
                brier_bmi25=float(((p_above - above) ** 2).mean()))


def level_metrics(y, P):
    pred = P.argmax(1)
    return dict(acc7=accuracy_score(y, pred), macro_f1_7=f1_score(y, pred, average="macro", labels=range(7)),
                qwk7=cohen_kappa_score(y, pred, weights="quadratic"), mae7=float(np.abs(pred - y).mean()))


def to_matrix(model, P, n_out):
    """Probabilities in a fixed column order 0..n_out-1 even if a class was absent in training."""
    M = np.zeros((P.shape[0], n_out))
    for j, c in enumerate(model.classes_):
        M[:, int(c)] = P[:, j]
    return M


def run(df, make_model, mode="decon", target="level", features=FEATURES, train_filter=None,
        test_filter=None, fold_list=None, transform=None, name=""):
    """make_model() -> unfitted sklearn classifier taking df[features]. target 'level' (7) or 'band' (4)."""
    fold_list = fold_list or folds(df)
    n_out = 7 if target == "level" else 4
    oof = {r: np.full((len(df), n_out), np.nan) for r in {f[0] for f in fold_list}}
    per_fold, t0, n_train = [], time.time(), []
    for r, f, te in fold_list:
        tr = train_index(df, te, mode)
        if train_filter is not None:
            tr = tr[train_filter(df.iloc[tr]).values]
        Xtr, Xte = df.iloc[tr][features], df.iloc[te][features]
        if transform:
            Xtr, Xte = transform(Xtr), transform(Xte)
        m = make_model().fit(Xtr, df.iloc[tr][target].values)
        P = to_matrix(m, m.predict_proba(Xte), n_out)
        oof[r][te] = P
        n_train.append(len(tr))
        Pb = P if target == "band" else P @ np.eye(4)[BAND_OF_LEVEL]
        per_fold.append(band_metrics(df.band.values[te], Pb))
    res = {"name": name, "mode": mode, "target": target, "seconds": time.time() - t0,
           "mean_train_rows": float(np.mean(n_train)), "per_fold": per_fold, "pooled": [], "oof": oof}
    real = np.where(df.likely_real)[0]
    sel = real if test_filter is None else real[test_filter(df.iloc[real]).values]
    for r, P in oof.items():
        Pr = P[sel]
        Pb = Pr if target == "band" else Pr @ np.eye(4)[BAND_OF_LEVEL]
        m = band_metrics(df.band.values[sel], Pb)
        if target == "level":
            m.update(level_metrics(df.level.values[sel], Pr))
        res["pooled"].append(m)
    res["summary"] = {k: (float(np.mean([p[k] for p in res["pooled"]])), float(np.std([p[k] for p in res["pooled"]])))
                      for k in res["pooled"][0]}
    return res


def corrected_ttest(a, b, key, n_train, n_test):
    """Nadeau & Bengio (2003) corrected resampled t-test on per-fold scores (b - a)."""
    d = np.array([y[key] for y in b["per_fold"]]) - np.array([x[key] for x in a["per_fold"]])
    J = len(d); v = d.var(ddof=1)
    if v == 0:
        return float(d.mean()), 1.0
    t = d.mean() / math.sqrt((1 / J + n_test / n_train) * v)
    return float(d.mean()), float(2 * stats.t.sf(abs(t), J - 1))


def show(res, keys=("acc", "macro_f1", "bacc", "qwk", "log_loss", "brier", "ece", "auc_bmi25")):
    s = res["summary"]
    extra = "  ".join(f"{k}={s[k][0]:.3f}" for k in ("acc7", "macro_f1_7") if k in s)
    print(f"{res['name']:<42} " + "  ".join(f"{k}={s[k][0]:.3f}" for k in keys) + ("  " + extra if extra else "")
          + f"  [{res['seconds']:.0f}s, train≈{res['mean_train_rows']:.0f}]", flush=True)


def strip(res):
    r = dict(res); r.pop("oof", None); return r
