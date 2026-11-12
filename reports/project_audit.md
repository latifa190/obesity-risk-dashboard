# Independent project and technical audit

*Personalized Obesity Risk Dashboard. Audited 12 November 2026 against the final update (model `binary-research-2`, 99 tests passing). Nothing in the implementation was changed during this audit.*

Evidence labels used throughout: **Confirmed** (verified by code inspection or an executed test), **Risk** (plausible, not testable with available data), **Needs evidence** (cannot be settled without new data).

Sources of evidence: the earlier model experiments E1–E9 (`reports/audit/`, `reports/review_nov12_tuning.md`) and the new experiments run for this audit (`audit2/a1.py`, `a2.py`, with saved outputs).

---

## 1. Overall assessment

The project is now **honest but modest**. The engineering is sound for a senior design project, and the model is correctly validated. What the model can deliver, however, is much less than the project's title and original objectives promise.

- **What is true today.** The dashboard gives a calibrated estimate of how common BMI ≥ 25 is among survey adults of similar age, gender, family history and activity. Discrimination is moderate (AUC 0.70–0.71), and it comes almost entirely from three things a user cannot change.
- **What is not supported.** Three claims do not hold: that the dashboard predicts an individual's obesity risk, that it shows how habits change that risk, and that it applies to UAE adults. The first two are limited by the data; the third has never been tested.
- **Fitness for purpose.** It is sufficient as a transparent educational prototype with stated limits. It is not sufficient as a personalised risk predictor.

---

## 2. Strengths worth retaining

| Strength | Evidence |
|---|---|
| Real-respondent training only; synthetic rows excluded | Rows 0–497 are all whole-number answers; fractional (synthetic) rows start at row 498. Labels recomputed from height and weight agree 100% with the dataset's classes |
| Correct validation design | Nested, repeated stratified CV; tuning inside folds; paired comparisons with a corrected t-test; calibration reported |
| Calibrated probabilities | Slope 0.98; mean predicted minus observed −0.001; subgroup means within ±5 points (Section 4) |
| Adequate sample for a 4-parameter model | 34 events per parameter; Riley et al. criteria for shrinkage (n ≥ 212) and optimism (n ≥ 97) are met with n = 334 |
| Simple, explainable model | Logistic regression; exact additive contributions; no algorithm beat it in 15 candidates (E2) |
| Measured BMI kept separate from the estimate | Own page, own Home tile; trend stated only when the 95% CI of the slope excludes zero |
| Security design | Row-level security enabled on every table; upload codes are 192-bit random values stored only as SHA-256 hashes; upload functions callable only through two narrow RPCs |
| Test suite | 99 tests including calibration guards, storage isolation, PostgreSQL upload functions and full user flows |
| Cautious wording | "Association, not cause"; "not a diagnosis"; research-prototype notice |

---

## 3. Weaknesses, errors, limitations and risks

### 3.1 Model and data

| # | Finding | Status | Evidence | Why it matters |
|---|---|---|---|---|
| M1 | Habits contribute no measurable predictive value | Confirmed | Model vs age + gender + family history: AUC 0.709 vs 0.716 (p = 0.67). Adding activity in-sample: χ² = 3.80, p = 0.051 | The project's central idea (habits → risk) is not demonstrated |
| M2 | The activity effect is a threshold, not a gradient, but the model codes it as a gradient | Confirmed | BMI ≥ 25 rate by activity answer: none 51%; 1–2 days 35%; 2–4 days 34%; 4–5 days 36%. "Any vs none" odds ratio 0.51 (95% CI 0.30–0.83; χ² = 7.03, p = 0.008) | The what-if panel shows a steady 8–15 point drop from "none" to "4–5 days". The data show no difference between 1–2 days and 4–5 days |
| M3 | Individual estimates are imprecise, but shown to the nearest percent | Confirmed | Bootstrap 95% intervals are 14–21 points wide. Example: shown 59%, interval 52–67% | "59%" implies precision the data cannot give |
| M4 | Only 158 distinct input profiles; the model is close to an age sorter | Confirmed | AUC within age bands: 0.58 (20–22), 0.63 (23–29), 0.67 (30+) | Among people of similar age, the estimate barely separates anyone |
| M5 | Thin evidence above age 40 | Confirmed | Median age 23; 18 people aged 40+, 6 aged 50+. The app serves up to 61 and can display up to 97% | Estimates for the adults most at risk rest on a handful of people |
| M6 | Age may not be linear on the model's scale | Risk | Adding age² in-sample: p = 0.022. Out of sample, alternative age forms gave no significant gain (p = 0.09–0.17) | Mild misspecification; not worth changing without more data |
| M7 | "BMI below 25" is not "healthy" | Confirmed | 17 underweight adults sit in the negative class | Already captioned in the app; keep it |
| M8 | Population mismatch | Needs evidence | Online survey in Mexico, Peru and Colombia; no UAE records | Accuracy for UAE users is unknown |
| M9 | Provenance not formally verified | Risk | Whole-number pattern is strong but indirect; 10 exact duplicates were removed | Low; stated in the app |
| M10 | Self-reported height and weight define the label | Risk | Dataset is self-reported throughout | Self-report tends to understate weight; the label has unknown error |

### 3.2 Apple Watch link

| # | Finding | Status | Evidence | Why it matters |
|---|---|---|---|---|
| W1 | Watch-derived activity is not equivalent to the survey answer the model learned from | Risk | Model trained on self-reported "how often do you exercise". The watch counts days with ≥ 30 exercise minutes, which brisk walking can reach. Self-report and device measures agree poorly (Prince et al., 2008) | The watch could move users between activity levels for reasons unrelated to what the survey measured |
| W2 | Given M2, the watch can only matter at one boundary | Confirmed (follows from M2) | Only "none vs any" carries signal | Most watch wearers will record at least one active day, so the watch rarely changes the estimate meaningfully |
| W3 | No validation of the mapping on real users | Needs evidence | Two participants' exports were tested functionally only | Collect questionnaire and watch data together to compare |

### 3.3 Application and architecture

| # | Finding | Status | Evidence |
|---|---|---|---|
| A1 | The questionnaire collects 10 answers that nothing uses | Confirmed | Assessment page says they are "used for general guidance"; no guidance exists. Unnecessary burden and data collection |
| A2 | History chart axis is wrong for the current model | Confirmed | Axis and tooltip say "Chance of obesity (any level)"; the value is the BMI ≥ 25 estimate |
| A3 | History of the estimate is close to meaningless | Confirmed | The estimate changes only with the activity answer and birthdays. Estimates from model versions 1 and 2 are plotted on one line although version 1 was 4–9 points higher for the same person |
| A4 | What-if heading says "Try changing your habits"; only activity changes | Confirmed | `app_pages/assessment.py` |
| A5 | UAE page reports obesity (BMI ≥ 30) prevalence; the model reports BMI ≥ 25 | Risk | Users may compare "6 in 10" with a 27.8% national figure that uses a different threshold |
| A6 | Large amount of dead code and stale documentation | Confirmed | `training.py` (298 lines), `models/model.pkl`, `reports/ablation_results.*`, the BMI-vs-habits comparison panel, and `README.md` (still describes 13 questions, SHAP, a random forest and the ablation). `shap`, `numba`, `llvmlite` and `plotly` are installed but not imported by the app |
| A7 | No automated test run on upload | Confirmed | No CI workflow. Two consecutive team hand-overs arrived with a broken or failing test suite |
| A8 | Model version reuse | Confirmed | Two different models were both labelled `binary-research-1` |
| A9 | Upload RPCs have no rate limit | Risk (low) | 192-bit codes make guessing infeasible; a limit would still bound abuse |
| A10 | Title overstates the system | Confirmed | "Personalized" rests on four inputs, three of them fixed |

---

## 4. Independent assessment of performance and reliability

All figures are from real adult respondents only (n = 334; 137 with BMI ≥ 25).

| Measure | Result | Reading |
|---|---|---|
| AUC (nested 5×10 CV) | 0.709 per fold; pooled 0.704 (95% CI 0.650–0.761) | Moderate |
| AUC, age + gender + family history only | 0.716 | The model adds nothing beyond these |
| Calibration slope / mean error | 0.98 / −0.001 | Well calibrated overall |
| Sensitivity at a 0.5 cut-off | 0.41–0.44 | Unusable as a yes/no classifier; correctly not shown as one |
| "Lower / similar / higher" levels | Observed BMI ≥ 25 rates: 22% / 40% / 69% (n = 101 / 159 / 74) | The three levels are meaningful and well separated |
| Calibration by subgroup (predicted vs observed) | Women 0.38 vs 0.36; men 0.44 vs 0.45; age 20–22 0.31 vs 0.26; age 30+ 0.65 vs 0.70 | Within ±5 points everywhere |
| Discrimination by subgroup | Women 0.75; men 0.68; no family history 0.75; family history 0.65 | Weaker for men and for those with a family history |

**Reliability of earlier headline figures.** The original 0.80 accuracy is not a valid estimate of real-world performance. It was 0.89 on synthetic test rows and 0.55 on real ones, and the real-row score was itself inflated by synthetic copies of test people in training (E1). It should not appear in the report as a performance claim.

**Sample size (Riley et al., 2020).** For 4 parameters and the observed model strength (Cox–Snell R² 0.155):

| Criterion | Required n | Met with n = 334? |
|---|---|---|
| Shrinkage ≥ 0.9 | 212 | Yes |
| Small optimism | 97 | Yes |
| Overall risk within ±0.05 | 372 | Slightly short |

---

## 5. Alternative approaches worth considering

| Alternative | Case for | Case against | Verdict |
|---|---|---|---|
| **Code activity as "any regular activity: yes/no"** | Matches the observed pattern (M2); in-sample p = 0.008; out-of-sample log loss slightly better (−0.006) | Gain not significant (p = 0.22). The coding was chosen after seeing the data, so it needs confirmation on new data | Worth adopting **if labelled exploratory**; otherwise fix the what-if wording |
| **Show level and range, not a bare percentage** | Levels are well separated (22/40/69%); hides false precision (M3) | Slightly less "numeric" | Recommended |
| **A plain reference table by age band and family history** | Same accuracy as the model; nothing to mis-trust | Looks less like ML | Good for the report as a baseline, not as a replacement |
| **A larger real dataset with measured BMI** (for example, a public national health survey) | The only route to testing whether habits carry signal | Different population; significant rework; not feasible before submission | Future work |
| **More complex algorithms, more tuning** | None | 15 algorithms and three tuning schemes all reach the same ceiling (E2, E9) | Rejected on evidence |
| **Returning to 7 classes or to synthetic rows** | Higher headline numbers | Numbers are artefacts (E1); two classes rest on 11 and 3 real people | Rejected on evidence |

---

## 6. Prioritised recommendations

**Priority 1: before submission (each under a day).**

1. **Correct the claims in the report and README.**
   - State that discrimination comes from age, gender and family history.
   - State that habit effects are not demonstrated and that UAE validity is untested.
   - Remove the 0.80 figure as a performance claim; present it as the documented evaluation flaw.
   - Rewrite `README.md` for the current system.
2. **Show uncertainty.** Lead with the level ("higher than average") and "about N in 10"; add a range (for example "roughly 5 to 7 in 10") or drop the exact percentage.
3. **Fix the what-if panel.**
   - Rename it "Try a different activity level".
   - Either adopt yes/no activity coding (labelled exploratory), or add: "in the survey, the difference was between no regular activity and any".
4. **Fix the history view.**
   - Correct the axis label.
   - Never join different model versions on one line.
   - Consider charting activity itself instead of the estimate.
5. **Resolve the 10 unused questions.** Either build the guideline feedback that the page promises, or stop collecting those answers. Leaving the promise unfulfilled is the weakest point in a demo.
6. **Add a threshold note to the UAE page:** national figures are obesity (BMI ≥ 30); the estimate is BMI ≥ 25.
7. **Remove dead code and unused packages** (A6), and **add a CI workflow** that runs the tests on every push (A7).

**Priority 2: if time allows before submission.**

8. **Local validation study.** 120–150 UAE adults: questionnaire plus measured height and weight. This gives an AUC interval of about ±0.10 and a calibration check for the actual users.
9. **Watch agreement check.** For each team member and volunteer, record the questionnaire activity answer and two weeks of watch data; report how often the two agree.

**Priority 3: future work.**

10. Re-develop on a larger real dataset with measured BMI and device-measured activity, with pre-specified predictors.

---

## 7. Validation still required before results can be called dependable

| Question | Experiment | Minimum evidence |
|---|---|---|
| Does it work for UAE adults? | External validation (item 8) | AUC and calibration slope with confidence intervals |
| Is the "any activity" effect real? | Test the pre-specified yes/no coding on new data | Effect in the same direction with an interval excluding 1 |
| Does watch activity mean what the survey answer means? | Agreement study (item 9) | Weighted kappa between the two |
| Are estimates stable over time for the same person? | Repeat questionnaire after 2 weeks | Test–retest agreement of the activity answer |

---

## 8. Conclusion

**Is the current approach sufficient for its intended objectives? Partly.**

- **As software:** yes. The architecture is appropriate, secure and tested.
- **As a correctly evaluated model:** yes. The validation would withstand expert scrutiny, and the team's decision to abandon the inflated 7-class model is the strongest methodological point in the project.
- **As a personalised, habit-based obesity risk predictor for UAE adults:** no. The data cannot support habit effects, individual precision or UAE applicability, and no modelling change will fix that.

The defensible position for examiners is to present the system as a calibrated, transparent estimate with explicit limits, and to present the discovery of those limits as a result. The seven Priority 1 changes close every confirmed gap between what the dashboard shows and what the evidence supports.

---

## References

- Christodoulou, E., et al. (2019). A systematic review shows no performance benefit of machine learning over logistic regression for clinical prediction models. *Journal of Clinical Epidemiology*, 110, 12–22.
- Collins, G. S., et al. (2024). TRIPOD+AI statement: updated guidance for reporting clinical prediction models that use regression or machine learning methods. *BMJ*, 385, e078378.
- Kapoor, S., & Narayanan, A. (2023). Leakage and the reproducibility crisis in machine-learning-based science. *Patterns*, 4(9), 100804.
- Nadeau, C., & Bengio, Y. (2003). Inference for the generalization error. *Machine Learning*, 52, 239–281.
- Palechor, F. M., & De la Hoz Manotas, A. (2019). Dataset for estimation of obesity levels based on eating habits and physical condition. *Data in Brief*, 25, 104344.
- Prince, S. A., et al. (2008). A comparison of direct versus self-report measures for assessing physical activity in adults: a systematic review. *International Journal of Behavioral Nutrition and Physical Activity*, 5, 56.
- Riley, R. D., et al. (2020). Calculating the sample size required for developing a clinical prediction model. *BMJ*, 368, m441.
- Riley, R. D., et al. (2021). Minimum sample size for external validation of a clinical prediction model with a binary outcome. *Statistics in Medicine*, 40(19), 4230–4251.
- Van Calster, B., et al. (2019). Calibration: the Achilles heel of predictive analytics. *BMC Medicine*, 17, 230.
- Vandewiele, G., et al. (2021). Overly optimistic prediction results on imbalanced data. *Artificial Intelligence in Medicine*, 111, 101987.
