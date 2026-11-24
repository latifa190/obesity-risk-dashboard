"""
guidance.py — general health guidance for the questionnaire answers the model does not use.

These messages compare an answer with published public-health guidance. They are NOT model
predictions and do not change the estimate: in the survey data, most of these answers showed
no reliable link with BMI >= 25 (reports/audit/v1_seven_class/model_audit.md), so the model cannot say what
changing them would do. Pure functions, no Streamlit, so every rule is unit-tested.
"""
# ---------------------------------------------------------------------------
# WHAT THIS FILE DOES (in plain words)
#
# The questionnaire has 14 questions, but the model only uses 4 (age, gender,
# family history, exercise). The other answers (vegetables, water, snacks,
# screen time...) are not thrown away: this file compares each one with
# published health advice (WHO and EFSA) and labels it:
#   "improve" -> shown as "Worth looking at"
#   "good"    -> shown as "Already in line with guidance"
#   "info"    -> shown as "Good to know"
#
# WHY NOT USE THE MODEL FOR HABITS?
#   In the real survey data, most habits showed no reliable link with BMI,
#   and some even ran backwards (people who often eat high-calorie food were
#   LESS often BMI 25+), probably because people change habits after gaining
#   weight. So the model can't say what changing a habit would do. Large
#   published studies can, so the advice comes from them instead.
#   This file never changes the estimate.
#
# WHO USES THIS FILE
#   - ui.py (Shreya) calls habit_guidance() and draws the guidance section at
#     the bottom of the My assessment page, grouped by the three labels.
#   - tests/test_guidance_and_ranges.py checks every rule.
#   - reports/model_testing/run_model_tests.py counts guidance items per profile.
# It reads question wording from schema.py (Shahad's file).
# ---------------------------------------------------------------------------
from __future__ import annotations

# schema.py holds the questions, the answer codes and their wording
import schema

# The published sources, shown under each message so users can see where
# the advice comes from.
WHO_DIET = "WHO, Healthy diet fact sheet"
WHO_ACTIVITY = "WHO guidelines on physical activity and sedentary behaviour (2020)"
WHO_ALCOHOL = "WHO statement on alcohol and health (2023)"
WHO_TOBACCO = "WHO, Tobacco fact sheet"
EFSA_WATER = "EFSA dietary reference values for water (2010)"

# The three labels a habit can get (see the top of this file).
GOOD, IMPROVE, INFO = "good", "improve", "info"


# Builds one guidance item: which habit, the question's title, the user's
# answer in words (e.g. "Less than 1 litre"), the label, the advice, and its source.
def _item(feature, answers, status, message, source=None):
    return {"feature": feature, "topic": schema.DISPLAY_NAMES[feature],
            "answer": schema.label_for(feature, answers[feature]),
            "status": status, "message": message, "source": source}


def habit_guidance(answers: dict) -> list[dict]:
    """answers: encoded questionnaire answers (schema codes). Returns one item per habit answered."""
    # Called from ui.py with the user's saved answers as numbers (codes from
    # schema.py, e.g. ch2o 1 = "Less than 1 litre"). Each habit below is one rule.
    # A habit the user didn't answer is simply skipped.
    a, out = answers, []
    # has("x") = did the user answer question x?
    has = lambda f: a.get(f) is not None

    # Exercise (faf): 0 = none -> improve; 1 or 2 (1-2 or 2-4 days) -> info; 3 (4-5 days) -> good.
    # WHO advice: 150-300 minutes of moderate activity a week.
    if has("faf"):
        if int(a["faf"]) == 0:
            out.append(_item("faf", a, IMPROVE, "Adults are advised to do at least 150 minutes of moderate activity "
                             "a week, for example 30 minutes on 5 days. Any amount is better than none.", WHO_ACTIVITY))
        elif int(a["faf"]) < 3:
            out.append(_item("faf", a, INFO, "You are active on some days. The advice for adults is 150 to 300 minutes "
                             "of moderate activity a week, so adding a day or two brings more benefit.", WHO_ACTIVITY))
        else:
            out.append(_item("faf", a, GOOD, "This is in line with the advice of 150 to 300 minutes of moderate "
                             "activity a week.", WHO_ACTIVITY))
    # Vegetables with meals (fcvc): only "Always" (code 3) meets the WHO 400 g a day advice.
    if has("fcvc"):
        if int(a["fcvc"]) == 3:
            out.append(_item("fcvc", a, GOOD, "Eating vegetables with every meal helps reach the advised 400 g "
                             "(five portions) of fruit and vegetables a day.", WHO_DIET))
        else:
            out.append(_item("fcvc", a, IMPROVE, "The advice is at least 400 g (five portions) of fruit and vegetables "
                             "a day. Adding vegetables to more meals is a simple way to get there.", WHO_DIET))
    # High-calorie food often (favc): "Yes" -> improve.
    if has("favc"):
        if int(a["favc"]) == 1:
            out.append(_item("favc", a, IMPROVE, "The advice is to limit foods high in fat, sugar and salt, such as "
                             "fast food, fried food, sweets and sugary drinks.", WHO_DIET))
        else:
            out.append(_item("favc", a, GOOD, "Limiting foods high in fat, sugar and salt is in line with "
                             "healthy-diet advice.", WHO_DIET))
    # Snacking (caec): "Often" or "Always" (codes 2-3) -> improve; otherwise a tip.
    if has("caec"):
        if int(a["caec"]) >= 2:
            out.append(_item("caec", a, IMPROVE, "If you snack often, choosing fruit, raw vegetables or unsalted nuts "
                             "instead of sugary or salty snacks follows healthy-diet advice.", WHO_DIET))
        else:
            out.append(_item("caec", a, INFO, "When you do snack, fruit, raw vegetables and unsalted nuts are the "
                             "advised choices.", WHO_DIET))
    # Water (ch2o): under 1 litre (code 1) -> improve. EFSA: about 2 L (women) / 2.5 L (men) a day.
    if has("ch2o"):
        if int(a["ch2o"]) == 1:
            out.append(_item("ch2o", a, IMPROVE, "Under 1 litre is low for most adults, especially in a hot climate. "
                             "European guidance is about 2 litres a day for women and 2.5 for men, counting all "
                             "drinks and the water in food.", EFSA_WATER))
        else:
            out.append(_item("ch2o", a, GOOD, "Water is the advised main drink. Needs rise in hot weather and "
                             "with exercise.", EFSA_WATER))
    # Alcohol (calc): any amount -> improve (WHO: no level is risk-free).
    if has("calc"):
        if int(a["calc"]) > 0:
            out.append(_item("calc", a, IMPROVE, "No level of alcohol is considered risk-free for health; "
                             "less is better.", WHO_ALCOHOL))
        else:
            out.append(_item("calc", a, GOOD, "Not drinking alcohol is the lowest-risk choice.", WHO_ALCOHOL))
    # Smoking: "Yes" -> improve.
    if has("smoke"):
        if int(a["smoke"]) == 1:
            out.append(_item("smoke", a, IMPROVE, "Stopping smoking is one of the most effective things you can do "
                             "for your health. A doctor or pharmacist can help.", WHO_TOBACCO))
        else:
            out.append(_item("smoke", a, GOOD, "Not smoking protects your health.", WHO_TOBACCO))
    # Screen time (tue): over 5 hours (code 2) -> improve; 3-5 hours -> info; 0-2 hours -> good.
    if has("tue"):
        if int(a["tue"]) == 2:
            out.append(_item("tue", a, IMPROVE, "Adults are advised to limit time spent sitting and to break it up "
                             "with movement of any intensity.", WHO_ACTIVITY))
        elif int(a["tue"]) == 1:
            out.append(_item("tue", a, INFO, "Breaking up long periods of sitting with short walks is advised.",
                             WHO_ACTIVITY))
        else:
            out.append(_item("tue", a, GOOD, "Low screen time leaves more of the day for movement.", WHO_ACTIVITY))
    # Transport (mtrans): walking (4) or bicycle (2) -> good; car, motorbike, bus -> a tip.
    if has("mtrans"):
        if int(a["mtrans"]) in (2, 4):
            out.append(_item("mtrans", a, GOOD, "Walking and cycling count towards your weekly activity.", WHO_ACTIVITY))
        else:
            out.append(_item("mtrans", a, INFO, "Walking or cycling for part of a regular journey is one way to add "
                             "activity to the day.", WHO_ACTIVITY))
    # Meals per day (ncp): no guidance sets a number, so always just "good to know".
    if has("ncp"):
        out.append(_item("ncp", a, INFO, "Guidance does not set a number of meals a day. What you eat, and how much, "
                         "matters more than how many meals."))
    # Calorie tracking (scc): optional, so always just "good to know".
    if has("scc"):
        out.append(_item("scc", a, INFO, "Tracking calories is optional. Some people find it helps them notice "
                         "what they eat."))
    # A list of items; ui.py groups them into the three labels on the page.
    return out
