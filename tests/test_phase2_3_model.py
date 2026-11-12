import subprocess
import sys

import pytest

import inference
import schema
from conftest import ROOT


def test_model_reloads_in_fresh_python_session():
    code = ("import sys; sys.path.insert(0, '.'); import inference, schema; "
            "b = inference.load_model(); "
            "v = [23,0,1,1,2,3,1,0,2,0,1,3,1,1]; "
            "print(inference.predict(b, v)['predicted_class'])")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() in {"BMI_below_25", "BMI_25_plus"}


def test_bundle_metadata(bundle):
    assert bundle["features"] == ["Age", "Gender", "family_history_with_overweight", "FAF"]
    assert bundle["version"] == "binary-research-3"
    assert bundle["sample_size"] > 0
    assert bundle["provenance_verified"] is False


def test_prediction_shape_and_determinism(bundle, example_answers):
    v = schema.encode_features(example_answers)
    a, b = inference.predict(bundle, v), inference.predict(bundle, v)
    assert a == b
    assert list(a["probabilities"]) == ["BMI_below_25", "BMI_25_plus"]
    assert sum(a["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert a["confidence"] in {"High", "Moderate", "Low"}


def test_missing_model_raises_clean_error(tmp_path):
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(tmp_path / "nope.pkl")
    bad = tmp_path / "bad.pkl"
    bad.write_bytes(b"not a pickle")
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(bad)


def test_old_seven_class_model_is_rejected(tmp_path):
    """A bundle from the retired 7-class model (or any unknown version) must never be served."""
    import joblib
    import inference
    good = inference.load_model()
    old = tmp_path / "model.pkl"
    joblib.dump({**good, "version": "1.0.0"}, old)
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(old)
    wrong = tmp_path / "wrong_features.pkl"
    joblib.dump({**good, "features": ["Age"]}, wrong)
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(wrong)


def test_saved_model_reproduces_from_training():
    """Refitting on the same 334 adults with the saved C gives the saved coefficients."""
    import numpy as np
    import binary_model
    import inference
    bundle = inference.load_model()
    df = binary_model.load_candidate_data()
    assert len(df) == bundle["sample_size"] == 334
    m = binary_model.pipeline("Logistic Regression").set_params(**bundle["tuning"]["best_params"])
    m.fit(df[binary_model.FEATURES], df["target"])
    np.testing.assert_allclose(m.named_steps["classifier"].coef_, bundle["model"].named_steps["classifier"].coef_, atol=1e-8)
