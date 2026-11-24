"""
uae_context.py — Stage 11. A static lookup into data/uae_context.csv.
Never fetched live, never combined with the model's output.
"""
# ---------------------------------------------------------------------------
# WHAT THIS FILE DOES (in plain words)
#
# Looks up one number: how common OBESITY (BMI of 30 or more) is among UAE
# residents of a chosen age group, gender and nationality. The numbers come
# from the UAE Federal Competitiveness and Statistics Centre (FCSC) open data
# (2021 figures), saved in data/uae_context.csv. They are typed into that file
# once, never downloaded while the app runs, and never mixed into the model.
#
# WHY: it gives local context. The model learned from Latin American survey
# data, so this page shows what the picture looks like in the UAE.
# Note the threshold: this page is BMI 30+ (obesity); the assessment is
# BMI 25+ (overweight and obesity), so the two numbers can't be compared directly.
#
# WHO USES THIS FILE
#   - app_pages/uae_context.py (the "Obesity in the UAE" page).
#   - tests/test_app_smoke.py checks that a sourced figure is shown and that
#     the fallback to broader groups works.
# ---------------------------------------------------------------------------
from __future__ import annotations

from pathlib import Path

import pandas as pd

# Where the figures are stored (data/uae_context.csv, next to this file).
PATH = Path(__file__).parent / "data" / "uae_context.csv"
# The choices offered in the page's three drop-down lists.
AGE_BANDS = ["18-29", "30-44", "45-59", "60+"]
GENDERS = ["Female", "Male", "All"]
NATIONALITY_GROUPS = ["Emirati", "Non-Emirati", "All"]


# Reads the CSV file into a table.
def load_table(path: Path = PATH) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"age_band": str})
    # Turns the percentage column into numbers; an empty cell becomes "missing".
    df["prevalence_pct"] = pd.to_numeric(df["prevalence_pct"], errors="coerce")
    return df


def lookup(age_band: str, gender: str, nationality_group: str,
           table: pd.DataFrame | None = None) -> dict | None:
    """Most specific published figure available, falling back to 'All'
    for gender, then nationality, then age band. None if nothing filled in."""
    # Tests can pass in their own small table; normally the CSV file is read.
    t = load_table() if table is None else table
    # Ignore rows whose figure hasn't been filled in.
    t = t.dropna(subset=["prevalence_pct"])
    # Try the most specific group first, then broader ones: drop gender, then
    # nationality, then age. The first group that has a published figure wins.
    for a, g, n in [(age_band, gender, nationality_group), (age_band, "All", nationality_group),
                    (age_band, gender, "All"), (age_band, "All", "All"),
                    ("All", gender, nationality_group), ("All", "All", nationality_group),
                    ("All", gender, "All"), ("All", "All", "All")]:
        hit = t[(t.age_band == a) & (t.gender == g) & (t.nationality_group == n)]
        if len(hit):
            r = hit.iloc[0].to_dict()
            # Remember which group was actually matched, so the page can say
            # "women aged 30-44" or "people aged 30-44" honestly.
            r["matched_on"] = {"age_band": a, "gender": g, "nationality_group": n}
            return r
    # No figure at all: the page shows "UAE figures haven't been added yet".
    return None
