"""Habit guidance (not from the model), estimate ranges, activity coding and history grouping."""
import pytest

import binary_model
import guidance
import schema
import ui
from inference import load_model, predict

ANSWERS = {"age": 21, "gender": 0, "family_history": 1, "favc": 1, "fcvc": 2, "ncp": 3, "caec": 1, "smoke": 0,
           "ch2o": 2, "scc": 0, "calc": 0, "mtrans": 0, "tue": 2, "faf": 1}


@pytest.fixture(scope="module")
def bundle():
    return load_model()


def test_guidance_covers_every_habit_and_never_claims_prediction():
    items = guidance.habit_guidance(ANSWERS)
    assert {i["feature"] for i in items} == set(schema.MODIFIABLE_FEATURES)
    by = {i["feature"]: i for i in items}
    assert by["favc"]["status"] == guidance.IMPROVE and by["tue"]["status"] == guidance.IMPROVE
    assert by["calc"]["status"] == guidance.GOOD and by["smoke"]["status"] == guidance.GOOD
    assert by["ncp"]["status"] == guidance.INFO and by["ncp"]["source"] is None
    for i in items:
        assert i["answer"] and i["message"]
        assert not any(w in i["message"].lower() for w in ("your risk", "your bmi", "your estimate", "will lower"))


@pytest.mark.parametrize("feature,value,status", [
    ("faf", 0, guidance.IMPROVE), ("faf", 3, guidance.GOOD), ("fcvc", 3, guidance.GOOD), ("ch2o", 1, guidance.IMPROVE),
    ("calc", 2, guidance.IMPROVE), ("smoke", 1, guidance.IMPROVE), ("mtrans", 4, guidance.GOOD), ("caec", 3, guidance.IMPROVE)])
def test_guidance_rules(feature, value, status):
    item = next(i for i in guidance.habit_guidance({**ANSWERS, feature: value}) if i["feature"] == feature)
    assert item["status"] == status


def test_guidance_skips_unanswered_questions():
    assert guidance.habit_guidance({"faf": 2}) and len(guidance.habit_guidance({"faf": 2})) == 1
    assert guidance.habit_guidance({}) == []


def test_activity_enters_the_model_as_any_versus_none(bundle):
    p = [binary_model.predict(bundle, 29, "Male", "yes", f)["probability_bmi_25_plus"] for f in range(4)]
    assert p[0] > p[1] and p[1] == p[2] == p[3]
    assert "exploratory" in bundle["activity_coding"]


def test_every_estimate_has_a_range_that_contains_it(bundle):
    for age in (20, 35, 61):
        for g in ("Female", "Male"):
            for fh in ("yes", "no"):
                for f in (0, 2):
                    p = binary_model.predict(bundle, age, g, fh, f)["probability_bmi_25_plus"]
                    lo, hi = binary_model.predict_interval(bundle, age, g, fh, f)
                    assert 0 <= lo < p < hi <= 1 and hi - lo > 0.05     # never falsely precise


def test_range_is_returned_and_worded(bundle):
    r = predict(bundle, schema.encode_features(ANSWERS))
    assert r["interval"][0] < r["probabilities"]["BMI_25_plus"] < r["interval"][1]
    assert ui.range_text((0.47, 0.67)) == "likely range 5 to 7 in 10"
    assert ui.range_text((0.84, 0.97)) == "likely range 8 in 10 or more"
    assert ui.range_text((0.46, 0.54)) == "likely range 46% to 54%"
    assert ui.range_text(None) == ""


def test_history_never_joins_model_versions():
    hist = [{"timestamp": "2026-11-01T10:00:00+00:00", "model_version": "1.0.0", "probabilities": {"Normal_Weight": 1.0}},
            {"timestamp": "2026-11-05T10:00:00+00:00", "model_version": "binary-research-2", "probabilities": {"BMI_25_plus": 0.6}},
            {"timestamp": "2026-11-12T10:00:00+00:00", "model_version": "binary-research-3", "probabilities": {"BMI_25_plus": 0.5}},
            {"timestamp": "2026-11-13T10:00:00+00:00", "model_version": "binary-research-3", "probabilities": {"BMI_25_plus": 0.4}}]
    rows, is_binary = ui.comparable_history(hist)
    assert is_binary and [h["model_version"] for h in rows] == ["binary-research-3"] * 2
    assert ui.comparable_history([]) == ([], False)


def test_true_false_answers_are_rejected(bundle):
    from assessment import run_assessment
    for f in ("faf", "gender", "family_history"):
        with pytest.raises(ValueError, match="True/False"):
            run_assessment(bundle, {**ANSWERS, f: True}, "typed", 0)


def test_older_ages_carry_a_few_data_warning():
    assert ui.FEW_DATA_AGE == 40
    import binary_model
    df = binary_model.load_candidate_data()
    assert int((df.Age >= ui.FEW_DATA_AGE).sum()) == 18          # the number quoted in the warning
    assert abs(ui.UAE_BMI25 - 0.71) < 1e-9          # NHS 2017-18, Emirati 18-69: men 70.7%, women 71.1%


def test_wording_never_implies_certainty():
    assert ui.in_ten(0.969) == "more than 9 in 10" and ui.in_ten(0.03) == "fewer than 1 in 10"
    assert ui.in_ten(0.59) == "about 6 in 10"
    assert ui.result_text({"probabilities": {"BMI_25_plus": 0.97}}) == "More than 9 in 10 with BMI ≥ 25"
    assert ui.range_text((0.91, 0.993)) == "likely range 9 in 10 or more"
