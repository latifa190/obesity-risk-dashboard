"""BMI tracker: calculation, categories, trend rule, status-vs-habits messages,
weight import, storage isolation and deletion, and the iPhone weight function."""
# ---------------------------------------------------------------------------
# tests/test_bmi.py - automatic checks for bmi.py and the weight upload (Latifa)
# 18 checks in total (some tests run several times with different values).
# ---------------------------------------------------------------------------
import datetime as dt
import os

import pytest
from sqlalchemy import select, text

import bmi
import storage
# Reuse the PostgreSQL set-up from test_phone_upload.py for the last test.
from test_phone_upload import pg_engine  # noqa: F401  (shared Postgres fixture)

# A fixed start date for the made-up weight series.
D0 = dt.date(2026, 1, 1)


# BMI maths and the exact category boundaries (18.5, 25, 30, 35, 40).
def test_bmi_and_categories_at_boundaries():
    assert bmi.bmi(70, 175) == pytest.approx(22.857, abs=1e-3)
    assert bmi.category(18.49)[0] == "under" and bmi.category(18.5)[0] == "healthy"
    assert bmi.category(24.99)[0] == "healthy" and bmi.category(25.0)[0] == "over"
    assert bmi.category(30.0)[0] == "obese1" and bmi.category(35.0)[0] == "obese2"
    assert bmi.category(40.0)[0] == "obese3" and bmi.category(60)[1] == "Obesity (level 3)"
    lo, hi = bmi.healthy_weight_range(175)
    assert lo == pytest.approx(56.66, abs=0.01) and hi == pytest.approx(76.26, abs=0.01)


# Impossible heights (too short, too tall, letters, empty, not-a-number) are refused.
@pytest.mark.parametrize("h", [119, 231, "abc", None, float("nan")])
def test_implausible_height_rejected(h):
    with pytest.raises(bmi.BodyDataError):
        bmi.validate_height(h)


# Impossible weights are refused.
@pytest.mark.parametrize("w", [24, 351, "x", float("inf")])
def test_implausible_weight_rejected(w):
    with pytest.raises(bmi.BodyDataError):
        bmi.validate_weight(w)


# The BMI page is for adults only (20+).
def test_adult_only():
    assert bmi.is_adult(20) and bmi.is_adult(45) and not bmi.is_adult(19) and not bmi.is_adult(None)


# Helper: makes weigh-ins that change by `per_week` kg a week, plus optional noise.
def series(start_w, per_week, days, noise=()):
    return [{"date": D0 + dt.timedelta(days=d), "weight_kg": start_w + per_week / 7 * d + (noise[i] if noise else 0)}
            for i, d in enumerate(days)]


# No trend with fewer than 4 readings or under 21 days, and the message says what's missing.
def test_trend_waits_for_enough_readings():
    t = bmi.trend(series(90, -0.5, [0, 7, 14]), D0 + dt.timedelta(days=14))
    assert t["status"] == "not_enough"
    t = bmi.trend(series(90, -0.5, [0, 3, 5, 7]), D0 + dt.timedelta(days=7))      # 4 readings but 7 days
    assert t["status"] == "not_enough"
    tone, s = bmi.trend_sentence(t, "obese1")
    assert "Too early" in s


# A steady loss is detected; losing faster than 1 kg a week is flagged.
def test_trend_detects_steady_loss_and_flags_fast_loss():
    days = list(range(0, 29, 3))
    t = bmi.trend(series(95, -0.5, days, [0.3, -0.2, 0.1, -0.3, 0.2, 0, -0.1, 0.2, -0.2, 0.1]), D0 + dt.timedelta(days=28))
    assert t["status"] == "down" and t["slope"] == pytest.approx(-0.5, abs=0.15) and not t["fast_loss"]
    tone, s = bmi.trend_sentence(t, "obese1")
    assert tone == "good" and "towards a healthier weight" in s
    fast = bmi.trend(series(95, -1.5, days), D0 + dt.timedelta(days=28))
    assert fast["fast_loss"] and bmi.trend_sentence(fast, "obese1")[0] == "attention"


# Random ups and downs with no real change -> 'unclear', never a false trend.
def test_trend_does_not_invent_change_from_noise():
    noise = [0.8, -0.6, 0.4, -0.9, 0.7, -0.3, 0.5, -0.8, 0.6, -0.4]
    t = bmi.trend(series(80, 0.0, list(range(0, 29, 3)), noise), D0 + dt.timedelta(days=28))
    assert t["status"] == "unclear"


# Only the last 8 weeks are used.
def test_trend_uses_only_last_8_weeks():
    old = series(100, 0, [0, 7, 14, 21])                        # Jan
    new = series(80, 0, [100, 107, 114, 121])                   # April
    t = bmi.trend(old + new, D0 + dt.timedelta(days=121))
    assert t["n"] == 4 and all(p["weight_kg"] == 80 for p in t["points"])


# Weight files: Apple Health column names, duplicates, bad rows, missing columns, empty file.
def test_parse_weight_file():
    rows, errs = bmi.parse_weights(b"Date,Body Mass (kg)\n2026-10-01,84.2\n2026-10-04,83.9\n2026-10-04,80\nbad,1\n2026-10-08,999\n")
    assert [r["weight_kg"] for r in rows] == [84.2, 83.9] and len(errs) == 3
    assert bmi.parse_weights(b"date,steps\n2026-10-01,5\n")[1] == ["The file needs a 'date' column and a 'weight_kg' column."]
    assert bmi.parse_weights(b"")[1] == ["The file is empty."]


# Users can't see each other's weights; a date entered again replaces the old weight; deleting removes everything.
def test_storage_isolation_replace_and_deletion(engine):
    a = storage.UserStore(engine, "google:a"); a.ensure_user()
    b = storage.UserStore(engine, "google:b"); b.ensure_user()
    a.set_height(175)
    first = a.get_body_profile()["consented_at"]
    a.set_height(176)
    assert a.get_body_profile()["height_cm"] == 176 and a.get_body_profile()["consented_at"] == first
    a.save_weights([{"date": D0, "weight_kg": 90}, {"date": D0 + dt.timedelta(days=3), "weight_kg": 89.5}], "file")
    a.save_weights([{"date": D0, "weight_kg": 91}], "manual")                    # same date replaces
    w = a.get_weights()
    assert [x["weight_kg"] for x in w] == [91, 89.5] and w[0]["source"] == "manual"
    assert b.get_weights() == [] and b.get_body_profile() is None
    with pytest.raises(bmi.BodyDataError):
        a.save_weights([{"date": dt.date.today() + dt.timedelta(days=5), "weight_kg": 80}], "manual")
    with pytest.raises(bmi.BodyDataError):
        a.save_weights([{"date": D0, "weight_kg": 10}], "manual")
    a.delete_weight(D0)
    assert len(a.get_weights()) == 1
    a.delete_body_data()
    assert a.get_weights() == [] and a.get_body_profile() is None
    a.set_height(170); a.save_weights([{"date": D0, "weight_kg": 70}], "manual")
    a.delete_account()
    with engine.connect() as c:
        assert c.execute(select(storage.body_weights)).all() == []
        assert c.execute(select(storage.body_profiles)).all() == []


# ---- iPhone weight upload (real PostgreSQL; see test_phone_upload.py) --------------
# The iPhone weight test needs a real PostgreSQL database (see test_phone_upload.py).
PG_URL = os.environ.get("TEST_POSTGRES_URL")
pg = pytest.mark.skipif(not PG_URL, reason="set TEST_POSTGRES_URL to run Postgres tests")


@pg
# submit_weight() refuses users who haven't switched tracking on, and saves only for the code's owner.
def test_submit_weight_requires_tracking_and_saves_owner_only(pg_engine):
    a = storage.UserStore(pg_engine, "google:a"); a.ensure_user()
    b = storage.UserStore(pg_engine, "google:b"); b.ensure_user()
    code = a.create_phone_token()
    t = dt.date.today()
    csv = f"date,weight_kg\n{t - dt.timedelta(days=3)},84.2\n{t},83.9\n{t},9\nnot-a-date,80\n"
    def call(c):
        with pg_engine.begin() as conn:
            conn.execute(text("set local role anon"))
            return conn.execute(text("select submit_weight(:t, :c)"), {"t": code, "c": c}).scalar_one()
    out = call(csv)
    assert out["saved"] == 0 and "not switched on" in out["error"] and a.get_weights() == []
    a.set_height(175)
    out = call(csv)
    assert out == {"saved": 2, "skipped": 2}
    assert [w["weight_kg"] for w in a.get_weights()] == [84.2, 83.9] and b.get_weights() == []
    assert all(w["source"] == "iphone" for w in a.get_weights())
    with pg_engine.begin() as conn:
        conn.execute(text("set local role anon"))
        for tbl in ("body_profiles", "body_weights"):
            assert conn.execute(text(f"select count(*) from {tbl}")).scalar_one() == 0
