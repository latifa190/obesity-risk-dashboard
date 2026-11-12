# Binary model tuning and validation (binary-research-3)

Run from the project root (Python 3.12, requirements installed):

```powershell
.\.venv\Scripts\python.exe tune_binary_model.py      # nested CV report + saves the deployed model (~1 min)
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m streamlit run app.py
```

`binary_model.py` now only writes the algorithm comparison (`binary_model_validation.json`); it no longer
overwrites the deployed model.

## Method
- Same four pre-specified predictors: age, gender, family history of overweight, physical activity (FAF).
  Height and weight are used **only** to derive the BMI ≥ 25 label.
- Logistic regression, L2, **no class weighting**. Only the regularisation strength C is tuned
  (0.01–3), by **log loss**, because the dashboard displays the probability ("about N in 10").
- Nested CV: outer stratified 5 folds × 10 repeats; inner stratified 5-fold GridSearchCV. The untuned model
  and an age + gender + family-history model are scored on the **same outer folds**, and differences are tested
  with the Nadeau–Bengio corrected resampled t-test.
- Reported: AUC (with bootstrap 95% CI), Brier score, log loss, calibration slope, mean predicted minus observed,
  calibration table, confusion matrix at 0.5.

## Why the first tuned version (binary-research-1) was replaced
Evaluated on identical folds (see `review_nov12_tuning.md`):
- Tuning gave no gain in ranking (AUC 0.688 pooled vs 0.708 untuned; per-fold difference +0.0005, p = 0.96).
- `class_weight="balanced"` inflated every probability: mean prediction 0.49 vs a true rate of 0.41, so the
  dashboard overstated users' risk by 4–9 percentage points.
- The grid (L1/L2, two solvers, C up to 100) chose 6–12 different settings across folds: noise, not signal.

## Results (binary-research-3)
See `binary_tuned_nested_cv.json`. AUC 0.718 per fold (pooled 0.712, 95% CI 0.655–0.768); calibration slope
0.99; mean predicted minus observed −0.001. No significant difference from the untuned model, from
age + gender + family history alone (AUC 0.716, p = 0.89), or from the previous four-level activity coding
(AUC 0.709, p = 0.32).

## Activity coding (changed in binary-research-3)
Activity enters the model as "any regular exercise" (answers 1–3) versus "none" (answer 0). In the 334 adults
the share with BMI ≥ 25 was 51% for "none" and 35%, 34% and 36% for the three higher answers, so a 0–3 scale
made the what-if panel show a steady benefit that the data do not support. The yes/no coding has stronger
in-sample support (likelihood-ratio p = 0.008 versus 0.051) but was chosen after seeing this pattern, so it is
**exploratory** and must be confirmed on new data.

## Ranges shown to users
The saved model stores 500 bootstrap refits. Each estimate is shown with the 2.5–97.5 percentile range of those
refits (typically 14–21 percentage points wide), so the display does not imply more precision than 334 people give.

## Limitations
- The first 498 rows are the dataset's ordered candidate original block (every answer a whole number;
  fractional synthetic rows begin at row 499). This is strong but not formal proof of provenance.
- 334 adults; no external or UAE test set. Accuracy comes mostly from age, gender and family history.
- Associations from a cross-sectional survey; activity effects are not causal. Not clinically validated.
