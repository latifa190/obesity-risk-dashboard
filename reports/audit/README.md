# Archived audit evidence

These experiments led to the final model. They are kept as the record behind report Sections 4.5 and 6.2.1.
They ran against **earlier versions of the code**, so they are not expected to re-run unchanged on the final
repository; their saved outputs (`results/`, `*.json`, `*.log`) are the evidence.

| Folder | What it tested | Code version it ran against | Key results |
|---|---|---|---|
| `v1_seven_class/` (E1–E7) | The original 7-class random forest: synthetic vs real test rows, SMOTE contamination, 15 alternative algorithms, habit signal, candidate logistic models, input sets | v1.2 code with `training.py` (since removed) | Real-row accuracy 0.553 vs 0.888 on synthetic rows; decontaminated 4-group macro-F1 0.361 vs 0.463 (p < 0.001); all algorithms AUC 0.65–0.73 (one MLP 0.52) vs 0.71 for demographics alone. Full write-up: `v1_seven_class/model_audit.md` |
| `tuning_review/` (E9) | Member 1's tuned binary model vs alternatives on identical folds | `binary-research-1` (tuned, class-weighted) | No AUC gain (+0.0005, p = 0.96); mean prediction 0.49 vs true 0.41. Write-up: `../review_nov12_tuning.md` |
| `project_audit/` (A1–A2) | Deployed `binary-research-2`: precision of individual estimates, activity coding, age form, sample size, subgroups | `binary-research-2` (activity coded 0–3) | Activity rate by answer 51/35/34/36%; any-vs-none LR test p = 0.008 vs 0.051. Write-up: `../project_audit.md` |

The **current** model is evaluated by `reports/model_testing/run_model_tests.py` and `tune_binary_model.py`, which do run on
the final repository.
