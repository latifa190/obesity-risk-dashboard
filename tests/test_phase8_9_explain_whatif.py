import itertools

import pytest

import schema
from assessment import run_assessment, simulate
from explain import explain_prediction, shap_for_class


def test_shap_sums_to_forest_probability(bundle, example_answers):
    v = schema.encode_features(example_answers)
    for label in schema.CATEGORY_LABELS:
        per_q, base, p = shap_for_class(bundle, v, label)
        assert set(per_q) == set(schema.FEATURE_ORDER)  # one-hot summed back to 14
        assert base + sum(per_q.values()) == pytest.approx(p, abs=1e-6)


def test_every_transport_option_explains_cleanly(bundle, example_answers):
    for m in schema.OPTIONS["mtrans"]:
        factors = explain_prediction(bundle, schema.encode_features({**example_answers, "mtrans": m}))
        assert factors and all(f["direction"] in {"raises", "lowers"} for f in factors)
        assert len({f["feature"] for f in factors}) == len(factors)


def test_whatif_changes_output_without_touching_inputs(bundle, example_answers):
    before = dict(example_answers)
    results = [simulate(bundle, example_answers, {"faf": f, "favc": c})
               for f, c in itertools.product(range(4), range(2))]
    assert example_answers == before
    assert len({tuple(round(x, 6) for x in r["probabilities"].values()) for r in results}) > 1


def test_run_assessment_record(bundle, example_answers):
    r = run_assessment(bundle, example_answers, "typed", 0)
    assert r["model_version"] == bundle["version"]
    assert r["profile_snapshot"] == example_answers
    assert r == run_assessment(bundle, example_answers, "typed", 0)  # same in -> same out
