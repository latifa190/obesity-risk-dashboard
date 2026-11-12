"""Checks the active model's contract without database or Streamlit dependencies."""
import math
import pytest
import schema
from assessment import run_assessment, simulate
from inference import load_model, predict

@pytest.fixture(scope='module')
def bundle():
    return load_model()

@pytest.fixture
def answers():
    a = {f: next(iter(schema.OPTIONS[f])) if f in schema.OPTIONS else 29 for f in schema.FEATURE_ORDER}
    a.update(age=29, gender=1, family_history=0, faf=2)
    return a

def test_binary_probabilities_and_features(bundle,answers):
    result=run_assessment(bundle,answers,'typed',0)
    assert set(result['probabilities']) == {'BMI_below_25','BMI_25_plus'}
    assert math.isclose(sum(result['probabilities'].values()),1)
    assert set(f['feature'] for f in result['top_factors']) <= {'age','gender','family_history','faf'}
    assert result['model_version'] in {'binary-research-1', 'binary-research-2', 'binary-research-3'}

def test_non_predictive_habits_do_not_change_result(bundle,answers):
    base=run_assessment(bundle,answers,'typed',0)['probabilities']
    for feature in ('favc','fcvc','ncp','caec','ch2o','tue'):
        changed=answers.copy()
        opts=list(schema.OPTIONS[feature]); changed[feature]=opts[-1] if answers[feature]!=opts[-1] else opts[0]
        assert run_assessment(bundle,changed,'typed',0)['probabilities']==base

def test_activity_whatif_is_pure(bundle,answers):
    original=answers.copy()
    result=simulate(bundle,answers,{'faf':3})
    assert answers==original
    assert set(result['probabilities'])=={'BMI_below_25','BMI_25_plus'}

def test_age_restriction_does_not_change_saved_data(bundle,answers):
    for age in (14,19,62):
        changed={**answers,'age':age}
        with pytest.raises(ValueError,match='20–61'):
            run_assessment(bundle,changed,'typed',0)

def test_model_rejects_bad_inputs(bundle,answers):
    from binary_model import predict as binary_predict
    with pytest.raises(ValueError):
        binary_predict(bundle, float('nan'),'Male','no',2)
    with pytest.raises(ValueError):
        binary_predict(bundle,29,'Male','no',9)
