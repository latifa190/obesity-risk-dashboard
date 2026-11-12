"""Production entrypoint for the provisional binary survey association model."""
from pathlib import Path
import joblib
import binary_model

class ModelLoadError(RuntimeError):
    pass

# binary-research-1: first tuned release (class-weighted); binary-research-2: calibration-safe tuning.
SUPPORTED_VERSIONS = {"binary-research-1", "binary-research-2", "binary-research-3"}

def load_model(path=None):
    path = Path(path or binary_model.MODEL)
    try:
        bundle = joblib.load(path)
        if bundle.get("version") not in SUPPORTED_VERSIONS or bundle.get("features") != binary_model.FEATURES:
            raise ValueError("Incorrect model version or features")
        return bundle
    except Exception as exc:
        raise ModelLoadError(f"Could not load binary model: {exc}") from exc

def predict(bundle, vector):
    import schema
    if len(vector) != len(schema.FEATURE_ORDER):
        raise ValueError("Invalid feature vector")
    answers = dict(zip(schema.FEATURE_ORDER, vector))
    result = binary_model.predict(bundle, answers['age'],
        schema.OPTIONS['gender'][int(answers['gender'])],
        'yes' if int(answers['family_history']) == 1 else 'no', int(answers['faf']))
    p = result['probability_bmi_25_plus']
    probs = {'BMI_below_25': 1-p, 'BMI_25_plus': p}
    predicted = 'BMI_25_plus' if p >= 0.5 else 'BMI_below_25'
    interval = binary_model.predict_interval(bundle, answers['age'],
        schema.OPTIONS['gender'][int(answers['gender'])],
        'yes' if int(answers['family_history']) == 1 else 'no', int(answers['faf']))
    return {'predicted_class':predicted, 'probabilities':probs, 'interval': interval,
            'confidence':'Moderate', 'probability_bmi_25_plus':p}
