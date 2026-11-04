"""
bmi.py — measured body status, kept separate from the habit model.

The risk model never sees height, weight or BMI (its labels are BMI groups,
so they would make it circular). This module only CALCULATES BMI from what the
user enters and compares it, side by side, with the group the user's habits
resemble. Nothing here is fed back into the model.

Pure functions only (no Streamlit, no database) so every rule is unit-tested.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import math

from scipy import stats

# Adult BMI categories (WHO / CDC). They are not valid for people under 20:
# CDC uses age- and sex-specific percentiles for ages 2-19.
MIN_AGE = 20
HEIGHT_RANGE_CM = (120.0, 230.0)
WEIGHT_RANGE_KG = (25.0, 350.0)
HEALTHY_BMI = (18.5, 25.0)

# (upper bound, key, label). Keys map onto the app's weight-group colours.
CATEGORIES = [
    (18.5, "under", "Underweight"),
    (25.0, "healthy", "Healthy weight"),
    (30.0, "over", "Overweight"),
    (35.0, "obese1", "Obesity (level 1)"),
    (40.0, "obese2", "Obesity (level 2)"),
    (math.inf, "obese3", "Obesity (level 3)"),
]
COLOR_GROUP = {"under": "Insufficient_Weight", "healthy": "Normal_Weight", "over": "Overweight_Level_II",
               "obese1": "Obesity_Type_I", "obese2": "Obesity_Type_II", "obese3": "Obesity_Type_III"}

# Trend rule (chosen by simulation, see the report): readings from the last
# 8 weeks; at least 4 readings spanning at least 21 days; a direction is only
# stated when the 95% confidence interval of the weekly slope excludes zero.
TREND_WINDOW_DAYS = 56
MIN_READINGS = 4
MIN_SPAN_DAYS = 21
FAST_LOSS_KG_PER_WEEK = 1.0   # CDC describes ~0.5-0.9 kg (1-2 lb) a week as gradual and steady
STALE_DAYS = 30


class BodyDataError(ValueError):
    """A height or weight outside the plausible range."""


def validate_height(height_cm) -> float:
    try:
        h = float(height_cm)
    except (TypeError, ValueError):
        raise BodyDataError("Height must be a number in centimetres")
    if not math.isfinite(h) or not HEIGHT_RANGE_CM[0] <= h <= HEIGHT_RANGE_CM[1]:
        raise BodyDataError(f"Height must be between {HEIGHT_RANGE_CM[0]:.0f} and {HEIGHT_RANGE_CM[1]:.0f} cm")
    return h


def validate_weight(weight_kg) -> float:
    try:
        w = float(weight_kg)
    except (TypeError, ValueError):
        raise BodyDataError("Weight must be a number in kilograms")
    if not math.isfinite(w) or not WEIGHT_RANGE_KG[0] <= w <= WEIGHT_RANGE_KG[1]:
        raise BodyDataError(f"Weight must be between {WEIGHT_RANGE_KG[0]:.0f} and {WEIGHT_RANGE_KG[1]:.0f} kg")
    return w


def bmi(weight_kg: float, height_cm: float) -> float:
    h = validate_height(height_cm) / 100
    return validate_weight(weight_kg) / (h * h)


def category(b: float) -> tuple[str, str]:
    """(key, label) for an adult BMI value."""
    for upper, key, label in CATEGORIES:
        if b < upper:
            return key, label
    return CATEGORIES[-1][1], CATEGORIES[-1][2]


def band(key: str) -> str:
    """Coarse band used to compare body status with habits: under/healthy/over/obese."""
    return "obese" if key.startswith("obese") else key


def habit_band(predicted_class: str) -> str:
    return {"Insufficient_Weight": "under", "Normal_Weight": "healthy",
            "Overweight_Level_I": "over", "Overweight_Level_II": "over"}.get(predicted_class, "obese")


def healthy_weight_range(height_cm: float) -> tuple[float, float]:
    h = validate_height(height_cm) / 100
    return HEALTHY_BMI[0] * h * h, (HEALTHY_BMI[1] - 0.1) * h * h


def is_adult(age) -> bool:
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
    start = today - dt.timedelta(days=TREND_WINDOW_DAYS)
    pts = sorted((r for r in readings if start <= r["date"] <= today), key=lambda r: r["date"])
    out = {"status": "not_enough", "n": len(pts), "span_days": 0, "slope": None, "low": None, "high": None,
           "change_4w": None, "window_start": start, "fast_loss": False, "points": pts}
    if pts:
        out["span_days"] = (pts[-1]["date"] - pts[0]["date"]).days
    if len(pts) < MIN_READINGS or out["span_days"] < MIN_SPAN_DAYS:
        return out
    x = [(p["date"] - pts[0]["date"]).days for p in pts]
    y = [float(p["weight_kg"]) for p in pts]
    r = stats.linregress(x, y)
    slope, se = r.slope * 7, r.stderr * 7
    t = stats.t.ppf(0.975, len(pts) - 2)
    low, high = slope - t * se, slope + t * se
    status = "down" if high < 0 else ("up" if low > 0 else "unclear")
    out.update(status=status, slope=slope, low=low, high=high, change_4w=slope * 4,
               intercept=r.intercept, x0=pts[0]["date"],
               fast_loss=status == "down" and slope < -FAST_LOSS_KG_PER_WEEK)
    return out


def trend_sentence(t: dict, current_key: str) -> tuple[str, str]:
    """(tone, sentence) in plain words. tone: good / neutral / attention."""
    if t["status"] == "not_enough":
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
    above = current_key not in ("under", "healthy")
    toward_healthy = (not up and above) or (up and current_key == "under")
    direction = "going up" if up else "going down"
    sentence = f"Your weight is {direction} by about {s:.1f} kg a week (over the last {t['span_days']} days)."
    if t["fast_loss"]:
        return "attention", sentence + (" That is faster than the gradual, steady pace of about 0.5–1 kg a week "
                                        "that is generally recommended. Consider talking to a doctor.")
    if toward_healthy:
        return "good", sentence + " That is a move towards a healthier weight for your height."
    if current_key == "healthy":
        return "neutral", sentence + " You are still in the healthy range for your height."
    return "attention", sentence + " That is a move away from a healthier weight for your height."


# ---- body status vs habits -----------------------------------------------------
def compare(body_key: str, predicted_class: str) -> dict:
    """Message for the 'where you are now' vs 'where your habits point' panel.

    The habit estimate can be wrong, so messages describe what the answers
    resemble and never claim the habits caused the body status.
    """
    b, h = band(body_key), habit_band(predicted_class)
    if b == "healthy" and h == "healthy":
        return {"tone": "good", "case": "aligned_healthy", "title": "On track",
                "text": "Your weight is in the healthy range for your height, and your habits resemble those of "
                        "people at a healthy weight."}
    if b == "healthy" and h in ("over", "obese"):
        return {"tone": "attention", "case": "early_warning", "title": "Worth watching",
                "text": "Your weight is healthy now, but your answers resemble those of people who weigh more. "
                        "The what-if panel below shows which habits make the most difference for you."}
    if b in ("over", "obese") and h == "healthy":
        return {"tone": "good", "case": "catching_up", "title": "Heading in the right direction",
                "text": "Your habits now resemble those of people at a healthy weight, but your weight is still "
                        "above the healthy range. Bodies take time to catch up with new habits, so keep going "
                        "and watch your trend on the Weight & BMI page."}
    if b in ("over", "obese") and h in ("over", "obese"):
        if b == "obese" and h == "over":
            return {"tone": "neutral", "case": "improving", "title": "Some progress in your habits",
                    "text": "Your habits resemble a lower weight group than your current weight, but not yet a "
                            "healthy weight. The what-if panel below shows which changes matter most for you."}
        return {"tone": "attention", "case": "aligned_risk", "title": "Your weight and habits both point higher",
                "text": "Both your current weight and your habits are above the healthy range. The what-if "
                        "panel below shows which changes matter most for you."}
    if b == "under" and h == "healthy":
        return {"tone": "good", "case": "catching_up", "title": "Heading in the right direction",
                "text": "Your weight is below the healthy range, but your habits resemble those of people at a "
                        "healthy weight. Keep watching your trend."}
    if b == "healthy" and h == "under":
        return {"tone": "attention", "case": "early_warning", "title": "Worth watching",
                "text": "Your weight is healthy now, but your answers resemble those of people who weigh less "
                        "than is healthy."}
    if b == "under" and h == "under":
        return {"tone": "attention", "case": "aligned_risk", "title": "Below a healthy weight",
                "text": "Both your weight and your habits point below the healthy range. Being underweight "
                        "can also affect health; consider talking to a doctor."}
    return {"tone": "neutral", "case": "mixed", "title": "Your weight and habits point different ways",
            "text": "Your current weight and the group your habits resemble are on different sides of the "
                    "healthy range. The habit estimate is approximate, so treat this as a prompt to look "
                    "more closely rather than a conclusion."}


# ---- weight file import --------------------------------------------------------
_DATE_NAMES = {"date", "day", "start date", "startdate"}
_WEIGHT_NAMES = {"weight", "weight_kg", "weight (kg)", "body mass", "body mass (kg)", "bodymass", "kg"}


def parse_weights(raw) -> tuple[list[dict], list[str]]:
    """CSV with a date column and a weight column in kilograms (Apple Health names accepted)."""
    from activity import _parse_date  # same date formats as the activity import
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else str(raw)
    text = text.strip()
    if not text:
        return [], ["The file is empty."]
    reader = csv.DictReader(io.StringIO(text))
    cols = {c: (c or "").strip().lower().replace("_", " ") for c in (reader.fieldnames or [])}
    dcol = next((c for c, n in cols.items() if n in _DATE_NAMES), None)
    wcol = next((c for c, n in cols.items() if n in {x.replace("_", " ") for x in _WEIGHT_NAMES}), None)
    if not dcol or not wcol:
        return [], ["The file needs a 'date' column and a 'weight_kg' column."]
    out, errors, seen = [], [], set()
    for i, row in enumerate(reader, start=1):
        try:
            d = _parse_date(row.get(dcol))
            w = validate_weight(str(row.get(wcol, "")).replace(",", "").strip())
        except (ValueError, TypeError) as e:
            errors.append(f"Row {i}: {e}.")
            continue
        if d in seen:
            errors.append(f"Row {i}: duplicate date {d.isoformat()} (first entry kept).")
            continue
        seen.add(d)
        out.append({"date": d, "weight_kg": round(w, 2)})
    out.sort(key=lambda r: r["date"])
    return out, errors
