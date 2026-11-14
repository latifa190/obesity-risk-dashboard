from assessment import run_assessment, same_inputs


def test_same_inputs_detects_identical_and_changed(bundle, example_answers):
    a = run_assessment(bundle, example_answers, "typed", 0)
    saved = {**a, "profile_snapshot": {k: float(v) for k, v in a["profile_snapshot"].items()}}  # JSON round trip
    assert same_inputs(a, saved)
    assert not same_inputs(a, None)
    b = run_assessment(bundle, {**example_answers, "faf": 0}, "typed", 0)
    assert not same_inputs(b, saved)                       # different exercise answer
    assert not same_inputs({**a, "activity_source": "watch", "activity_days_used": 7}, saved)
    assert not same_inputs({**a, "model_version": "binary-research-2"}, saved)
