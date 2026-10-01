import datetime as dt

import pytest
from sqlalchemy import func, select

import storage
from assessment import run_assessment, simulate


def counts(engine, user_id=None):
    out = {}
    with engine.connect() as c:
        for t in (storage.users, storage.profiles, storage.activity_days, storage.assessments):
            q = select(func.count()).select_from(t)
            if user_id:
                q = q.where(t.c.user_id == user_id)
            out[t.name] = c.execute(q).scalar()
    return out


@pytest.fixture
def two_users(engine, example_answers, bundle):
    stores = {}
    for uid, age in [("google:a", 23), ("google:b", 45)]:
        s = storage.UserStore(engine, uid)
        s.ensure_user()
        prof = {k: v for k, v in example_answers.items() if k != "faf"}
        s.save_profile({**prof, "age": age, "usual_activity_level": 1})
        s.save_activity_days([{"date": dt.date.today() - dt.timedelta(days=1), "steps": 5000,
                               "exercise_minutes": 20, "valid_day": True}])
        s.save_assessment(run_assessment(bundle, {**example_answers, "age": age}, "typed", 0))
        stores[uid] = s
    return stores


def test_profile_persists_and_updates_in_place(engine, two_users):
    a = storage.UserStore(engine, "google:a")     # a "new browser session"
    assert a.get_profile()["age"] == 23
    p = a.get_profile()
    p["tue"] = 2
    a.save_profile(p)
    assert a.get_profile()["tue"] == 2 and counts(engine, "google:a")["profiles"] == 1


def test_users_cannot_see_each_other(two_users):
    a, b = two_users["google:a"], two_users["google:b"]
    assert {h["user_id"] for h in a.get_history()} == {"google:a"}
    assert {h["user_id"] for h in b.get_history()} == {"google:b"}
    assert a.get_profile()["age"] == 23 and b.get_profile()["age"] == 45
    assert a.get_latest_assessment()["profile_snapshot"]["age"] == 23


def test_assessments_are_insert_only(two_users, bundle, example_answers):
    a = two_users["google:a"]
    a.save_assessment(run_assessment(bundle, {**example_answers, "age": 23}, "typed", 0))
    assert len(a.get_history()) == 2


def test_whatif_writes_nothing(engine, two_users, bundle, example_answers):
    before = counts(engine)
    simulate(bundle, example_answers, {"faf": 3, "favc": 0, "tue": 0})
    assert counts(engine) == before


def test_delete_removes_all_four_tables_only_for_that_user(engine, two_users):
    two_users["google:a"].delete_account()
    assert counts(engine, "google:a") == {"users": 0, "profiles": 0,
                                          "activity_days": 0, "assessments": 0}
    assert counts(engine, "google:b") == {"users": 1, "profiles": 1,
                                          "activity_days": 1, "assessments": 1}


def test_reimported_day_replaces_old_row(two_users, engine):
    a = two_users["google:a"]
    d = dt.date.today() - dt.timedelta(days=1)
    a.save_activity_days([{"date": d, "steps": 9999, "exercise_minutes": 50, "valid_day": True}])
    rows = a.get_activity_days()
    assert len(rows) == 1 and rows[0]["steps"] == 9999


def test_invalid_profile_rejected_and_nothing_saved(engine):
    s = storage.UserStore(engine, "google:c")
    s.ensure_user()
    with pytest.raises(Exception):
        s.save_profile({"age": 200})
    assert s.get_profile() is None


def test_unreachable_db_raises_storage_error():
    bad = storage.make_engine("postgresql+psycopg2://x:y@127.0.0.1:1/none?connect_timeout=1")
    with pytest.raises(storage.StorageError):
        storage.UserStore(bad, "google:z").get_profile()


def test_store_requires_user_id(engine):
    with pytest.raises(ValueError):
        storage.UserStore(engine, "")
