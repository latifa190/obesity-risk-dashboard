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
# Plain words for people with no health or data background.
DISPLAY_NAMES: dict[str, str] = {
    "age": "Age",
    "gender": "Gender",
    "family_history": "Family history of overweight",
    "favc": "Eating high-calorie foods often",
    "fcvc": "Vegetables with meals",
    "ncp": "Main meals per day",
    "caec": "Snacking between meals",
    "smoke": "Smoking",
    "ch2o": "Water per day",
    "scc": "Keeping track of calories",
    "calc": "Alcohol",
    "mtrans": "How you usually get around",
    "tue": "Screen time per day",
    "faf": "Exercise per week",
}

# The model's 7 classes keep their dataset names internally (CATEGORY_LABELS);
# these are the words users see everywhere.
CLASS_DISPLAY: dict[str, str] = {
    "Insufficient_Weight": "Underweight",
    "Normal_Weight": "Healthy weight",
    "Overweight_Level_I": "Overweight (level 1)",
    "Overweight_Level_II": "Overweight (level 2)",
    "Obesity_Type_I": "Obesity (level 1)",
    "Obesity_Type_II": "Obesity (level 2)",
    "Obesity_Type_III": "Obesity (level 3)",
}

# One plain sentence per group. BMI ranges are the ones the dataset authors
# used (Palechor & de la Hoz Manotas, 2019); they give one overweight band
# (25-29.9) and do not say where level 1 ends and level 2 begins.
CLASS_EXPLAIN: dict[str, str] = {
    "Insufficient_Weight": "Below a healthy weight for your height (BMI under 18.5).",
    "Normal_Weight": "A healthy weight for your height (BMI 18.5 to 24.9).",
    "Overweight_Level_I": "Somewhat above a healthy weight (lower part of BMI 25 to 29.9).",
    "Overweight_Level_II": "Above a healthy weight (upper part of BMI 25 to 29.9).",
    "Obesity_Type_I": "Well above a healthy weight (BMI 30 to 34.9).",
    "Obesity_Type_II": "Far above a healthy weight (BMI 35 to 39.9).",
    "Obesity_Type_III": "Very far above a healthy weight (BMI 40 or more).",
}

# Everyday words for the result summary (no medical terms).
CLASS_MEANING: dict[str, str] = {
    "Insufficient_Weight": "weighed less than is healthy for their height",
    "Normal_Weight": "had a healthy weight for their height",
    "Overweight_Level_I": "weighed a little more than is healthy for their height",
    "Overweight_Level_II": "weighed more than is healthy for their height",
    "Obesity_Type_I": "weighed a lot more than is healthy for their height",
    "Obesity_Type_II": "weighed much more than is healthy for their height",
    "Obesity_Type_III": "weighed very much more than is healthy for their height",
}
CLASS_LEVEL_NOTE: dict[str, str] = {
    "Insufficient_Weight": "",
    "Normal_Weight": "",
    "Overweight_Level_I": "Overweight has 2 levels; level 1 is the milder one.",
    "Overweight_Level_II": "Overweight has 2 levels; level 2 is the higher one, just below obesity.",
    "Obesity_Type_I": "Obesity has 3 levels; level 1 is the mildest.",
    "Obesity_Type_II": "Obesity has 3 levels; level 2 is the middle one.",
    "Obesity_Type_III": "Obesity has 3 levels; level 3 is the most serious.",
}
CLASS_HEALTH_NOTE: dict[str, str] = {
    "Insufficient_Weight": "Being underweight can also affect health, for example energy levels and bone strength.",
    "Normal_Weight": "This is the group linked with the lowest weight-related health risks.",
    "Overweight_Level_I": "Being overweight can raise the risk of health problems over time.",
    "Overweight_Level_II": "Being overweight can raise the risk of health problems over time.",
    "Obesity_Type_I": "Obesity raises the risk of health problems such as type 2 diabetes and heart disease.",
    "Obesity_Type_II": "Obesity raises the risk of health problems such as type 2 diabetes and heart disease.",
    "Obesity_Type_III": "This level carries the highest risk of health problems such as type 2 diabetes and heart disease.",
}

BMI_NOTE = ("BMI (body mass index) compares your weight with your height: "
            "weight in kg divided by height in metres squared.")

# ---------------------------------------------------------------------------
# Allowed answers. For every categorical/ordinal question:
#   code (what the model sees)  ->  label (what the user sees)
# Codes never change (the model was trained on them); only the words do.
# The UCI raw-file value for each code is in RAW_VALUE_TO_CODE below.
# ---------------------------------------------------------------------------
AGE_MIN, AGE_MAX = 14, 61  # range covered by the UCI training data

OPTIONS: dict[str, dict[int, str]] = {
    "gender": {0: "Female", 1: "Male"},
    "family_history": {0: "No", 1: "Yes"},
    "favc": {0: "No", 1: "Yes"},
    "fcvc": {1: "Never", 2: "Sometimes", 3: "Always"},
    "ncp": {1: "One", 2: "Two", 3: "Three", 4: "More than three"},
    "caec": {0: "Never", 1: "Sometimes", 2: "Often", 3: "Always"},
    "smoke": {0: "No", 1: "Yes"},
    "ch2o": {1: "Less than 1 litre (under 4 glasses)", 2: "1 to 2 litres (4 to 8 glasses)",
             3: "More than 2 litres (over 8 glasses)"},
    "scc": {0: "No", 1: "Yes"},
    "calc": {0: "Never", 1: "Sometimes", 2: "Often", 3: "Always"},
    "mtrans": {0: "Car", 1: "Motorbike", 2: "Bicycle",
               3: "Public transport (bus, metro, tram)", 4: "Walking"},
    "tue": {0: "0 to 2 hours", 1: "3 to 5 hours", 2: "More than 5 hours"},
    "faf": {0: "I don't exercise", 1: "1 to 2 days a week",
            2: "2 to 4 days a week", 3: "4 to 5 days a week"},
}

# Same meaning as the original survey (Palechor & de la Hoz Manotas, 2019),
# reworded with examples so anyone can answer it.
QUESTIONS: dict[str, str] = {
    "age": "How old are you?",
    "gender": "What is your gender?",
    "family_history": "Has anyone in your family been overweight or had obesity?",
    "favc": "Do you often eat high-calorie foods?",
    "fcvc": "Do you usually eat vegetables with your meals?",
    "ncp": "How many main meals do you eat a day?",
    "caec": "Do you eat snacks between meals?",
    "smoke": "Do you smoke?",
    "ch2o": "How much water do you drink a day?",
    "scc": "Do you keep track of the calories you eat each day?",
    "calc": "How often do you drink alcohol?",
    "mtrans": "How do you usually get around?",
    "tue": "How much time do you spend on screens each day?",
    "faf": "On how many days a week do you exercise?",
}

# Shown under each question: examples so the question means the same to everyone.
QUESTION_HELP: dict[str, str] = {
    "age": "",
    "gender": "",
    "family_history": "Any family member, for example a parent, brother, sister or grandparent.",
    "favc": "For example fast food, fried food, sweets, cakes, chips, or sugary drinks such as soft drinks.",
    "fcvc": "Including salads and cooked vegetables.",
    "ncp": "Breakfast, lunch and dinner count as main meals. Do not count snacks.",
    "caec": "For example chips, biscuits, chocolate or fruit eaten between your main meals.",
    "smoke": "",
    "ch2o": "One glass is about 250 ml. Count water only.",
    "scc": "For example using a calorie-counting app or reading the calories on food labels.",
    "calc": "",
    "mtrans": "Your usual way of getting to university, work or the shops.",
    "tue": "Phone, computer, TV and video games, all added together.",
    "faf": ("Activity that makes you breathe harder for about 30 minutes or more, for example "
            "the gym, a sport, swimming or brisk walking."),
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
