# Running the dashboard locally

## Requirements

- Python 3.12 (the version used by the GitHub Actions workflow and for training the model).
- The packages in `requirements.txt` (pinned versions: Streamlit 1.64, scikit-learn 1.8, SQLAlchemy 2.1).
- No database server is needed for local use: the app runs on SQLite.

## Steps

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt pytest
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Edit `.streamlit/secrets.toml` for local use:

```toml
[database]
url = "sqlite:///local_dev.db"

[app]
dev_auth = true                      # developer login; never set this in the cloud secrets
physician_emails = ["test-physician@example.com"]
```

Leave out the `[auth]` sections, or set `redirect_uri = "http://localhost:8501/oauth2callback"`.
The developer login refuses to switch on when `redirect_uri` points at a deployed address.

```bash
streamlit run app.py
```

Choose a test account (`test-user-a`, `test-user-b`, or `test-physician`) on the login screen.

## Tests

```bash
python -m pytest -q
```

The PostgreSQL-specific tests (upload functions, questionnaire trigger, public-role checks) are skipped
unless a PostgreSQL 16 database is available:

```bash
TEST_POSTGRES_URL=postgresql+psycopg2://postgres@localhost:5432/test python -m pytest -q
```

The test database is wiped by these tests; never point `TEST_POSTGRES_URL` at a real database.

## Retraining the model (offline only)

```bash
python tune_binary_model.py
```

This writes `models/binary_research_model.pkl` and `reports/binary_tuned_nested_cv.json` together.
The hosted app never retrains; it only loads the saved model.

## Never commit

`.streamlit/secrets.toml`, `local_dev.db`, or any file containing a database password, Google client
secret, or Supabase key.
