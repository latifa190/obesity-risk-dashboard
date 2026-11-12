# How to apply the final update (12 November 2026)

This package contains every file that differs from the version the team last shared
(`obesity-dashboard-member1-nested-gridsearch-updated`). Every file sits at its path in the
repository. **No secrets, passwords, API keys or personal data are included.**

## 1. Database first (Supabase SQL Editor) — required

Run **`sql/questionnaire_lock.sql`** once (safe to run again). It adds the trigger that stops a saved
questionnaire from being changed. No other database change is needed: no new tables, columns or
environment variables.

> The app also tries to create this trigger when it starts. If its database role lacks permission it
> logs a warning, so running the script yourself is the reliable way.

Optional check (should fail with "questionnaire already saved" if any profile exists):
`update public.profiles set tue = tue where user_id = (select user_id from public.profiles limit 1);`

## 2. Replace or add files on GitHub

On github.com: open each folder → **Add file → Upload files** → drag the files in → **Commit changes**.
Folders that start with a dot (`.github`) may be hidden on your computer; show hidden files to find them.

**Modified (31):**
`README.md`, `app.py`, `assessment.py`, `binary_model.py`, `bmi.py`, `explain.py`, `inference.py`,
`requirements.txt`, `storage.py`, `tune_binary_model.py`, `ui.py`,
`app_pages/`: `account.py`, `activity.py`, `assessment.py`, `history.py`, `home.py`, `physician.py`,
`profile.py`, `uae_context.py`, `weight.py`,
`models/binary_research_model.pkl`, `sql/schema.sql`,
`reports/MEMBER1_TUNING_README.md`, `reports/binary_tuned_nested_cv.json`,
`tests/`: `test_app_smoke.py`, `test_binary_integration.py`, `test_bmi.py`, `test_phase2_3_model.py`,
`test_phase5_10_storage.py`, `test_phase8_9_explain_whatif.py`, `test_phone_upload.py`

**New (56):**
- `guidance.py` (habit guidance)
- `sql/questionnaire_lock.sql`
- `.github/workflows/tests.yml` (runs the tests on every push)
- `tests/test_calibrated_binary_model.py`, `tests/test_guidance_and_ranges.py`
- `reports/project_audit.md`, `reports/review_nov12_tuning.md`
- `reports/model_testing/` (script, README and results: the evidence for report Section 6.2)
- `reports/hardware_eval/` (script, Watch data and results: the evidence for report Section 6.3)
- `reports/audit/` (archived earlier experiments: the evidence for Sections 4.5 and 6.2.1)

## 3. Delete these files from GitHub (5)

| File | Why |
|---|---|
| `training.py` | Trained the retired 7-class model |
| `models/model.pkl` | The retired 7-class model |
| `reports/ablation_results.md`, `reports/ablation_results.json` | Results of the retired model |
| `.streamlit/secrets.toml` | Must never be in the repository (it was only in the shared zip, and `.gitignore` excludes it; check it is not on GitHub) |

## 4. Dependencies

`requirements.txt` drops `shap`, `numba`, `llvmlite` and `plotly`, which the app no longer imports.
Streamlit Community Cloud reinstalls automatically. Locally: `pip install -r requirements.txt`.

## 5. Deploy and check

1. In Streamlit Community Cloud, click **Reboot app** after the upload.
2. On GitHub, open the **Actions** tab: the first push runs the tests (119 should pass). This workflow
   has not yet been run on GitHub, so check that it succeeds.
3. In the app:
   - **Questionnaire:** a user who already saved answers sees them read-only, with no save button. A new
     user must tick the confirmation box before saving.
   - **Assessment:** press **Update my assessment**; the page should show "model version binary-research-3",
     an estimate such as "About 4 in 10 people like you have BMI ≥ 25" with a likely range, the what-if
     with two options, and the guidance section.
   - **Home:** an old 7-class result shows a yellow "earlier version of the model" notice until the
     assessment is updated.

## 6. Run locally (optional)

```powershell
pip install -r requirements.txt pytest
python -m pytest -q                                  # 119 pass (PostgreSQL tests skip without TEST_POSTGRES_URL)
python reports/model_testing/run_model_tests.py      # regenerates Section 6.2 results (~3 min)
python reports/hardware_eval/participants.py         # regenerates Section 6.3 results
streamlit run app.py
```
