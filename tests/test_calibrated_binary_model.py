"""Guards for the calibration-safe binary model: the dashboard SHOWS the probability, so it must not be inflated."""
import json
from pathlib import Path

import pandas as pd
import pytest

import binary_model
import ui
from inference import load_model

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def bundle():
    return load_model()


def test_tuned_for_probabilities_without_class_weighting(bundle):
    assert bundle["tuning"]["scoring"] == "neg_log_loss"
    assert bundle["model"].named_steps["classifier"].class_weight is None


def test_average_prediction_matches_the_real_rate(bundle):
    df = binary_model.load_candidate_data()
    p = bundle["model"].predict_proba(df[binary_model.FEATURES])[:, 1]
    assert abs(p.mean() - df.target.mean()) < 0.02            # a class-weighted model was +0.08


def test_dashboard_base_rate_matches_the_model(bundle):
    assert abs(ui.BASE_RATE_BMI25 - bundle["base_rate"]) < 0.005


def test_report_shows_calibration_and_paired_comparisons():
    r = json.loads((ROOT / "reports" / "binary_tuned_nested_cv.json").read_text())
    assert 0.8 <= r["calibration"]["slope_mean"] <= 1.2
    assert abs(r["calibration"]["mean_predicted_minus_observed"]) < 0.02
    assert "tuned_minus_demographics_only_roc_auc" in r["paired_comparisons"]
    lo, hi = r["pooled_roc_auc"]["bootstrap_95ci"]
    assert lo < r["pooled_roc_auc"]["mean"] < hi


def test_tables_show_the_estimate_not_a_yes_no_verdict():
    new = {"probabilities": {"BMI_below_25": 0.42, "BMI_25_plus": 0.58}, "predicted_class": "BMI_25_plus",
           "confidence_label": "Moderate"}
    old = {"probabilities": {"Normal_Weight": 0.6}, "predicted_class": "Normal_Weight", "confidence_label": "High"}
    assert ui.result_text(new) == "About 6 in 10 with BMI ≥ 25"
    assert ui.result_text(old) == ui.group_name("Normal_Weight")
    assert ui.clarity_text(new) == "—" and ui.clarity_text(old) == "High"


@pytest.mark.parametrize("p,level", [(0.15, "lower"), (0.41, "similar"), (0.58, "higher")])
def test_result_colour_level(p, level):
    assert ui.bmi25_level(p) == level
