import json
import math
from pathlib import Path
from inference import load_model
from binary_model import predict

ROOT = Path(__file__).resolve().parents[1]

def test_tuned_model_metadata_and_predictions():
    bundle = load_model()
    assert bundle['tuning']['method'] == 'GridSearchCV'
    assert bundle['provenance_verified'] is False
    result = predict(bundle, 29, 'Male', 'no', 2)
    assert 0 <= result['probability_bmi_25_plus'] <= 1
    assert math.isclose(sum(result.values()), 1)

def test_nested_evaluation_report():
    report = json.loads((ROOT/'reports'/'binary_tuned_nested_cv.json').read_text())
    assert report['sample_size'] == 334
    assert 'UNVERIFIED' in report['warning']
    assert 'accuracy' in report['outer_fold_metrics']
    assert 'roc_auc' in report['outer_fold_metrics']
    assert report['final_best_params']
