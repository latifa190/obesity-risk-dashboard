# Personalized Obesity Risk Dashboard

A Streamlit app for adults aged 20 to 61. Users sign in with Google, answer a lifestyle questionnaire,
optionally add Apple Watch activity and their measured weight, and get:

- **A survey-based estimate**: how common BMI ≥ 25 is among survey adults of similar age, gender and
  family history, and whether they exercise regularly. It is shown as "about N in 10" with a likely range.
- **General habit guidance**: each questionnaire answer compared with published health guidance (WHO, EFSA).
  This is not a model prediction.
- **Measured BMI and weight trend**, on its own page, never mixed with the estimate.
- **History**, optional sharing with a physician, and UAE obesity statistics for context.

It is a research prototype: not a diagnosis, not clinically validated, and not tested on UAE residents.

## The model

| Item | Value |
|---|---|
| Outcome | BMI ≥ 25 (overweight or obese), from reported height and weight |
| Inputs | Age, gender, family history of overweight, any regular exercise (yes/no) |
| Algorithm | L2 logistic regression, no class weighting; C tuned on log loss |
| Training data | 334 adults from the UCI dataset's original survey block (rows 1–498); no synthetic rows |
| Validation | Nested, repeated stratified CV (outer 5 × 10, inner 5) |
| Performance | AUC 0.718 per fold (pooled 0.712, 95% CI 0.655–0.768); calibration slope 0.99 |
| Known limit | No better than age + gender + family history alone (AUC 0.716, p = 0.89) |

Why the earlier 7-class random forest was dropped, and every experiment behind these numbers:
`reports/audit/` (see its README), `reports/model_testing/` and `reports/binary_tuned_nested_cv.json`.

The activity input is coded as "any regular exercise vs none" because that is the pattern in the data
(51% with BMI ≥ 25 for none; 35%, 34%, 36% for the three higher answers). That coding was chosen after
seeing the pattern, so it is **exploratory** until confirmed on new data.

## Files

| File | Purpose |
|---|---|
| `app.py`, `app_pages/` | Navigation and pages |
| `binary_model.py`, `tune_binary_model.py` | Data loading, model, nested CV, training (`python tune_binary_model.py`) |
| `inference.py`, `explain.py`, `assessment.py` | Loading the model, estimate and range, exact contributions, what-if |
| `guidance.py` | Habit guidance rules (not from the model) |
| `activity.py` | Apple Watch parsing and the 7-day activity rule |
| `bmi.py` | Measured BMI, categories and the weight trend rule |
| `storage.py`, `sql/` | Database access (every query is bound to the signed-in user by `UserStore`); Supabase tables, row-level security that blocks the public API, upload functions and the questionnaire lock |
| `auth.py`, `ui.py`, `schema.py`, `uae_context.py` | Sign-in, display helpers, questionnaire definitions, UAE figures |
| `tests/` | 127 tests (`python -m pytest -q`; 7 need PostgreSQL, see `RUN_LOCALLY.md`); run on every push (`.github/workflows/tests.yml`) |

## Run locally

See `RUN_LOCALLY.md`. In short: Python 3.12, `pip install -r requirements.txt pytest`, copy
`.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` with a SQLite URL and `dev_auth = true`,
then `streamlit run app.py`. Never commit `secrets.toml`.

## Deploy

Streamlit Community Cloud with a Supabase Postgres database. Run `sql/schema.sql`, `sql/phone_upload.sql` and
`sql/questionnaire_lock.sql` once in the Supabase SQL editor; put the database URL and Google sign-in settings in the app's secrets.
