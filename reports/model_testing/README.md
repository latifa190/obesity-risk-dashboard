# Model testing (binary-research-3)

Run from the project root: `python reports/model_testing/run_model_tests.py` (about 3 minutes).
Outputs are written to `results/`. Every number in report Section 6.2 comes from `results/results.json`
or `results/performance.json`.

## Three parts, kept strictly apart

| Part | Data | What it can show | What it cannot show |
|---|---|---|---|
| **A. Genuine evaluation** | The 334 real adult survey respondents (UCI rows 1–498, ages 20–61). Nested, repeated stratified 5-fold CV × 10; C tuned inside each training fold only | Predictive performance: AUC, calibration, per-class precision/recall/F1, confusion matrix, subgroup results | Performance for UAE residents (no UAE outcome data exists) |
| **B. Synthetic behaviour scenarios** | Invented test profiles, labelled `SYNTHETIC=True` in every file. Never used for training, tuning or evaluation of accuracy | Whether the model and app behave as designed: direction of effects, invariance, input validation, explanation consistency, behaviour under a UAE-like population shift | Accuracy, for any group. A plausible output for a synthetic 55-year-old man says nothing about how well the model works for older men |
| **C. Dashboard vs model** | The 16 synthetic archetypes from Part B, run through the real app (Streamlit AppTest) | That the screen shows exactly what the model computes (headline, range, explanation arrows) and that the saved value equals the model's | Anything about accuracy |

## Sources and assumptions for the synthetic scenarios

The model has four inputs (age, gender, family history of overweight, any regular exercise). The
questionnaire's other ten answers do not enter the model; they drive guidance only. Sleep, mental health
and heat exposure are not collected by the questionnaire or used by the model, so they could not be tested.

| Element | Basis | Status |
|---|---|---|
| UAE reference prevalence of BMI ≥ 25 | UAE National Health Survey 2017–18 (WHO STEPS, measured, Emirati nationals 18–69), as reported by the World Obesity Observatory: men 70.7% (38.5% overweight + 32.2% obesity), women 71.1% (29.3% + 41.8%) | Published; covers Emirati nationals only. No equivalent verified figure for expatriates was found |
| UAE obesity (BMI ≥ 30) by sex and nationality | FCSC open data (2012–2021), already used on the app's UAE page; Emirati men 32.2%, women 41.8% (same survey) | Published |
| Healthy activity level | WHO 2020 guidelines: 150–300 minutes of moderate activity a week | Published |
| Age distribution of the synthetic population (20–24: 14%, 25–34: 34%, 35–44: 28%, 45–54: 16%, 55–61: 8%) | No verified UAE adult age distribution was retrieved | **Assumption** |
| Share with a family history (50%) and with no regular exercise (50%) | No verified UAE figures were retrieved | **Assumption**, tested at 30% and 70% as a sensitivity check |
| Sex ratio 50/50 | Chosen to match the Emirati survey population the reference figure describes | **Assumption** |
| Heights and weights of the 16 archetypes | Chosen to give BMI values across all categories and the 25.0 boundary | Invented for testing the BMI page; no claim of representativeness |

## Main results (details in report Section 6.2)

- **Genuine (Part A):** AUC 0.712; calibration error −0.001; at a 0.5 cut-off accuracy 0.663 (always-"below 25"
  baseline 0.590), recall for BMI ≥ 25 0.427, macro-F1 0.626. The dashboard's three levels separate real outcomes:
  observed BMI ≥ 25 in 23% ("lower"), 42% ("similar") and 64% ("higher").
- **Subgroups:** women AUC 0.74, men 0.69; within ages 25–29 the model barely separates people (AUC 0.55,
  95% CI 0.40–0.72); ages 40–61 have 18 people, too few for any conclusion.
- **Behaviour (Part B):** every designed property holds (age, family history, male gender and no exercise all raise
  the estimate; exercise answers 1–3 identical; the ten non-model answers never change the estimate; all invalid inputs
  rejected; explanations add up exactly).
- **Under a UAE-like population (Part B7):** the synthetic population's mean estimate is 0.62 against a published
  0.71, and the model gives men higher estimates than women, while the Emirati survey shows women slightly higher.
  This is a warning about population shift, not a measurement of accuracy.
- **Dashboard (Part C):** 16 of 16 profiles show exactly the model's output; no exceptions.
