"""Phone link code (automatic Watch upload).

The SQLite tests always run. The Postgres tests run the real SQL function in
sql/phone_upload.sql and only run when TEST_POSTGRES_URL points at an empty
throwaway Postgres database (never your Supabase project), e.g.
    TEST_POSTGRES_URL=postgresql+psycopg2://postgres@localhost:5432/test
"""
# ---------------------------------------------------------------------------
# tests/test_phone_upload.py - checks the automatic iPhone upload (Latifa)
#
# Part 1 (always runs, on a small local SQLite database): the link code is
# stored hashed, replaced and revoked correctly; deleting an account removes
# the link; the upload history shows only your own uploads, newest first; and
# activity.sync_health() gives the right message in each situation.
#
# Part 2 (runs only when TEST_POSTGRES_URL is set): runs the REAL
# sql/phone_upload.sql on a throwaway PostgreSQL database, acting as the
# public internet key ("anon"), to prove the security rules: only the code's
# owner gets data, bad rows are skipped, wrong codes save nothing, and the
# public key can't read any table. 6 of the project's 7 PostgreSQL tests are
# here; the 7th (iPhone weight upload) is at the end of tests/test_bmi.py.
# Without a test database they show as "skipped" (s), which is normal.
# ---------------------------------------------------------------------------
import datetime as dt
import os
from pathlib import Path

import pytest
from sqlalchemy import select, text

import storage


# Creating a code stores only its hash; a new code replaces the old one; revoking deletes it.
def test_code_is_hashed_replaced_and_revoked(engine):
    s = storage.UserStore(engine, "google:a")
    s.ensure_user()
    assert s.get_phone_link() is None
    code1 = s.create_phone_token()
    assert len(code1) >= 30
    with engine.connect() as c:
        stored = c.execute(select(storage.phone_upload_tokens.c.token_hash)).scalar_one()
    assert stored == storage.hash_token(code1) and code1 not in stored   # never stored in plain
    code2 = s.create_phone_token()                                        # replaces the old code
    assert code2 != code1
    with engine.connect() as c:
        assert c.execute(select(storage.phone_upload_tokens.c.token_hash)).scalars().all() == \
            [storage.hash_token(code2)]
    s.revoke_phone_token()
    assert s.get_phone_link() is None


# Helper: writes one fake row into the upload log.
def _log(engine, user, when, status="ok", saved=14, worn=10, last_day=None, message=None):
    with engine.begin() as c:
        c.execute(storage.phone_uploads.insert().values(
            user_id=user, received_at=when, status=status, rows_received=saved,
            rows_saved=saved, days_worn=worn, last_day=last_day, message=message))


# Deleting the account also deletes the phone link code.
def test_delete_account_removes_phone_link(engine):
    s = storage.UserStore(engine, "google:a")
    s.ensure_user()
    s.create_phone_token()
    _log(engine, "google:a", dt.datetime.now(dt.timezone.utc))
    s.delete_account()
    with engine.connect() as c:
        assert c.execute(select(storage.phone_upload_tokens)).all() == []
        assert c.execute(select(storage.phone_uploads)).all() == []


# The upload history is newest first and never shows another user's uploads.
def test_upload_history_newest_first_and_own_rows_only(engine):
    a = storage.UserStore(engine, "google:a"); a.ensure_user()
    b = storage.UserStore(engine, "google:b"); b.ensure_user()
    t0 = dt.datetime(2026, 11, 1, 18, 0, tzinfo=dt.timezone.utc)
    for i in range(3):
        _log(engine, "google:a", t0 + dt.timedelta(days=i), saved=10 + i)
    _log(engine, "google:b", t0 + dt.timedelta(days=5))
    got = a.get_phone_uploads()
    assert [u["rows_saved"] for u in got] == [12, 11, 10]
    assert len(a.get_phone_uploads(limit=2)) == 2
    assert b.get_phone_uploads()[0]["user_id"] == "google:b" and len(b.get_phone_uploads()) == 1


# Every sync_health() message: none / ok / late / failed / no worn days / old data / partial.
def test_sync_health_messages():
    import activity
    now = dt.datetime(2026, 11, 2, 18, 0, tzinfo=dt.timezone.utc)
    today = dt.date(2026, 11, 2)
    def up(hours_ago=2, **kw):
        row = {"received_at": now - dt.timedelta(hours=hours_ago), "status": "ok",
               "rows_saved": 14, "days_worn": 10, "last_day": today, "message": None}
        row.update(kw)
        return [row]
    assert activity.sync_health([], now, today)[0] == "none"
    assert activity.sync_health(up(), now, today) == ("ok", "Automatic sync is working.")
    level, msg = activity.sync_health(up(hours_ago=60), now, today)
    assert level == "warning" and "2 days" in msg
    assert activity.sync_health(up(status="empty", rows_saved=0, days_worn=0,
                                   message="No days"), now, today)[0] == "error"
    assert "no worn days" in activity.sync_health(up(days_worn=0), now, today)[1]
    assert "newest day" in activity.sync_health(
        up(last_day=today - dt.timedelta(days=3)), now, today)[1]
    assert activity.sync_health(up(status="partial", message="2 rows could not be read"),
                                now, today)[0] == "warning"
    naive = up()[0] | {"received_at": (now - dt.timedelta(hours=1)).replace(tzinfo=None)}
    assert activity.sync_health([naive], now, today)[0] == "ok"      # SQLite timestamps


# Part 2 needs a real PostgreSQL database; without it these tests are skipped.
PG_URL = os.environ.get("TEST_POSTGRES_URL")
SQL = (Path(__file__).resolve().parents[1] / "sql" / "phone_upload.sql").read_text()
pg = pytest.mark.skipif(not PG_URL, reason="set TEST_POSTGRES_URL to run Postgres tests")


# Sets up an empty PostgreSQL database the way Supabase is set up: an "anon"
# role (the public key), our tables, the SQL file run exactly as in the SQL
# Editor, and row-level security switched on.
@pytest.fixture
def pg_engine():
    e = storage.make_engine(PG_URL)
    with e.begin() as c:
        c.execute(text("drop schema public cascade; create schema public;"))
        c.execute(text("do $$ begin if not exists (select 1 from pg_roles where rolname='anon') "
                       "then create role anon nologin; end if; end $$;"))
        c.execute(text("grant usage on schema public to anon"))
        c.execute(text("grant anon to current_user"))       # lets the test act as the API role
    storage.init_db(e)
    raw = e.raw_connection()                     # run the file exactly as the SQL Editor would
    try:
        raw.cursor().execute(SQL)
        raw.commit()
    finally:
        raw.close()
    with e.begin() as c:
        # Mimic Supabase: anon has table grants, RLS is what blocks it.
        c.execute(text("grant select, insert, update, delete on all tables in schema public to anon"))
        for t in ("users", "profiles", "activity_days", "assessments", "phone_upload_tokens",
                  "phone_uploads"):
            c.execute(text(f"alter table {t} enable row level security"))
    yield e
    e.dispose()


# Helper: calls submit_activity() as the public key, exactly like the iPhone does.
def call_as_anon(e, token, csv):
    with e.begin() as c:
        c.execute(text("set local role anon"))
        return c.execute(text("select submit_activity(:t, :c)"), {"t": token, "c": csv}).scalar_one()


@pg
# Uploaded days are saved only for the user who owns the code; re-sending replaces, not duplicates.
def test_function_saves_days_for_code_owner_only(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    b = storage.UserStore(pg_engine, "google:b"); b.ensure_user()
    code = a.create_phone_token()
    today = dt.date.today()
    rows = [f"{today - dt.timedelta(days=i)},{9000 + i},{30 + i}" for i in range(8)]
    out = call_as_anon(pg_engine, code, "date,steps,exercise_minutes\n" + "\n".join(rows))
    assert out == {"saved": 8, "skipped": 0, "newest_day": str(today), "status": "ok"}
    log = a.get_phone_uploads()
    assert len(log) == 1 and log[0]["status"] == "ok" and log[0]["rows_saved"] == 8
    assert log[0]["days_worn"] == 8 and log[0]["last_day"] == today
    assert log[0]["first_day"] == today - dt.timedelta(days=7)
    assert len(a.get_activity_days()) == 8 and b.get_activity_days() == []
    assert a.get_phone_link()["last_used_at"] is not None
    # Re-upload replaces the same dates instead of duplicating them.
    out = call_as_anon(pg_engine, code, f"date,steps,exercise_minutes\n{today},500,0\r\n")
    days = {d["date"]: d for d in a.get_activity_days()}
    assert len(days) == 8 and days[today]["steps"] == 500 and days[today]["valid_day"] is False
    log = a.get_phone_uploads()
    assert len(log) == 2 and log[0]["days_worn"] == 0 and b.get_phone_uploads() == []


@pg
# Empty and too-large uploads save nothing but are still logged, so the page can warn the user.
def test_empty_and_oversized_uploads_are_logged(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    code = a.create_phone_token()
    # What a run on a locked iPhone can look like: just the header.
    out = call_as_anon(pg_engine, code, "date,steps,exercise_minutes\n")
    assert out["saved"] == 0 and out["status"] == "empty"
    out = call_as_anon(pg_engine, code, "x" * 20001)
    assert out["error"] == "File too large"
    log = a.get_phone_uploads()
    assert [u["status"] for u in log] == ["error", "empty"]
    assert "locked" in log[1]["message"] and log[0]["message"] == "File too large"


@pg
# Bad rows are skipped and counted; good rows in the same upload are saved.
def test_bad_rows_skipped_and_good_rows_kept(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    code = a.create_phone_token()
    t = dt.date.today()
    csv = ("date,steps,exercise_minutes\n"
           f"{t},8432.0,35.5\n"                        # decimals from Shortcuts: fine
           f"{t - dt.timedelta(days=1)},8,432,10\n"     # thousands comma: read as 8432
           f"{t - dt.timedelta(days=2)}, 12,345 ,\n"    # spaces + empty exercise -> 0 min
           "27 Oct 2026,5000,10\n"                       # wrong date format
           f"{t - dt.timedelta(days=3)},-5,10\n"        # negative
           f"{t + dt.timedelta(days=5)},5000,10\n"      # future
           f"{t - dt.timedelta(days=4)},abc,10\n"       # not a number
           "\n")
    out = call_as_anon(pg_engine, code, csv)
    assert (out["saved"], out["skipped"], out["status"]) == (3, 4, "partial")
    assert a.get_phone_uploads()[0]["message"] == "4 rows could not be read"
    days = {d["date"]: d for d in a.get_activity_days()}
    assert days[t - dt.timedelta(days=1)]["steps"] == 8432
    assert days[t - dt.timedelta(days=2)]["steps"] == 12345
    assert days[t - dt.timedelta(days=2)]["exercise_minutes"] == 0
    days = sorted(a.get_activity_days(), key=lambda d: d["date"], reverse=True)
    d = days[0]
    assert d["steps"] == 8432 and d["exercise_minutes"] == 35.5


@pg
# A wrong code, or a revoked one, saves nothing.
def test_wrong_or_revoked_code_saves_nothing(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    code = a.create_phone_token()
    for bad in ("x" * 32, "", None):
        with pytest.raises(Exception):
            call_as_anon(pg_engine, bad, f"date,steps,exercise_minutes\n{dt.date.today()},5000,40")
    a.revoke_phone_token()
    with pytest.raises(Exception):
        call_as_anon(pg_engine, code, f"date,steps,exercise_minutes\n{dt.date.today()},5000,40")
    assert a.get_activity_days() == [] and a.get_phone_uploads() == []


@pg
# The public key cannot read any table directly (row-level security works).
def test_public_key_cannot_read_tables(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    a.create_phone_token()
    with pg_engine.begin() as c:
        c.execute(text("set local role anon"))
        for t in ("users", "activity_days", "assessments", "phone_upload_tokens",
                  "phone_uploads"):
            assert c.execute(text(f"select count(*) from {t}")).scalar_one() == 0


@pg
# The database itself refuses changes to a saved questionnaire (Sara's lock, tested here too).
def test_postgres_refuses_questionnaire_updates(pg_engine):
    """Supabase: the trigger created by init_db (and sql/questionnaire_lock.sql) blocks UPDATE."""
    from sqlalchemy.exc import SQLAlchemyError
    s = storage.UserStore(pg_engine, "google:lock"); s.ensure_user()
    answers = {"age": 30, "gender": 0, "family_history": 1, "favc": 1, "fcvc": 2, "ncp": 3, "caec": 1,
               "smoke": 0, "ch2o": 2, "scc": 0, "calc": 0, "mtrans": 0, "tue": 2, "usual_activity_level": 1}
    s.save_profile(answers)
    with pytest.raises(storage.ProfileLockedError):
        s.save_profile({**answers, "tue": 0})
    with pytest.raises(SQLAlchemyError, match="already saved"):
        with pg_engine.begin() as c:
            c.execute(text("update profiles set tue = 0 where user_id = 'google:lock'"))
    raw = pg_engine.raw_connection()            # the migration file runs cleanly on top of init_db
    try:
        raw.cursor().execute((Path(__file__).resolve().parents[1] / "sql" / "questionnaire_lock.sql").read_text())
        raw.commit()
    finally:
        raw.close()
    assert s.get_profile()["tue"] == 2
    s.delete_account()
    assert s.get_profile() is None
