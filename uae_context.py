"""
uae_context.py — Stage 11. A static lookup into data/uae_context.csv.
Never fetched live, never combined with the model's output.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

PATH = Path(__file__).parent / "data" / "uae_context.csv"
AGE_BANDS = ["18-29", "30-44", "45-59", "60+"]
GENDERS = ["Female", "Male", "All"]
NATIONALITY_GROUPS = ["Emirati", "Non-Emirati", "All"]


def load_table(path: Path = PATH) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"age_band": str})
    df["prevalence_pct"] = pd.to_numeric(df["prevalence_pct"], errors="coerce")
    return df


def lookup(age_band: str, gender: str, nationality_group: str,
           table: pd.DataFrame | None = None) -> dict | None:
    """Most specific published figure available, falling back to 'All'
    for gender, then nationality, then age band. None if nothing filled in."""
    t = load_table() if table is None else table
    t = t.dropna(subset=["prevalence_pct"])
    for a, g, n in [(age_band, gender, nationality_group), (age_band, "All", nationality_group),
                    (age_band, gender, "All"), (age_band, "All", "All"),
                    ("All", gender, nationality_group), ("All", "All", nationality_group),
                    ("All", gender, "All"), ("All", "All", "All")]:
        hit = t[(t.age_band == a) & (t.gender == g) & (t.nationality_group == n)]
        if len(hit):
            r = hit.iloc[0].to_dict()
            r["matched_on"] = {"age_band": a, "gender": g, "nationality_group": n}
            return r
    return None
