# Review of the nested grid-search update (12 November 2026)

## Findings on the submitted version
| # | Finding | Evidence | Severity |
|---|---|---|---|
| 1 | Tuning added no predictive value | Identical 10×5 folds: per-fold AUC +0.0005 vs untuned (p = 0.96); pooled AUC 0.688 vs 0.708 | Medium |
| 2 | `class_weight="balanced"` inflated displayed risk | Shipped model's mean prediction 0.49 vs true rate 0.41; e.g. a 29-year-old man with family history: 67% shown vs 59% calibrated | **High** (users see this number) |
| 3 | Tuned on ROC-AUC, which ignores calibration | Calibration slope 1.39; Brier +0.011 and log loss +0.025 vs untuned (not significant) | Medium |
| 4 | Unstable selection | 6 distinct settings in 10 outer folds (12 in 50) | Low |
| 5 | Only 2 outer repeats | AUC sd across folds 0.055; too few repeats to compare versions | Low |
| 6 | Result card always red, even for low estimates | `ui.render_result` | Medium |
| 7 | History and physician tables show a yes/no "Result" from a 0.5 cut-off | At 0.5 the model detects only 42–44% of people with BMI ≥ 25 | Medium |
| 8 | "Clarity" shown for binary results is a fixed placeholder ("Moderate") | `binary_model.predict` | Low |
| 9 | Running `binary_model.py` silently overwrote the deployed model with an untuned one | `binary_model.train` | Medium |
| 10 | Weight-page smoke test still expected old wording (1 failing test) | `tests/test_app_smoke.py` | Low |
| 11 | `.streamlit/secrets.toml` included in the zip | Local SQLite + test login only; `.gitignore` excludes it | Info |

## Controlled comparison (same 334 adults, same 50 outer folds)
| Version | AUC | Brier | Mean predicted (true 0.41) | Calibration slope |
|---|---|---|---|---|
| Untuned LR | 0.708 | 0.2095 | 0.41 | 0.90 |
| Submitted tuned (AUC, balanced allowed) | 0.688 | 0.2202 | 0.45 | 1.39 |
| Same grid, no class weight | 0.698 | 0.2179 | 0.41 | 1.67 |
| **C tuned on log loss, no weight (adopted)** | **0.709** | **0.2091** | **0.41** | **1.02** |
| Age + gender + family history only | 0.708 | 0.2103 | 0.41 | 0.92 |

## Changes made (binary-research-2)
- `tune_binary_model.py`: log-loss tuning of C only, no class weighting, 10 outer repeats, paired comparison
  with the untuned and demographics-only models, bootstrap AUC CI, calibration slope and table.
- `binary_model.py`: comparison script no longer overwrites the deployed model.
- `inference.py`: accepts `binary-research-1` (older saved results) and `binary-research-2`.
- `ui.py`: result card says "About N in 10 people like you have BMI ≥ 25" and compares with the survey average
  (about 4 in 10); colour by that comparison (green lower / amber similar / red higher).
- `app_pages/history.py`, `app_pages/physician.py`: tables show the estimate ("About 6 in 10 with BMI ≥ 25"),
  never a yes/no verdict; "Clarity" shown only for older seven-group results.
- Tests: `test_calibrated_binary_model.py` (8 tests), version and smoke-test updates. Full suite: 99 passed.
