"""
bmi.py — measured body status, kept separate from the habit model.

The risk model never sees height, weight or BMI (its labels are BMI groups,
so they would make it circular). This module only CALCULATES BMI from what the
user enters and compares it, side by side, with the group the user's habits
resemble. Nothing here is fed back into the model.

Pure functions only (no Streamlit, no database) so every rule is unit-tested.
"""
# ---------------------------------------------------------------------------
# WHAT THIS FILE DOES (in plain words)
#
# Everything about the user's OWN measurements lives here:
#   * validate_height(), validate_weight()  refuse impossible values
#   * bmi()                                 weight (kg) / height (m) squared
#   * category()                            WHO name for a BMI (Healthy, Overweight...)
#   * healthy_weight_range()                the kg range that gives a healthy BMI
#   * trend(), trend_sentence()             is the weight going up, down, or unclear?
#   * parse_weights()                       reads a weight file the user uploads
#
# WHY IT IS SEPARATE FROM THE MODEL
#   The model predicts "BMI of 25 or more". If it could see height and weight
#   it would just recalculate BMI and learn nothing useful ("circular").
#   So BMI is only shown to the user on its own page, never given to the model.
#
# "PURE FUNCTIONS" means: no screen drawing and no database here. Each function
# takes values in and gives values back, which makes them easy to test
# (tests/test_bmi.py has 18 tests for this file).
#
# WHO USES THIS FILE
#   - app_pages/weight.py  (the Weight & BMI page) uses almost everything here.
#   - ui.py                (Shreya) uses bmi(), category() and healthy_weight_range()
#                          for the BMI tile on the Home page.
#   - storage.py           (Sara) uses validate_height()/validate_weight() again
#                          before saving, as a second safety check.
#   - reports/model_testing/run_model_tests.py checks the BMI categories.
#   It borrows _parse_date() from activity.py so weight files accept the same
#   date formats as activity files.
# ---------------------------------------------------------------------------
from __future__ import annotations

import csv              # reads the uploaded weight file
import datetime as dt   # dates
import io               # treat text as a file for csv
import math             # math.inf (infinity) and math.isfinite

from scipy import stats  # statistics library: straight-line fit and t-values for the trend

# Adult BMI categories (WHO / CDC). They are not valid for people under 20:
# CDC uses age- and sex-specific percentiles for ages 2-19.
# (That's why the Weight & BMI page is switched off for anyone under 20.)
MIN_AGE = 20
HEIGHT_RANGE_CM = (120.0, 230.0)   # anything outside is almost certainly a typo
WEIGHT_RANGE_KG = (25.0, 350.0)
HEALTHY_BMI = (18.5, 25.0)         # WHO healthy range: 18.5 up to (not including) 25

# (upper bound, key, label). Keys map onto the app's weight-group colours.
# Read it as: "below 18.5 is Underweight, below 25 is Healthy weight, ..."
CATEGORIES = [
    (18.5, "under", "Underweight"),
    (25.0, "healthy", "Healthy weight"),
    (30.0, "over", "Overweight"),
    (35.0, "obese1", "Obesity (level 1)"),
    (40.0, "obese2", "Obesity (level 2)"),
    (math.inf, "obese3", "Obesity (level 3)"),
]
# Links each category to a colour already defined in ui.py (GROUP_COLOR), so
# the BMI card uses the same colours as the rest of the app.
COLOR_GROUP = {"under": "Insufficient_Weight", "healthy": "Normal_Weight", "over": "Overweight_Level_II",
               "obese1": "Obesity_Type_I", "obese2": "Obesity_Type_II", "obese3": "Obesity_Type_III"}

# Trend rule (chosen by simulation, see the report): readings from the last
# 8 weeks; at least 4 readings spanning at least 21 days; a direction is only
# stated when the 95% confidence interval of the weekly slope excludes zero.
# WHY so strict: weight naturally moves up and down from day to day (water,
# meals). Without this rule, two readings could show a "drop" that isn't real.
TREND_WINDOW_DAYS = 56          # only weigh-ins from the last 8 weeks count
MIN_READINGS = 4                # need at least 4 weigh-ins...
MIN_SPAN_DAYS = 21              # ...spread over at least 3 weeks
FAST_LOSS_KG_PER_WEEK = 1.0   # CDC describes ~0.5-0.9 kg (1-2 lb) a week as gradual and steady
STALE_DAYS = 30                 # latest weigh-in older than this -> ask for a new one


class BodyDataError(ValueError):
    """A height or weight outside the plausible range."""
    # Our own error type, so the pages can catch it and show the message
    # (e.g. "Weight must be between 25 and 350 kg") instead of crashing.


def validate_height(height_cm) -> float:
    # Accept only a real number between 120 and 230 cm.
    try:
        h = float(height_cm)            # letters or empty values fail here
    except (TypeError, ValueError):
        raise BodyDataError("Height must be a number in centimetres")
    if not math.isfinite(h) or not HEIGHT_RANGE_CM[0] <= h <= HEIGHT_RANGE_CM[1]:
        raise BodyDataError(f"Height must be between {HEIGHT_RANGE_CM[0]:.0f} and {HEIGHT_RANGE_CM[1]:.0f} cm")
    return h


def validate_weight(weight_kg) -> float:
    # Accept only a real number between 25 and 350 kg.
    try:
        w = float(weight_kg)
    except (TypeError, ValueError):
        raise BodyDataError("Weight must be a number in kilograms")
    if not math.isfinite(w) or not WEIGHT_RANGE_KG[0] <= w <= WEIGHT_RANGE_KG[1]:
        raise BodyDataError(f"Weight must be between {WEIGHT_RANGE_KG[0]:.0f} and {WEIGHT_RANGE_KG[1]:.0f} kg")
    return w


def bmi(weight_kg: float, height_cm: float) -> float:
    # BMI = weight in kg / (height in metres x height in metres).
    # Both values are checked first, so a typo can't produce a silly BMI.
    h = validate_height(height_cm) / 100     # cm -> metres
    return validate_weight(weight_kg) / (h * h)


def category(b: float) -> tuple[str, str]:
    """(key, label) for an adult BMI value."""
    # Walk down the CATEGORIES list and return the first band the BMI is below.
    for upper, key, label in CATEGORIES:
        if b < upper:
            return key, label
    return CATEGORIES[-1][1], CATEGORIES[-1][2]


def healthy_weight_range(height_cm: float) -> tuple[float, float]:
    # The BMI formula turned around: which weights give BMI 18.5 to 24.9 at
    # this height? Shown as the "Healthy weight for your height" card and the
    # green band on the weight chart.
    h = validate_height(height_cm) / 100
    return HEALTHY_BMI[0] * h * h, (HEALTHY_BMI[1] - 0.1) * h * h


def is_adult(age) -> bool:
    # True for 20 and over. Missing or non-numeric ages count as "not adult",
    # so the BMI page stays switched off rather than guessing.
    try:
        return float(age) >= MIN_AGE
    except (TypeError, ValueError):
        return False


# ---- trend -------------------------------------------------------------------
def trend(readings: list[dict], today: dt.date) -> dict:
    """Weekly weight trend from {date, weight_kg} readings.

    status: 'not_enough' | 'down' | 'up' | 'unclear'. A direction is only
    reported when the 95% interval of the slope excludes zero, so normal
    day-to-day fluctuation is not mistaken for progress or a setback.
    """
    # HOW IT WORKS, simply:
    #   1. Keep only weigh-ins from the last 8 weeks.
    #   2. If there are fewer than 4, or they cover less than 21 days -> "not_enough".
    #   3. Otherwise draw the straight line that best fits the points
    #      (linear regression). Its slope = kg gained or lost per week.
    #   4. Work out the 95% range for that slope (how sure we are).
    #      - whole range below 0 -> "down"    - whole range above 0 -> "up"
    #      - range includes 0     -> "unclear" (could be no change at all)
    #   An odd reading (an outlier) isn't removed; it makes the range wider,
    #   so the answer becomes "unclear" rather than a false trend.
    start = today - dt.timedelta(days=TREND_WINDOW_DAYS)
    pts = sorted((r for r in readings if start <= r["date"] <= today), key=lambda r: r["date"])
    # Start with a "not enough data" answer; it's filled in below if possible.
    out = {"status": "not_enough", "n": len(pts), "span_days": 0, "slope": None, "low": None, "high": None,
           "change_4w": None, "window_start": start, "fast_loss": False, "points": pts}
    if pts:
        out["span_days"] = (pts[-1]["date"] - pts[0]["date"]).days   # first to last weigh-in
    if len(pts) < MIN_READINGS or out["span_days"] < MIN_SPAN_DAYS:
        return out
    x = [(p["date"] - pts[0]["date"]).days for p in pts]   # days since the first weigh-in
    y = [float(p["weight_kg"]) for p in pts]                # the weights
    r = stats.linregress(x, y)                              # best straight line through the points
    slope, se = r.slope * 7, r.stderr * 7                   # per day -> per week
    t = stats.t.ppf(0.975, len(pts) - 2)                    # multiplier for a 95% range
    low, high = slope - t * se, slope + t * se              # the 95% range of the weekly change
    status = "down" if high < 0 else ("up" if low > 0 else "unclear")
    out.update(status=status, slope=slope, low=low, high=high, change_4w=slope * 4,
               intercept=r.intercept, x0=pts[0]["date"],     # intercept and x0 let the chart draw the dashed line
               fast_loss=status == "down" and slope < -FAST_LOSS_KG_PER_WEEK)   # losing > 1 kg a week
    return out


def trend_sentence(t: dict, current_key: str) -> tuple[str, str]:
    """(tone, sentence) in plain words. tone: good / neutral / attention."""
    # Turns the trend() result into the sentence shown on the Weight & BMI page.
    # The tone picks the box colour: good = green, neutral = blue, attention = yellow.
    # current_key is the user's BMI category ("healthy", "over"...), because
    # "going down" is good news above the healthy range but not below it.
    if t["status"] == "not_enough":
        # Tell the user exactly what is missing: more weigh-ins, a longer
        # spread of dates, or both.
        need = max(MIN_READINGS - t["n"], 0)
        bits = []
        if need:
            bits.append(f"{need} more weigh-in{'s' if need != 1 else ''}")
        if t["span_days"] < MIN_SPAN_DAYS:
            bits.append(f"readings spread over at least {MIN_SPAN_DAYS // 7} weeks")
        return "neutral", ("Too early to see a trend. Weight naturally goes up and down from day to day, so "
                           "the dashboard waits for " + " and ".join(bits) + ". Weighing yourself two or "
                           "more times a week, at the same time of day, gives a clear picture sooner.")
    s = abs(t["slope"])
    if t["status"] == "unclear":
        return "neutral", (f"No clear change yet over the last {t['span_days']} days. Your weight is moving by "
                           f"less than the normal day-to-day ups and downs.")
    up = t["status"] == "up"
    above = current_key not in ("under", "healthy")          # overweight or obesity
    # Towards healthy = losing weight while above the range, or gaining while underweight.
    toward_healthy = (not up and above) or (up and current_key == "under")
    direction = "going up" if up else "going down"
    sentence = f"Your weight is {direction} by about {s:.1f} kg a week (over the last {t['span_days']} days)."
    if t["fast_loss"]:
        # Losing faster than about 1 kg a week: a gentle safety note.
        return "attention", sentence + (" That is faster than the gradual, steady pace of about 0.5–1 kg a week "
                                        "that is generally recommended. Consider talking to a doctor.")
    if toward_healthy:
        return "good", sentence + " That is a move towards a healthier weight for your height."
    if current_key == "healthy":
        return "neutral", sentence + " You are still in the healthy range for your height."
    return "attention", sentence + " That is a move away from a healthier weight for your height."


# ---- weight file import --------------------------------------------------------
# Column names we accept (Apple Health exports call weight "Body Mass").
_DATE_NAMES = {"date", "day", "start date", "startdate"}
_WEIGHT_NAMES = {"weight", "weight_kg", "weight (kg)", "body mass", "body mass (kg)", "bodymass", "kg"}


def parse_weights(raw) -> tuple[list[dict], list[str]]:
    """CSV with a date column and a weight column in kilograms (Apple Health names accepted)."""
    # Same approach as activity.parse_export(): keep the good rows, list the
    # bad ones, never reject the whole file because of one bad row.
    from activity import _parse_date  # same date formats as the activity import
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else str(raw)
    text = text.strip()
    if not text:
        return [], ["The file is empty."]
    reader = csv.DictReader(io.StringIO(text))
    # Find which of the file's columns is the date and which is the weight.
    cols = {c: (c or "").strip().lower().replace("_", " ") for c in (reader.fieldnames or [])}
    dcol = next((c for c, n in cols.items() if n in _DATE_NAMES), None)
    wcol = next((c for c, n in cols.items() if n in {x.replace("_", " ") for x in _WEIGHT_NAMES}), None)
    if not dcol or not wcol:
        return [], ["The file needs a 'date' column and a 'weight_kg' column."]
    out, errors, seen = [], [], set()
    for i, row in enumerate(reader, start=1):
        try:
            d = _parse_date(row.get(dcol))
            w = validate_weight(str(row.get(wcol, "")).replace(",", "").strip())   # 25-350 kg only
        except (ValueError, TypeError) as e:
            errors.append(f"Row {i}: {e}.")       # report the row and skip it
            continue
        if d in seen:
            errors.append(f"Row {i}: duplicate date {d.isoformat()} (first entry kept).")
            continue
        seen.add(d)
        out.append({"date": d, "weight_kg": round(w, 2)})
    out.sort(key=lambda r: r["date"])
    return out, errors
