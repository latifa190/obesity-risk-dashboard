"""Regression checks for binary logistic explanations and activity what-if."""
import pytest
import schema
from assessment import run_assessment, simulate
from explain import explain_prediction


def test_explanations_use_supported_features(bundle, example_answers):
    factors = explain_prediction(bundle, schema.encode_features(example_answers))
    assert factors
    assert {f["feature"] for f in factors} <= {"age", "gender", "family_history", "faf"}
    assert all(f["direction"] in {"raises", "lowers"} for f in factors)
    assert len({f["feature"] for f in factors}) == len(factors)


def test_non_model_questionnaire_answer_does_not_affect_explanations(bundle, example_answers):
    before = explain_prediction(bundle, schema.encode_features(example_answers))
    changed = {**example_answers, "mtrans": 0, "favc": 0}
    assert explain_prediction(bundle, schema.encode_features(changed)) == before


def test_activity_whatif_changes_output_without_mutating_answers(bundle, example_answers):
    before = dict(example_answers)
    results = [simulate(bundle, example_answers, {"faf": f}) for f in range(4)]
    assert example_answers == before
    assert all(set(r["probabilities"]) == {"BMI_below_25", "BMI_25_plus"} for r in results)
    assert len({round(r["probabilities"]["BMI_25_plus"], 8) for r in results}) > 1


def test_run_assessment_record(bundle, example_answers):
    r = run_assessment(bundle, example_answers, "typed", 0)
    assert r["model_version"] == bundle["version"]
    assert r["profile_snapshot"] == example_answers
    assert r == run_assessment(bundle, example_answers, "typed", 0)


def test_contributions_add_up_exactly_and_point_the_right_way(bundle, example_answers):
    import math
    from explain import contributions_and_baseline
    from inference import predict
    for faf in (0, 2):
        v = schema.encode_features({**example_answers, "faf": faf})
        contrib, baseline = contributions_and_baseline(bundle, v)
        p = predict(bundle, v)["probability_bmi_25_plus"]
        assert baseline + sum(contrib.values()) == pytest.approx(math.log(p / (1 - p)), abs=1e-9)
        by = {f["feature"]: f for f in explain_prediction(bundle, v)}
        assert by["faf"]["direction"] == ("raises" if faf == 0 else "lowers")   # no exercise raises the estimate
        assert all(f["relative_to"] == "BMI_25_plus" for f in by.values())
    older = explain_prediction(bundle, schema.encode_features({**example_answers, "age": 50}))
    assert next(f for f in older if f["feature"] == "age")["direction"] == "raises"
