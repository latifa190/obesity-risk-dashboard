"""Shared data loading for the model audit (does not modify the project).

Loads the UCI file exactly as the project does (same encoder), WITHOUT the
age filter, and adds:
  level      0..6 ordinal weight level (Insufficient .. Obesity III)
  band       4 groups: 0 under, 1 healthy, 2 overweight (I+II), 3 obese (I-III)
  likely_real  project heuristic (whole-number survey answers)
  raw numeric columns (unrounded) for SMOTE parent detection
  parent_a/parent_b  for synthetic rows: the two real rows of the same class whose
             connecting segment passes closest to the synthetic row (SMOTE creates
             x + u * (neighbour - x)), plus fit quality
"""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
import schema  # noqa: E402
schema.AGE_MIN = 14  # load every row; filter per experiment
import training as T  # noqa: E402

LEVELS = schema.CATEGORY_LABELS  # ordered Insufficient .. Obesity III
BAND_OF_LEVEL = np.array([0, 1, 2, 2, 3, 3, 3])
NUM_RAW = ["Age", "Height", "Weight", "FCVC", "NCP", "CH2O", "FAF", "TUE"]
CACHE = Path(__file__).with_name("data_cache.pkl")


def _parents(raw: pd.DataFrame, real: np.ndarray) -> pd.DataFrame:
    X = raw[NUM_RAW].to_numpy(float)
    X = (X - X[real].mean(0)) / X[real].std(0)
    out = pd.DataFrame(index=raw.index, columns=["parent_a", "parent_b", "seg_dist", "nn_real_dist", "u"], dtype=float)
    y = raw["NObeyesdad"].to_numpy()
    for c in np.unique(y):
        R = np.where(real & (y == c))[0]
        S = np.where(~real & (y == c))[0]
        if len(S) == 0:
            continue
        A, B = X[R][:, None, :], X[R][None, :, :]          # all real pairs of this class
        for s in S:
            p = X[s]
            d = B - A                                       # (r, r, f)
            dd = (d * d).sum(-1)
            with np.errstate(invalid="ignore", divide="ignore"):
                u = np.clip(((p - A) * d).sum(-1) / dd, 0, 1)
            u = np.where(dd == 0, 0, u)
            proj = A + u[..., None] * d
            dist = np.sqrt(((proj - p) ** 2).sum(-1))
            np.fill_diagonal(dist, np.inf) if len(R) > 1 else None
            i, j = np.unravel_index(np.argmin(dist), dist.shape)
            out.loc[raw.index[s]] = [R[i], R[j], dist[i, j], np.sqrt(((X[R] - p) ** 2).sum(-1)).min(), u[i, j]]
    return out


def load() -> pd.DataFrame:
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    df = T.load_and_clean(T.DATA)
    raw = pd.read_csv(T.DATA).drop_duplicates().reset_index(drop=True)
    assert len(raw) == len(df), (len(raw), len(df))
    assert (raw["NObeyesdad"].values == df["target"].values).all()
    df["level"] = [LEVELS.index(t) for t in df["target"]]
    df["band"] = BAND_OF_LEVEL[df["level"]]
    for c in NUM_RAW:
        df["raw_" + c] = raw[c].values
    df["bmi"] = raw["Weight"] / raw["Height"] ** 2
    real = df["likely_real"].to_numpy(bool)
    par = _parents(raw, real)
    df = pd.concat([df, par.reset_index(drop=True)], axis=1)
    df.to_pickle(CACHE)
    return df


FEATURES = schema.FEATURE_ORDER
DEMOGRAPHIC = ["age", "gender", "family_history"]
HABITS = [f for f in FEATURES if f not in DEMOGRAPHIC]
CATEGORICAL = ["caec", "calc", "mtrans"]  # nominal-ish; others binary or ordinal

if __name__ == "__main__":
    d = load()
    syn = d[~d.likely_real]
    print("rows", len(d), "real", int(d.likely_real.sum()))
    print("segment distance (synthetic to best real parent pair), standardised units:")
    print(syn.seg_dist.describe().round(3).to_dict())
    print("nearest real row distance:", syn.nn_real_dist.describe().round(3).to_dict())
    # typical real-real nearest-neighbour distance, for scale
    from sklearn.neighbors import NearestNeighbors
    Xr = d.loc[d.likely_real, ["raw_" + c for c in NUM_RAW]].to_numpy(float)
    Xr = (Xr - Xr.mean(0)) / Xr.std(0)
    nn = NearestNeighbors(n_neighbors=2).fit(Xr).kneighbors(Xr)[0][:, 1]
    print("real-to-real nearest distance median", round(float(np.median(nn)), 3))
    print("BMI check: labels vs BMI band agreement",
          float(np.mean(np.digitize(d.bmi, [18.5, 25, 30]) == d.band)))
    print("fractional age share: real", float((d.age[d.likely_real] % 1 != 0).mean()),
          "synthetic", float((d.age[~d.likely_real] % 1 != 0).mean()))
    print("distinct real parents used per class:")
    for c, g in syn.groupby("target"):
        print(" ", c, len(g), "synthetic from", len(set(g.parent_a) | set(g.parent_b)), "real rows")
