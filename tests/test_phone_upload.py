"""Phone link code (automatic Watch upload).

The SQLite tests always run. The Postgres tests run the real SQL function in
sql/phone_upload.sql and only run when TEST_POSTGRES_URL points at an empty
throwaway Postgres database (never your Supabase project), e.g.
    TEST_POSTGRES_URL=postgresql+psycopg2://postgres@localhost:5432/test
"""
import datetime as dt
import os
from pathlib import Path

import pytest
from sqlalchemy import select, text

import storage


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


def test_delete_account_removes_phone_link(engine):
    s = storage.UserStore(engine, "google:a")
    s.ensure_user()
    s.create_phone_token()
    s.delete_account()
    with engine.connect() as c:
        assert c.execute(select(storage.phone_upload_tokens)).all() == []


PG_URL = os.environ.get("TEST_POSTGRES_URL")
SQL = (Path(__file__).resolve().parents[1] / "sql" / "phone_upload.sql").read_text()
pg = pytest.mark.skipif(not PG_URL, reason="set TEST_POSTGRES_URL to run Postgres tests")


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
        for t in ("users", "profiles", "activity_days", "assessments", "phone_upload_tokens"):
            c.execute(text(f"alter table {t} enable row level security"))
    yield e
    e.dispose()


def call_as_anon(e, token, csv):
    with e.begin() as c:
        c.execute(text("set local role anon"))
        return c.execute(text("select submit_activity(:t, :c)"), {"t": token, "c": csv}).scalar_one()


@pg
def test_function_saves_days_for_code_owner_only(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    b = storage.UserStore(pg_engine, "google:b"); b.ensure_user()
    code = a.create_phone_token()
    today = dt.date.today()
    rows = [f"{today - dt.timedelta(days=i)},{9000 + i},{30 + i}" for i in range(8)]
    out = call_as_anon(pg_engine, code, "date,steps,exercise_minutes\n" + "\n".join(rows))
    assert out == {"saved": 8, "skipped": 0}
    assert len(a.get_activity_days()) == 8 and b.get_activity_days() == []
    assert a.get_phone_link()["last_used_at"] is not None
    # Re-upload replaces the same dates instead of duplicating them.
    out = call_as_anon(pg_engine, code, f"date,steps,exercise_minutes\n{today},500,0\r\n")
    days = {d["date"]: d for d in a.get_activity_days()}
    assert len(days) == 8 and days[today]["steps"] == 500 and days[today]["valid_day"] is False


@pg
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
    assert call_as_anon(pg_engine, code, csv) == {"saved": 3, "skipped": 4}
    days = {d["date"]: d for d in a.get_activity_days()}
    assert days[t - dt.timedelta(days=1)]["steps"] == 8432
    assert days[t - dt.timedelta(days=2)]["steps"] == 12345
    assert days[t - dt.timedelta(days=2)]["exercise_minutes"] == 0
    days = sorted(a.get_activity_days(), key=lambda d: d["date"], reverse=True)
    d = days[0]
    assert d["steps"] == 8432 and d["exercise_minutes"] == 35.5


@pg
def test_wrong_or_revoked_code_saves_nothing(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    code = a.create_phone_token()
    for bad in ("x" * 32, "", None):
        with pytest.raises(Exception):
            call_as_anon(pg_engine, bad, f"date,steps,exercise_minutes\n{dt.date.today()},5000,40")
    a.revoke_phone_token()
    with pytest.raises(Exception):
        call_as_anon(pg_engine, code, f"date,steps,exercise_minutes\n{dt.date.today()},5000,40")
    assert a.get_activity_days() == []


@pg
def test_public_key_cannot_read_tables(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    a.create_phone_token()
    with pg_engine.begin() as c:
        c.execute(text("set local role anon"))
        for t in ("users", "activity_days", "assessments", "phone_upload_tokens"):
            assert c.execute(text(f"select count(*) from {t}")).scalar_one() == 0
