# Independent audit of the obesity-risk model

*Personalized Obesity Risk Dashboard: audit of the habits model before approval. 7 November 2026.*
Every number below comes from a script in `reports/audit/` and its saved output in `reports/audit/results/`.
Experiment IDs (E1 to E8) point to those files.

---

## 1. Verdict

**The current model (v1.2: a 7-class random forest on 14 answers) is not suitable for its stated purpose.**
That purpose is to place a real person in one of seven weight classes from their habits, and to tell them which habit changes would lower that class.

1. **The headline score mostly measures synthetic data.**
   - 77% of the UCI file was generated with SMOTE.
   - On synthetic test rows the model scores 0.888 accuracy; on real respondents it scores 0.553 (E1.1).
2. **Even the real-row score is inflated by leakage.**
   - SMOTE rows are interpolations of real people, so a random split leaves near-copies of test people in training.
   - Removing those copies lowers the 4-group Macro-F1 from 0.463 to 0.361 (p < 0.001) (E1.2).
3. **Measured honestly, the habit answers add no proven accuracy.**
   - For telling apart people with BMI ≥ 25, every model tested reaches AUC 0.65–0.73 (except one neural network that failed to learn, at 0.52).
   - Age, gender and family history alone reach 0.71.
   - The best habit model beats that by +0.013 AUC, which is not significant (p = 0.61) (E2, E4).
4. **Seven classes cannot be supported.**
   - The Obesity II and III classes come from 11 and 3 real people.
   - On real respondents the model recalls 0% of both (E3).
5. **Its habit advice can point the wrong way.**
   - In the model, the most influential habit is snacking. People who snack "frequently" or "always" are predicted to weigh *less* (E3).
   - Several survey associations look like reverse causation: heavier people report dieting.
6. **Its probabilities are overconfident on real people.**
   - At 60–80% stated confidence it is right 49% of the time (E3).

**What the data does support** is a small, calibrated logistic regression. It gives the chance of BMI ≥ 25 for adults with a similar profile, trained only on the 335 real adult respondents (v2.0, `risk_model.py`).

- **Accuracy:** AUC 0.710 (95% CI 0.656–0.765).
- **Calibration:** error of 0.037; for example, 0.76 predicted vs 0.84 observed in the highest band.
- **Better than quoting the base rate:** Brier score 0.208 vs 0.242.
- **Stable:** every coefficient keeps its sign in ≥ 97% of 1,000 resampled refits.
- **Honest about its limits:** its accuracy comes almost entirely from age, gender and family history. Physical activity is kept as the single habit input because:
  - its association is consistent and points the expected way;
  - it is supported by external evidence;
  - the Apple Watch measures it.

  It does not measurably improve accuracy on this data, and the report says so.

The habit side of the dashboard should therefore give guideline-based feedback rather than model-predicted effects. Measured BMI, already built, should be the indicator of current status. Section 11 lists what changes in the app.

---

## 2. What the model must do, and which qualities matter most

| Item | Confirmed from the project |
|---|---|
| Purpose | Show UAE adults how their habits relate to obesity risk, and which habits to work on (what-if panel, Apple Watch activity) |
| Users | Adults 20–61 (app limit since v1.1); results are read by lay users and optionally a physician |
| Output | Currently one of 7 weight classes with a confidence %, SHAP explanation and what-if effects |
| Inputs | 14 questionnaire answers (height and weight deliberately excluded, since the labels are BMI bands) |
| Training data | UCI "Estimation of obesity levels" (Mexico, Peru, Colombia; online survey + SMOTE) |
| Not available | Any UAE data with outcomes; respondent IDs; which synthetic row came from which person (traced in E1) |

**Which qualities matter most, in order, and why:**

1. **Validity on real people.** Lay users act on the output.
2. **Calibration.** A displayed "75%" must mean roughly 3 in 4.
3. **Correct direction of habit effects.** The what-if panel turns the model's associations into advice.
4. **Stability and robustness.** A one-option change in a self-reported answer should not swing the result.
5. **Interpretability.**
6. **Accuracy.**

High accuracy on synthetic rows serves none of these.

---

## 3. Pipeline and dataset audit

| Area | Finding | Evidence |
|---|---|---|
| Real vs synthetic | 489 of 2,087 de-duplicated rows are real (23%, matching the dataset paper). All 282 Normal-weight rows are real; 0 synthetic | `data.py`; crosstab in E1 |
| Class support in real data | Insufficient 33, Normal 282, OW I 55, OW II 58, Ob I 47, **Ob II 11, Ob III 3** | E1 |
| How the synthetic rows were made | Synthetic rows lie 0.52 (median, standardised) from the line between two real rows of their class, vs 1.22 from the nearest single real row. This is the SMOTE signature. Ob II's 286 synthetic rows trace to 11 real people; Ob III's 321 to 3 | `data.py` |
| Label quality | Labels match BMI bands computed from height and weight in 98.8% of rows | `data.py` |
| Synthetic artefacts | 86% of synthetic rows have fractional ages (real: 0%). Rounding them changes only 1.7% of predictions, so this is a minor leak | E3 |
| Missing values, duplicates | None missing; 24 exact duplicates removed before splitting (correct) | `training.py` |
| Preprocessing | Fitted inside the pipeline (no leakage). Ordinal answers rounded; one-hot for transport; RF needs no scaling. Same encoder at training and serving (good) | code review |
| Real population | Online survey of young Latin-American adults (real median age 21; only 37 aged 35+). No UAE data, no ethnicity or nationality | E3 |
| Biggest evaluation flaw | Random splits over all rows mix synthetic copies of a test person into training. The data has no person IDs, so a group split isn't possible directly. E1 rebuilds the groups by tracing each synthetic row to its two real parents | E1.2 |

---

## 4. Is the reported performance trustworthy? (E1)

**E1.1: The project's own split** (random 80/20 over adults, 5 seeds), scoring the same predictions separately:

| Test rows | n per split | 7-class accuracy | 7-class Macro-F1 | 4-group accuracy |
|---|---|---|---|---|
| All (as reported) | 311 | 0.815 | 0.796 | 0.841 |
| Synthetic only | 243 | 0.888 | 0.756 | 0.916 |
| **Real only** | 68 | **0.553** | **0.330** | **0.570** |

**E1.2: The trustworthy protocol.**

- **Test rows:** real respondents only, 5-fold × 4 repeats.
- **Training sets compared:**
  - (a) everything else, as the project does (*contaminated*);
  - (b) only synthetic rows whose traced parents are both outside the test fold (*decontaminated*);
  - (c) real rows only.

| RF v1.2 on real test rows | 4-group Macro-F1 | 4-group QWK | AUC for BMI ≥ 25 | 7-class accuracy | Log loss |
|---|---|---|---|---|---|
| Trained contaminated | 0.463 | 0.412 | 0.751 | 0.528 | 1.117 |
| **Trained decontaminated** | **0.361** | 0.312 | 0.714 | 0.475 | 1.221 |
| Demographics only (RF, decontaminated) | 0.340 | 0.238 | 0.671 | 0.468 | 1.276 |
| Always predict "healthy" | 0.183 | 0 | 0.50 | — | 1.098 |

- Contaminated minus decontaminated: Macro-F1 **+0.104, p < 0.001** (Nadeau–Bengio corrected t-test).
- Decontaminated minus demographics only: Macro-F1 +0.021, **p = 0.53**.
- The decontaminated RF's log loss (1.221) is *worse than quoting the base rates* (1.098). Synthetic rows make the obese classes look about as common as healthy weight, while in the real data obesity is about 12%.

**Conclusion:** the honest estimate of today's model is the decontaminated row. The project's reported 0.80 should not be presented as real-world accuracy.

---

## 5. Baseline: the current model in detail (E3, decontaminated, real respondents)

| True ↓ / predicted → | Insuff. | Normal | OW I | OW II | Ob I | Ob II | Ob III | Recall |
|---|---|---|---|---|---|---|---|---|
| Insufficient (33) | 8 | 20 | 1 | 2 | 2 | 0 | 0 | 0.24 |
| Normal (282) | 21 | 202 | 20 | 19 | 15 | 5 | 0 | 0.72 |
| Overweight I (55) | 1 | 31 | 12 | 6 | 4 | 1 | 0 | 0.22 |
| Overweight II (58) | 4 | 24 | 3 | 15 | 10 | 2 | 0 | 0.26 |
| Obesity I (47) | 1 | 18 | 7 | 11 | 5 | 4 | 1 | 0.11 |
| Obesity II (11) | 0 | 5 | 0 | 4 | 2 | 0 | 0 | 0.00 |
| Obesity III (3) | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0.00 |

- The most common error is calling overweight or obese people "Normal": 79 of 174.
- Confidence vs actual accuracy (7-class):

  | Stated confidence | Actually correct |
  |---|---|
  | 0.36 | 0.33 |
  | 0.50 | 0.43 |
  | 0.71 | 0.49 |
  | 0.85 | 0.72 |

  So the model is overconfident everywhere above 0.4.

---

## 6. Stress tests (E3)

| Test | Result | Meaning |
|---|---|---|
| One-option change to a single answer (real adults) | Prediction changes for **39%** (gender), **36%** (family history), 22% (snacking), 18% (high-calorie food), 6% (activity), 5% (screen time), 2% (smoking) | Output is driven mainly by things a user cannot change |
| Habit direction: mean predicted level by answer (0 = Insufficient … 6 = Obesity III) | Snacking never/sometimes 2.16/2.21 vs **frequently/always 1.42/1.45**; high-calorie food no/yes 1.78/2.03; activity 0→3: 2.00→1.83; vegetables, water, smoking, calorie monitoring, alcohol, screen ≈ flat | The biggest habit lever in the what-if panel runs backwards |
| Same person, different training folds | Same 7-class prediction 80% of the time | Moderate instability |
| Subgroups (4-group accuracy / AUC for BMI ≥ 25) | Women 0.53 / 0.74; men 0.50 / 0.71; under 20: 0.53 / **0.64**; 26+: **0.40** / 0.72; family history yes **0.39** vs no 0.69 | Weakest for the groups most at risk |
| Grouped permutation importance (drop in Macro-F1) | Demographics 0.093; eating 0.062; activity/screen/transport 0.025; smoking/calorie monitoring/alcohol 0.009. Screen time, calorie monitoring, alcohol and smoking ≈ 0 | Several questions contribute nothing |
| Learning curve, real-only logistic regression (AUC) | 96 rows 0.683 → 193 rows 0.691 → 291 rows 0.700 → 391 rows 0.710 | More real data helps, slowly |

---

## 7. Alternative algorithms (E2)

- **Setup:** 15 candidates, the same 20 real-respondent test folds, the same metrics.
- **Target:** 4 groups (under / healthy / overweight / obese).
- **Training:** each candidate trained on real rows only, and on the decontaminated set.
- **Why these candidates:**
  - linear and ordinal models, because the classes are ordered and the data is small;
  - trees, RF, extra trees and histogram gradient boosting, for interactions and nonlinear effects;
  - SVM, kNN and MLP, for different inductive biases;
  - naive Bayes, a strong small-data baseline.

  XGBoost, LightGBM and CatBoost weren't installed. Histogram gradient boosting is the same family (LightGBM-style).

| Best of each, real test rows | Training | 4-group Macro-F1 | QWK | AUC for BMI ≥ 25 | Calibration error |
|---|---|---|---|---|---|
| RF v1.2 (current) | decontaminated | **0.358** | **0.322** | 0.716 | 0.201 |
| Hist gradient boosting | decontaminated | 0.335 | 0.272 | 0.690 | 0.185 |
| Hist gradient boosting | real | 0.317 | 0.262 | 0.691 | 0.163 |
| Ordinal logistic regression | decontaminated | 0.304 | 0.252 | 0.682 | 0.214 |
| Ordinal logistic regression | real | 0.273 | 0.218 | 0.714 | **0.036** |
| Demographics-only logistic regression | real | 0.236 | 0.257 | 0.713 | 0.144 |
| All others (DT, ET, SVM, kNN, NB, MLP, plain LR) | either | 0.195–0.321 | −0.03–0.26 | 0.52–0.71 | 0.03–0.25 |

**Findings:**

- No algorithm separates the four groups well (Macro-F1 ≤ 0.36).
- Every model's AUC for BMI ≥ 25 falls in the band set by demographics alone.
- There is a trade-off:
  - synthetic training data improves how predictions spread across the groups, but ruins calibration;
  - real-only training is calibrated, but collapses towards "healthy".
- The ceiling comes from the information in the data, not from the choice of algorithm.

---

## 8. Optimisation, target choice and input selection (E4–E7)

**Target.**

- 7 classes: unsupported (Section 5).
- 4 groups: barely above the base rates (Section 7).
- **BMI ≥ 25 (overweight or obese) vs not:**
  - 36% of real respondents (41% of real adults);
  - every real person counts;
  - fits the dashboard's purpose;
  - gives the most stable estimates.

  This is the recommended target.

**Is there any habit signal?**

- **In-sample (all 489 real respondents):**
  - Adding the 11 habit answers to age, gender and family history improves an unpenalised logistic model (likelihood-ratio χ² = 38.3, df = 18, **p = 0.003**).
  - Eating answers: p = 0.004. Activity, screen and transport: p = 0.27. Smoking, calorie monitoring and alcohol: p = 0.32.
- **Univariate (Holm-adjusted):** the strongest association is age (V = 0.35), then family history (V = 0.20). Every habit has V ≤ 0.18, and several run counter to health guidance:
  - high-calorie food "yes": 34% have BMI ≥ 25, against 39% for "no";
  - more meals: fewer overweight;
  - most water: more overweight;
  - vegetables and calorie monitoring: no association.
- **Out of sample:**
  - No habit model beats demographics.
  - The best is RF on decontaminated data, reweighted to the real class mix: AUC 0.726 vs 0.710 (+0.013, p = 0.61).
  - Logistic regression on all 14 answers: +0.006 (95% CI −0.022 to +0.034).

**Calibration and class imbalance.**

- Models trained with synthetic rows predict a mean risk of 0.44–0.49 against a real rate of 0.36. Reweighting synthetic rows to the real class mix only partly fixes this (calibration error 0.052–0.167).
- Real-only logistic regression is calibrated without any extra step (error 0.03–0.04). So Platt or isotonic scaling and threshold tuning would add nothing, and weren't pursued.
- Class weighting ("balanced") raises Macro-F1 but harms calibration and accuracy. Use none.

**Regularisation.**

- The strength C was chosen inside each training fold (nested CV on log loss).
- Choices: C = 0.03 or 0.1 for 14 inputs; 0.3 for the final 4.
- Stronger regularisation of the RF (leaf 10, depth 8) lowered performance (E2).

**Training ages (E6).**

- Training on all real ages vs real adults only, tested on adults: −0.008 AUC, p = 0.35.
- Adults only is kept because it matches the app's users and keeps one rule for training and use.

**Inputs (E7, real adults, identical folds).**

| Inputs | AUC | Brier | vs age + gender + family history |
|---|---|---|---|
| Age, gender, family history (3) | 0.706 | 0.2105 | — |
| + physical activity (4) | 0.705 | 0.2096 | −0.002, p = 0.88 |
| + activity + transport (5) | 0.700 | 0.2105 | −0.006, p = 0.58 |
| + eating answers (8) | 0.713 | 0.2090 | +0.006, p = 0.73 |
| All 14 | 0.701 | 0.2109 | −0.004, p = 0.88 |

Accuracy cannot choose between these options, so the choice rests on validity and purpose. **Physical activity** is the only habit with a consistent association in the expected direction:

- all ages: coefficient −0.30, 95% CI −0.51 to −0.10;
- adults only: −0.23, CI −0.50 to +0.02, negative in 97% of resamples, so borderline;
- it is supported by external evidence and measured by the watch.

The other habits are left out because their associations are weak, unstable, or point the wrong way.

**Not tested** (and why):

- SMOTE inside the folds: reweighting, the closest cheap check, didn't help.
- Stacking or voting ensembles: every candidate hits the same ceiling, so there is no complementary signal to combine.
- XGBoost, LightGBM, CatBoost: not installed; histogram gradient boosting is the same family.
- An external UAE validation set: none exists.

---

## 9. Recommended model (v2.0, implemented in `risk_model.py`)

| Item | Setting |
|---|---|
| Outcome | BMI ≥ 25 (overweight or obese), shown as "about N in 10 adults with a similar profile" plus lower / similar / higher than the 41% average (±12 points) |
| Algorithm | L2 logistic regression, no class weighting, no extra calibration step |
| Inputs | Age, gender, family history, physical activity (questionnaire answer, or watch-derived days) |
| Preprocessing | Standardise the 4 inputs (pipeline-fitted), validation via `schema.encode_features` |
| Hyperparameter | C from {0.01, 0.03, 0.1, 0.3, 1}, by 5-fold CV on log loss → **0.3** |
| Training data | Real adult respondents only (n = 335); no synthetic rows |
| Validation | Nested, repeated stratified 5-fold CV (10 repeats), bootstrap 95% CIs |
| Explanation | Exact additive contributions (coefficient × centred value; sums to the logit), no SHAP needed |

**Validated performance** (`reports/risk_model_validation.md`):

- AUC **0.710** (95% CI 0.656–0.765). Demographics alone score 0.712; adding physical activity changes AUC by +0.001 (CI −0.018 to +0.020).
- Brier score 0.208, against 0.242 for quoting the base rate. Calibration error 0.037.

Calibration by band:

| Predicted | 0.17 | 0.28 | 0.43 | 0.56 | 0.76 |
|---|---|---|---|---|---|
| Observed | 0.13 | 0.32 | 0.42 | 0.47 | 0.84 |

Coefficients (standardised; positive raises the chance of BMI ≥ 25):

| Input | Coefficient | 95% CI |
|---|---|---|
| Age | +0.71 | 0.47 to 1.04 |
| Family history | +0.39 | 0.16 to 0.61 |
| Gender (male) | +0.28 | 0.06 to 0.50 |
| Physical activity | −0.23 | −0.50 to +0.02 |

**Example.** A 29-year-old man with a family history of overweight:

| Activity answer | Chance of BMI ≥ 25 |
|---|---|
| 0 (none) | 0.68 |
| 1 | 0.63 |
| 2 | 0.58 |
| 3 (most active) | 0.52 |

This is a modest, honest association, not a promise of weight change.

**Why this beats the current model and the other candidates.**

- Its discrimination matches the best honest result of any model (0.71–0.73).
- It is the only candidate that is calibrated, stable and exactly explainable.
- Its habit effect points the expected way.
- It doesn't depend on synthetic data.
- It is simpler, with 4 inputs instead of 14.

**Demonstrated vs not yet demonstrated.**

| Status | Claims |
|---|---|
| Demonstrated here | Calibration, stability, equal discrimination, the leakage findings, the wrong-direction habit effects in v1.2 |
| Supported by research, not tested here | Physical activity lowers obesity risk (WHO 2020). Self-reported activity is noisier than device-measured activity, so watch data should help |
| Hypotheses | A UAE sample would show similar coefficients; watch-measured activity would strengthen the activity effect |
| Needs more data | Any validated use of the eating and other habit answers; any accuracy claim for UAE users; more than 2 outcome groups |

---

## 10. Limitations audit

| # | Category | Limitation | Impact | Fix | Priority |
|---|---|---|---|---|---|
| 1 | Evaluation validity | Random splits leak SMOTE copies of test people; synthetic rows inflate scores (E1) | Reported 0.80 is not real-world accuracy | Evaluate on real rows only (done, v2) | Critical |
| 2 | Data | Only 489 real rows (335 adults); 11 Ob II and 3 Ob III people | Fine-grained classes impossible | Binary outcome (done); collect data | Critical |
| 3 | Validity of advice | Survey associations partly reverse-causal; v1.2 what-if advice can point the wrong way | Users could be misled | Guideline-based habit feedback; activity only in the model | Critical |
| 4 | Population | Latin-American online sample, median age 21, few over 35; no UAE data | Unknown accuracy for UAE adults | Local validation study (Section 13) | High |
| 5 | Performance | AUC ≈ 0.71: moderate; mostly age, gender, family history | Individual predictions are uncertain | Present as a population statement, never a diagnosis | High |
| 6 | Calibration | v1.2 overconfident (stated 0.71 → actually 0.49) | Displayed % misleading | v2 calibrated (error 0.037) | High (fixed in v2) |
| 7 | Subgroups | Under-20s weakest (AUC 0.64 in E3); only 37 real respondents aged 35+ | Less reliable for older adults | Show the age range of the evidence; collect older data | Medium |
| 8 | Heuristic | The "likely real" tag is inferred from whole-number answers (matches the paper's 23%) | A few rows could be misclassified | State it; results matched the paper's real share | Medium |
| 9 | Labels | BMI-based labels don't capture body composition | Muscular people misclassed | Stated in app (BMI note) | Low |
| 10 | Deployment | Pickle tied to scikit-learn 1.8; no monitoring of live inputs | Silent breakage on upgrade | Pinned version; reproducibility test (done) | Low |

---

## 11. What to change in the code

| File | Change | Status |
|---|---|---|
| `risk_model.py` | **New.** Training, nested CV, `predict_risk()`, report writer | Done |
| `models/risk_model.pkl` | **New.** v2.0 bundle (with CV metrics, C, base rate) | Done |
| `tests/test_risk_model.py` | **New.** 7 tests: metadata and honesty bounds, real-adults-only training, exact explanations, activity and age direction, invalid inputs, reproducibility | Done |
| `reports/audit/` | **New.** All experiments, results, logs | Done |
| `training.py`, `models/model.pkl` (v1.2) | **Keep for now** so the current app runs. Delete once the app uses v2 | Kept |
| `app_pages/assessment.py`, `ui.py` (`result_card`) | Show "about N in 10 adults with a similar profile have BMI ≥ 25" and lower/similar/higher, instead of 7 classes | To do (needs team decision) |
| `explain.py` | Replace SHAP with `predict_risk()["contributions"]` (exact for a linear model) | To do |
| what-if panel | Activity only (model-based); other habits → guideline feedback (WHO activity, diet, screen-time guidance), labelled as guidance, not prediction | To do |
| `bmi.py` `compare()` | Map probability level (lower/similar/higher) instead of the 7-class habit group | To do |
| `storage.py` | Store `probability` and `model_version` with each assessment | To do |
| `app_pages/physician.py`, history charts | Plot probability over time instead of class | To do |

---

## 12. Verification

- **Tests:** full suite **100 passed**, including the 7 new risk-model tests (PostgreSQL 16 for the database tests).
- **Reproducibility:**
  - retraining reproduces the saved coefficients to 1e-10 (test);
  - re-running E6 from the repo copy gave identical numbers.
- **Explanations:** the sum of the answer contributions plus the intercept term equals the model's logit exactly (test).

---

## 13. Deployment conditions and outstanding work

**When predictions should not be trusted:**

- ages outside 20–61;
- populations unlike the survey's (especially adults over 35, for whom there are few data);
- anyone asking for a diagnosis or an individual weight forecast.

**Always pair the model's output with measured BMI.**

**Monitoring:**

- log the model version with every assessment;
- review the distribution of inputs and outputs each term;
- retrain if scikit-learn changes.

**The most valuable next step is a small local validation study.** 100–150 UAE adults would answer the 14 questions and give measured height and weight with consent, which the Weight & BMI page now collects.

- With about 40% prevalence, 120 people give an AUC confidence interval of roughly ±0.10. That is enough to confirm or reject the 0.71 estimate for UAE users, but not to retrain a model.
- Developing a new model with this many inputs would need several hundred people (Riley et al., 2020).

---

## 14. References

- Palechor, F. M., & De la Hoz Manotas, A. (2019). Dataset for estimation of obesity levels based on eating habits and physical condition in individuals from Colombia, Peru and Mexico. *Data in Brief*, 25, 104344. https://doi.org/10.1016/j.dib.2019.104344
- UCI Machine Learning Repository, dataset 544 (states 77% synthetic, generated with Weka and the SMOTE filter). https://archive.ics.uci.edu/dataset/544/
- Chawla, N. V., Bowyer, K. W., Hall, L. O., & Kegelmeyer, W. P. (2002). SMOTE: Synthetic minority over-sampling technique. *Journal of Artificial Intelligence Research*, 16, 321–357.
- Vandewiele, G., et al. (2021). Overly optimistic prediction results on imbalanced data: a case study of flaws and benefits when applying over-sampling. *Artificial Intelligence in Medicine*, 111, 101987. https://doi.org/10.1016/j.artmed.2020.101987 (shows that oversampling before splitting inflates results)
- Kapoor, S., & Narayanan, A. (2023). Leakage and the reproducibility crisis in machine-learning-based science. *Patterns*, 4(9), 100804. https://pmc.ncbi.nlm.nih.gov/articles/PMC10499856
- Nadeau, C., & Bengio, Y. (2003). Inference for the generalization error. *Machine Learning*, 52, 239–281 (corrected resampled t-test).
- Frank, E., & Hall, M. (2001). A simple approach to ordinal classification. *ECML 2001*, LNCS 2167, 145–156.
- Niculescu-Mizil, A., & Caruana, R. (2005). Predicting good probabilities with supervised learning. *ICML 2005*.
- Riley, R. D., et al. (2020). Calculating the sample size required for developing a clinical prediction model. *BMJ*, 368, m441.
- Collins, G. S., Reitsma, J. B., Altman, D. G., & Moons, K. G. M. (2015). Transparent reporting of a multivariable prediction model for individual prognosis or diagnosis (TRIPOD). *Annals of Internal Medicine*, 162(1), 55–63.
- World Health Organization (2020). *WHO guidelines on physical activity and sedentary behaviour.*
- scikit-learn 1.8 documentation: probability calibration; `LogisticRegression`; `GridSearchCV`.
