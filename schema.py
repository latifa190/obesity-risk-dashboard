"""
schema.py — the single, authoritative definition of the model's features.

Imported by BOTH the offline training pipeline (training.py) and the live app
(inference.py, pages/*). Nothing about feature names, order, allowed answers or
numeric encoding may be redefined anywhere else.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Feature order — the exact column order the model is trained and served on.
# ---------------------------------------------------------------------------
FEATURE_ORDER: list[str] = [
    "age", "gender", "family_history", "favc", "fcvc", "ncp",
    "caec", "smoke", "ch2o", "scc", "calc", "mtrans", "tue", "faf",
]

CATEGORY_LABELS: list[str] = [
    "Insufficient_Weight", "Normal_Weight", "Overweight_Level_I",
    "Overweight_Level_II", "Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III",
]

# Human-friendly names for display (explanations, what-if, history).
DISPLAY_NAMES: dict[str, str] = {
    "age": "Age",
    "gender": "Gender",
    "family_history": "Family history of overweight",
    "favc": "Frequent high-calorie food",
    "fcvc": "Vegetables with meals",
    "ncp": "Main meals per day",
    "caec": "Eating between meals",
    "smoke": "Smoking",
    "ch2o": "Daily water intake",
    "scc": "Monitors calories",
    "calc": "Alcohol consumption",
    "mtrans": "Usual transportation",
    "tue": "Daily screen time",
    "faf": "Physical activity frequency",
}

CLASS_DISPLAY: dict[str, str] = {
    "Insufficient_Weight": "Insufficient weight",
    "Normal_Weight": "Normal weight",
    "Overweight_Level_I": "Overweight (level I)",
    "Overweight_Level_II": "Overweight (level II)",
    "Obesity_Type_I": "Obesity (type I)",
    "Obesity_Type_II": "Obesity (type II)",
    "Obesity_Type_III": "Obesity (type III)",
}

# ---------------------------------------------------------------------------
# Allowed answers. For every categorical/ordinal question:
#   code (what the model sees)  ->  label (what the user sees)
# The UCI raw-file value for each code is in RAW_VALUE_TO_CODE below.
# ---------------------------------------------------------------------------
AGE_MIN, AGE_MAX = 14, 61  # range covered by the UCI training data

OPTIONS: dict[str, dict[int, str]] = {
    "gender": {0: "Female", 1: "Male"},
    "family_history": {0: "No", 1: "Yes"},
    "favc": {0: "No", 1: "Yes"},
    "fcvc": {1: "Never", 2: "Sometimes", 3: "Always"},
    "ncp": {1: "One", 2: "Two", 3: "Three", 4: "More than three"},
    "caec": {0: "No", 1: "Sometimes", 2: "Frequently", 3: "Always"},
    "smoke": {0: "No", 1: "Yes"},
    "ch2o": {1: "Less than 1 litre", 2: "1–2 litres", 3: "More than 2 litres"},
    "scc": {0: "No", 1: "Yes"},
    "calc": {0: "No", 1: "Sometimes", 2: "Frequently", 3: "Always"},
    "mtrans": {0: "Automobile", 1: "Motorbike", 2: "Bike",
               3: "Public transportation", 4: "Walking"},
    "tue": {0: "0–2 hours", 1: "3–5 hours", 2: "More than 5 hours"},
    "faf": {0: "I do not exercise", 1: "1–2 days a week",
            2: "2–4 days a week", 3: "4–5 days a week"},
}

QUESTIONS: dict[str, str] = {
    "age": "How old are you?",
    "gender": "Gender",
    "family_history": "Has a family member suffered or suffers from overweight?",
    "favc": "Do you eat high-calorie food frequently?",
    "fcvc": "Do you usually eat vegetables in your meals?",
    "ncp": "How many main meals do you have daily?",
    "caec": "Do you eat any food between meals?",
    "smoke": "Do you smoke?",
    "ch2o": "How much water do you drink daily?",
    "scc": "Do you monitor the calories you eat daily?",
    "calc": "How often do you drink alcohol?",
    "mtrans": "Which transportation do you usually use?",
    "tue": "How much time do you use technological devices (phone, games, TV, computer) daily?",
    "faf": "How often do you have physical activity?",
}

# Nominal features (no natural order) — one-hot encoded INSIDE the model
# pipeline. Their SHAP contributions are summed back to one value per question.
NOMINAL_FEATURES: list[str] = ["mtrans"]

# Profile questions (Stage 3) = every feature except the activity one.
PROFILE_FEATURES: list[str] = [f for f in FEATURE_ORDER if f != "faf"]
ACTIVITY_FEATURE = "faf"

# Features a user can realistically change — offered in the what-if panel.
MODIFIABLE_FEATURES: list[str] = [
    "favc", "fcvc", "ncp", "caec", "ch2o", "scc", "calc",
    "smoke", "mtrans", "tue", "faf",
]

# ---------------------------------------------------------------------------
# Ablation feature groups (M0–M5). Each model adds one group to the previous.
# M0 is a majority-class baseline (no features). M4 vs M5 isolates the
# contribution of physical activity — the feature the Apple Watch supplies.
# ---------------------------------------------------------------------------
ABLATION_GROUPS: dict[str, list[str]] = {
    "M0": [],
    "M1": ["age", "gender", "family_history"],
    "M2": ["age", "gender", "family_history", "favc", "fcvc", "ncp", "caec", "ch2o"],
    "M3": ["age", "gender", "family_history", "favc", "fcvc", "ncp", "caec", "ch2o",
           "smoke", "scc", "calc"],
    "M4": ["age", "gender", "family_history", "favc", "fcvc", "ncp", "caec", "ch2o",
           "smoke", "scc", "calc", "mtrans", "tue"],
    "M5": list(FEATURE_ORDER),
}
ABLATION_DESCRIPTIONS: dict[str, str] = {
    "M0": "Majority-class baseline (no features)",
    "M1": "Demographics + family history",
    "M2": "M1 + eating habits",
    "M3": "M2 + smoking, calorie monitoring, alcohol",
    "M4": "M3 + transportation, screen time (everything except activity)",
    "M5": "M4 + physical activity (final model)",
}

# ---------------------------------------------------------------------------
# Raw UCI file values -> codes. Used only by training.py when reading the CSV.
# Ordinal columns in the UCI file are already numeric (with fractional values
# in the synthetic rows); those are rounded to the nearest allowed code.
# ---------------------------------------------------------------------------
UCI_COLUMN_MAP: dict[str, str] = {
    "Age": "age", "Gender": "gender",
    "family_history_with_overweight": "family_history",
    "FAVC": "favc", "FCVC": "fcvc", "NCP": "ncp", "CAEC": "caec",
    "SMOKE": "smoke", "CH2O": "ch2o", "SCC": "scc", "CALC": "calc",
    "MTRANS": "mtrans", "TUE": "tue", "FAF": "faf",
}
UCI_TARGET = "NObeyesdad"
UCI_DROPPED = ["Height", "Weight"]  # never used by the deployed model

RAW_VALUE_TO_CODE: dict[str, dict[str, int]] = {
    "gender": {"Female": 0, "Male": 1},
    "family_history": {"no": 0, "yes": 1},
    "favc": {"no": 0, "yes": 1},
    "caec": {"no": 0, "Sometimes": 1, "Frequently": 2, "Always": 3},
    "smoke": {"no": 0, "yes": 1},
    "scc": {"no": 0, "yes": 1},
    "calc": {"no": 0, "Sometimes": 1, "Frequently": 2, "Always": 3},
    "mtrans": {"Automobile": 0, "Motorbike": 1, "Bike": 2,
               "Public_Transportation": 3, "Walking": 4},
}


class SchemaError(ValueError):
    """Raised when an answer is missing or outside its allowed values."""


def validate_answers(raw_answers: dict, features: list[str] | None = None) -> list[str]:
    """Return a list of human-readable problems (empty list = valid)."""
    features = features or FEATURE_ORDER
    problems: list[str] = []
    for f in features:
        v = raw_answers.get(f)
        if v is None:
            problems.append(f"{DISPLAY_NAMES[f]} is missing")
            continue
        if f == "age":
            try:
                a = float(v)
            except (TypeError, ValueError):
                problems.append("Age must be a number")
                continue
            if not AGE_MIN <= a <= AGE_MAX:
                problems.append(f"Age must be between {AGE_MIN} and {AGE_MAX}")
        else:
            try:
                code = int(v)
            except (TypeError, ValueError):
                problems.append(f"{DISPLAY_NAMES[f]} has an invalid value")
                continue
            if code != v and float(v) != code:
                problems.append(f"{DISPLAY_NAMES[f]} has an invalid value")
            elif code not in OPTIONS[f]:
                problems.append(f"{DISPLAY_NAMES[f]} has an invalid value")
    return problems


def encode_features(raw_answers: dict) -> list[float]:
    """Convert a dict of answers (keys = FEATURE_ORDER, values = codes from
    OPTIONS, age in years) into the numeric vector, in the exact order and
    encoding the model expects. Used identically by training and the live app.

    Raises SchemaError if any answer is missing or invalid.
    """
    problems = validate_answers(raw_answers)
    if problems:
        raise SchemaError("; ".join(problems))
    return [float(raw_answers[f]) for f in FEATURE_ORDER]


def decode_vector(vector: list[float]) -> dict:
    """Inverse of encode_features (used by the what-if panel)."""
    out = {}
    for f, v in zip(FEATURE_ORDER, vector):
        out[f] = float(v) if f == "age" else int(round(v))
    return out


def label_for(feature: str, code) -> str:
    if feature == "age":
        return f"{float(code):g}"
    return OPTIONS[feature].get(int(code), str(code))
