# Personalized Obesity Risk Dashboard

A hosted Streamlit app: users log in with Google, answer the 13 UCI lifestyle questions, optionally upload an Apple Watch export, and get an obesity-risk classification with a SHAP explanation, a what-if simulator, and a saved history they can see from any device.

The **offline half** (`training.py`) is run once by the team and produces `models/model.pkl`. The **online half** (`app.py` + `app_pages/`) only ever loads that frozen file.

## Repository layout

| Path | Spec component |
|---|---|
| `schema.py` | 3 — single source of truth: feature order, allowed answers, encoding, M0–M5 groups |
| `training.py` | 1 — cleaning, M0–M5 ablation with nested CV, Wilcoxon M4 vs M5, final calibrated model |
| `models/model.pkl` | 2 — frozen model bundle (model + version + library versions + training date) |
| `reports/ablation_results.md/.json` | Stage 0 output → Section 6 of the written report |
| `activity.py` | 4 — watch export parsing, worn-day validation, 0–3 mapping |
| `inference.py` | Stage 6 — load (cached) + predict + confidence rule |
| `explain.py` | 6 — SHAP TreeExplainer, one-hot contributions summed back per question |
| `assessment.py` | Stages 5–7 and 10 as pure functions (what-if has no access to storage) |
| `storage.py` | 7 — SQLAlchemy tables + `UserStore` (the one place user isolation is enforced) |
| `auth.py` | Login (`st.login` + Google), `user_id` from `st.user` only, cached model/engine |
| `app.py`, `app_pages/` | 5 — the website (incl. `app_pages/physician.py`) |
| `uae_context.py`, `data/uae_context.csv` | 8 — static UAE prevalence lookup (**figures still to be filled in**) |
| `sql/schema.sql` | Reference Postgres DDL (the app also creates the tables itself) |
| `samples/` | Test watch exports (0, 3, 8, 10-with-unworn, malformed). Re-run `python samples/make_samples.py` if they go stale |
| `tests/` | One test file per build phase |

## Run locally (10 minutes)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
#   edit secrets.toml:  [database] url = "sqlite:///local_dev.db"   and   [app] dev_auth = true
python -m pytest -q          # 49 tests (+4 Postgres tests with TEST_POSTGRES_URL)
streamlit run app.py
```

`dev_auth = true` replaces Google with two fake test accounts so you can build Phases 3–10 before OAuth is set up. **It must be false (or absent) in the deployed app.**

## Retrain the model (offline)

```bash
python training.py                 # 10 × repeated stratified 5-fold, ~15–20 min on one core
python training.py --repeats 2     # quick run while developing
python training.py --version 1.1.0 # bump whenever you retrain
```

Commit the new `models/model.pkl` and `reports/`. If you change scikit-learn's version, retrain and update `requirements.txt` together — the pickle is tied to the version it was saved with.

## Set up Google login

1. Google Cloud Console → APIs & Services → **OAuth consent screen** (External, add your team as test users while testing).
2. **Credentials → Create OAuth client ID → Web application**. Authorized redirect URIs:
   `http://localhost:8501/oauth2callback` and `https://<your-app>.streamlit.app/oauth2callback`.
3. Put the client ID/secret in `[auth.google]`, set `redirect_uri` and a random `cookie_secret` in `[auth]`.

The app stores `google:<sub>` (Google's stable account id) as `user_id` — not the email, and never a password.

## Set up the database (Supabase)

1. Create a free project. Project settings → Database → copy the **Session pooler** connection URI.
2. Change `postgresql://` to `postgresql+psycopg2://` (**required** — SQLAlchemy 2.1 otherwise looks for the uninstalled `psycopg` v3 driver), append `?sslmode=require`, put it in `[database] url`.
3. Optionally run `sql/schema.sql` in the SQL editor (this also enables row-level security so Supabase's public REST API can't read the tables; the app connects directly and is unaffected).

Neon works the same way with its connection string.

## Deploy (Streamlit Community Cloud)

Push to GitHub → share.streamlit.io → New app → pick the repo and `app.py` → choose the Python version you trained with (3.12) → paste your secrets (with the cloud `redirect_uri`, `dev_auth = false`) → Deploy.

## Build phases → how each is proven

| Phase | Proof | Where |
|---|---|---|
| 1 schema | hand-computed vector matches | `tests/test_phase1_schema.py` |
| 2–3 model | reloads in a fresh Python process; deterministic; clean error if missing | `tests/test_phase2_3_model.py` |
| 4 login | two real Google accounts show different `st.user` | **manual**, once OAuth is configured |
| 5 profile | persists across a new session; updated in place | `tests/test_phase5_10_storage.py` |
| 6 activity | 0-, 3-, 7-day cases; unworn days; malformed rows | `tests/test_phase6_activity.py` |
| 7 inference | same inputs → same saved result | `tests/test_phase8_9_explain_whatif.py` |
| 8 SHAP | base + contributions = forest probability, one-hot summed | same file |
| 9 what-if | no rows written anywhere | `test_whatif_writes_nothing` |
| 10 isolation & deletion | user A never sees B; deletion clears all four tables for A only | storage tests |
| 11 concurrency | **manual**: two browsers, two accounts, simultaneously | — |
| 12 deploy | **manual**: full flow on the public URL | — |
| end-to-end | login → profile → assessment → what-if → history in the real app | `tests/test_app_smoke.py` |

## The iOS Shortcut (build on the iPhone)

The app accepts CSV `date,steps,exercise_minutes` (one row per day) or JSON `{"days":[{"date":…,"steps":…,"exercise_minutes":…}]}`; common Health column names are accepted too. A Shortcut that produces it:

1. **Find Health Samples** — Type *Steps*, Start Date *is in the last 14 days*, **Group by Day**.
2. **Find Health Samples** — Type *Exercise Minutes* (Apple Exercise Time), same filter, **Group by Day**.
3. **Repeat with Each** over the step results: build a line `date,steps,exercise_minutes` using the item's Start Date (format `yyyy-MM-dd`) and the matching exercise total; append to a Text variable that starts with the header line.
4. **Save File** to Files as `activity.csv` (or **Share**), then upload it on the *Apple Watch activity* page.

The direct-POST stretch goal needs a separate small API endpoint, because Streamlit apps can't receive POST requests — leave it as future work unless there's time.

## Decisions made while building (worth knowing)

- **M0–M5 groups** weren't fully specified, so they're defined in `schema.ABLATION_GROUPS`: M0 majority baseline → M1 demographics + family history → M2 + eating → M3 + smoking/calorie-monitoring/alcohol → M4 + transport/screen time → M5 + physical activity. M4 vs M5 therefore tests exactly what the watch contributes. Edit the dict and retrain to change this.
- **Synthetic rows**: ordinal answers in the SMOTE rows are fractional (e.g. FCVC 2.45); they're rounded to the nearest real answer so training matches what the form can produce. Rows whose values are all "clean" are tagged likely-real (489 of 2,087 ≈ 23%, matching the ~23% the dataset authors report as real).
- **Transportation** is one-hot encoded inside the model pipeline; `encode_features` still returns the 14-element vector.
- **Calibration** uses `CalibratedClassifierCV(method="sigmoid", ensemble=False)`, so a single forest exists for SHAP. SHAP values are in that forest's probability units; calibration doesn't change their direction.
- **Confidence rule**: top probability ≥ 60% High, ≥ 40% Moderate, else Low (`inference.py`).
- **Activity thresholds** (`activity.py`): worn day ≥ 1,000 steps; exercise day ≥ 30 min; 7 valid days required; days older than 28 days ignored. Mapping: 0 days → level 0, 1–2 → 1, 3–4 → 2, 5–7 → 3. These are the numbers to check against the UAE survey.
- **Watch override**: if the user changes the suggested level, that assessment is recorded as `typed`.
- `assessments` has one extra column, `profile_snapshot`, so the what-if panel and history always use the exact answers that produced a saved result.
- `parse_export` returns `(days, errors)` rather than just `days`, to support per-row error messages.

## Physician sharing

A patient shares their saved assessments with a physician's email on **Account & sharing** and can revoke it at any time. A physician is a Google account whose verified email is listed in `[app] physician_emails`; they get a **My patients** page showing only patients with an active share, and can mark the latest assessment reviewed with a note (max 500 characters) that the patient sees on **History**. Every physician view is logged in `physician_access_events`. Local demo: `dev_auth = true`, `physician_emails = ["test-physician@example.com"]`, log in as `test-physician`.

## Automatic Apple Watch upload (optional)

The iPhone Shortcut can send the same CSV straight to the database instead of saving a file:

1. Supabase → SQL Editor → run `sql/phone_upload.sql` (creates `phone_upload_tokens` and the `submit_activity` function; only that function is callable with the public key).
2. Supabase → enable the Data API, then copy the project URL and the **publishable** key into secrets `[phone_upload]`.
3. In the app: **Account & sharing → Connect your iPhone → Create phone link code**. Put the URL, key and code into the Shortcut's **Get Contents of URL** action (POST, JSON body `p_token`, `p_csv`).
4. An iPhone automation runs the Shortcut daily. Each run sends the last 14 days, so a missed day is filled in by the next run.

Only a hash of the code is stored; a new code or **Disconnect iPhone** stops the old one. File upload keeps working as a fallback.

## Still to do by the team

- Google OAuth + Supabase credentials, then Phases 4, 11, 12 by hand.
- Build and test the Shortcut on a real iPhone/Watch.
- The UAE survey stays completely separate from this repo (spec §10).

Dataset: Palechor & de la Hoz Manotas (2019), *Estimation of obesity levels based on eating habits and physical condition*, UCI ML Repository, CC BY 4.0.
