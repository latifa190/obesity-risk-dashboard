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
    assert out.stdout.strip() in schema.CATEGORY_LABELS


def test_bundle_metadata(bundle):
    assert bundle["feature_order"] == schema.FEATURE_ORDER
    assert bundle["version"] and bundle["trained_at"]
    assert "scikit-learn" in bundle["library_versions"]


def test_prediction_shape_and_determinism(bundle, example_answers):
    v = schema.encode_features(example_answers)
    a, b = inference.predict(bundle, v), inference.predict(bundle, v)
    assert a == b
    assert list(a["probabilities"]) == schema.CATEGORY_LABELS
    assert sum(a["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert a["confidence"] in {"High", "Moderate", "Low"}


def test_missing_model_raises_clean_error(tmp_path):
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(tmp_path / "nope.pkl")
    bad = tmp_path / "bad.pkl"
    bad.write_bytes(b"not a pickle")
    with pytest.raises(inference.ModelLoadError):
        inference.load_model(bad)
