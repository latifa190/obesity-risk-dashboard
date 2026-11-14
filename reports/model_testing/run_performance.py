"""Timing measurements reported in Section 6 of the report.

Run from the project root:   python reports/model_testing/run_performance.py
Optional: TEST_POSTGRES_URL=postgresql+psycopg2://... adds the iPhone upload-function timing
(the database it points at is wiped, exactly as in tests/test_phone_upload.py).

Measures, on whatever machine runs it:
  - loading the model file (once per server process),
  - one estimate with its 95% range, and a full assessment (estimate, range, explanation),
  - server-side rendering of every page with Streamlit's AppTest on SQLite (no network, no hosted database),
  - submit_activity() on PostgreSQL for 14-day and 60-day uploads, and that re-sending never duplicates days.
Writes reports/model_testing/results/performance.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import binary_model  # noqa: E402
import inference  # noqa: E402
from assessment import run_assessment  # noqa: E402

OUT = ROOT / "reports" / "model_testing" / "results" / "performance.json"
REPS = 300


def timed(fn, reps):
    ts = []
    for _ in range(reps):
        t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1000)
    ts.sort()
    return {"median_ms": statistics.median(ts), "p95_ms": ts[int(0.95 * (len(ts) - 1))], "n": reps}


res = {"machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} CPUs, Python {platform.python_version()}"}
t = time.perf_counter(); bundle = inference.load_model(); res["model_load_s"] = time.perf_counter() - t
res["model_file_kb"] = (ROOT / "models" / "binary_research_model.pkl").stat().st_size / 1024
res["predict_with_range"] = timed(lambda: (binary_model.predict(bundle, 34, "Female", "yes", 1),
                                           binary_model.predict_interval(bundle, 34, "Female", "yes", 1)), REPS)
answers = {"age": 34, "gender": 0, "family_history": 1, "favc": 1, "fcvc": 2, "ncp": 3, "caec": 1, "smoke": 0,
           "ch2o": 1, "scc": 0, "calc": 1, "mtrans": 0, "tue": 2, "faf": 1}
res["full_assessment_with_explanation"] = timed(lambda: run_assessment(bundle, answers, "typed", 0), REPS)

# ---- pages (AppTest, SQLite, developer login) -------------------------------------
import storage  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

db = Path(tempfile.mkdtemp()) / "perf.db"
eng = storage.make_engine(f"sqlite:///{db}"); storage.init_db(eng)
s = storage.UserStore(eng, "dev:test-user-a"); s.ensure_user()
s.save_profile({**{k: v for k, v in answers.items() if k != "faf"}, "usual_activity_level": 1})
s.save_assessment(run_assessment(bundle, answers, "typed", 0))
s.set_height(165)
s.save_weights([{"date": dt.date.today() - dt.timedelta(days=3 * i), "weight_kg": 80 + 0.1 * i} for i in range(10)], "file")
pages = {"home": "app_pages/home.py", "profile": "app_pages/profile.py", "activity": "app_pages/activity.py",
         "weight": "app_pages/weight.py", "assessment": "app_pages/assessment.py", "history": "app_pages/history.py",
         "uae_context": "app_pages/uae_context.py", "account": "app_pages/account.py"}
at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
at.secrets["app"] = {"dev_auth": True}
at.secrets["database"] = {"url": f"sqlite:///{db}"}
at.run(); at.button[0].click().run()
render = {}
for name, path in pages.items():
    ts, exc = [], 0
    for _ in range(5):
        t = time.perf_counter(); at.switch_page(path).run(); ts.append((time.perf_counter() - t) * 1000)
        exc += len(at.exception)
    render[name] = {"median_ms": statistics.median(ts), "exceptions": exc, "n": 5}
res["page_render_server_side_sqlite"] = render

# ---- upload function on PostgreSQL --------------------------------------------------
pg = os.environ.get("TEST_POSTGRES_URL")
if pg:
    from sqlalchemy import text
    e = storage.make_engine(pg)
    with e.begin() as c:
        c.execute(text("drop schema public cascade; create schema public;"))
        c.execute(text("do $$ begin if not exists (select 1 from pg_roles where rolname='anon') "
                       "then create role anon nologin; end if; end $$;"))
    storage.init_db(e)
    raw = e.raw_connection()                     # run the file as the Supabase SQL editor would
    try:
        raw.cursor().execute((ROOT / "sql" / "phone_upload.sql").read_text()); raw.commit()
    finally:
        raw.close()
    u = storage.UserStore(e, "google:perf"); u.ensure_user(); token = u.create_phone_token()

    def csv(days):
        today = dt.date.today()
        return "date,steps,exercise_minutes\n" + "\n".join(
            f"{today - dt.timedelta(days=i)},{6000 + i},{20 + i % 30}" for i in range(days))
    out = {}
    for days in (14, 60):
        body = csv(days)
        def call():
            with e.begin() as c:
                c.execute(text("select public.submit_activity(:t, :c)"), {"t": token, "c": body})
        out[f"{days}_days"] = timed(call, 62)
    with e.begin() as c:
        out["rows_after_124_uploads"] = c.execute(text("select count(*) from activity_days")).scalar_one()
    res["upload_function_postgres16"] = out

OUT.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
