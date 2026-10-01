# Results — model 1.0.0

Repeated stratified 5-fold CV (10 repeats = 50 folds) on the training split; hyperparameters tuned inside each training fold only.

| Model | Features | Macro-F1 (mean ± sd) | Balanced accuracy (mean ± sd) |
|---|---|---|---|
| M0 | Majority-class baseline (no features) | 0.041 ± 0.000 | 0.143 ± 0.000 |
| M1 | Demographics + family history | 0.518 ± 0.021 | 0.530 ± 0.022 |
| M2 | M1 + eating habits | 0.708 ± 0.024 | 0.712 ± 0.023 |
| M3 | M2 + smoking, calorie monitoring, alcohol | 0.750 ± 0.019 | 0.754 ± 0.019 |
| M4 | M3 + transportation, screen time (everything except activity) | 0.769 ± 0.020 | 0.772 ± 0.019 |
| M5 | M4 + physical activity (final model) | 0.789 ± 0.018 | 0.792 ± 0.018 |

## M4 vs M5 — paired Wilcoxon signed-rank test

| Metric | Median difference (M5 − M4) | W | p-value |
|---|---|---|---|
| macro_f1 | +0.0207 | 60.0 | 1.81e-10 |
| balanced_accuracy | +0.0193 | 44.0 | 2.63e-11 |

Caveat: CV folds share training data, so fold scores are not fully independent; the p-value should be read as indicative, not exact.

## Final model (M5) on held-out test set

Selected parameters: `{'rf__max_depth': None, 'rf__min_samples_leaf': 1}`

| Test slice | n | Macro-F1 | Balanced accuracy |
|---|---|---|---|
| All test rows | 418 | 0.797 | 0.797 |
| Likely-real rows only | 103 | 0.446 | 0.437 |

### Confusion matrix (all test rows; rows = true, columns = predicted)

| | Insuf | Normal | OW-I | OW-II | Ob-I | Ob-II | Ob-III |
|---|---|---|---|---|---|---|---|
| **Insuf** | 46 | 4 | 1 | 1 | 1 | 0 | 0 |
| **Normal** | 5 | 39 | 5 | 6 | 2 | 0 | 0 |
| **OW-I** | 1 | 8 | 36 | 3 | 6 | 1 | 0 |
| **OW-II** | 2 | 5 | 4 | 34 | 8 | 4 | 1 |
| **Ob-I** | 0 | 5 | 2 | 1 | 61 | 1 | 0 |
| **Ob-II** | 0 | 1 | 2 | 0 | 1 | 56 | 0 |
| **Ob-III** | 0 | 1 | 0 | 0 | 0 | 0 | 64 |
