# ---------------------------------------------------------------------------
# tests/test_phase6_activity.py - automatic checks for activity.py (Latifa)
#
# A "test" is a small function that runs our code with made-up data and checks
# the answer with `assert`. If an assert is false, the test fails. Run all
# tests with:  pytest   (GitHub also runs them on every push, see
# .github/workflows/tests.yml). These 9 tests cover the file import and
# the 7-worn-day rule.
# ---------------------------------------------------------------------------
import datetime as dt
import io

import activity

# All test dates are counted back from today, so the tests never go out of date.
TODAY = dt.date.today()


# Helper: builds a small CSV file in memory, one day per value in `minutes`,
# ending yesterday. Every day gets 6,000 steps (worn) unless told otherwise.
def csv_for(minutes, steps=6000):
    lines = ["date,steps,exercise_minutes"]
    for i, m in enumerate(reversed(minutes), start=1):
        lines.append(f"{(TODAY - dt.timedelta(days=i)).isoformat()},{steps},{m}")
    return io.BytesIO("\n".join(lines).encode())


# Helper: runs the same three steps as the app: read file -> keep valid days -> choose the answer.
def resolve(f, typed=2):
    days, errors = activity.parse_export(f)
    valid = [d for d in days if activity.validate_day(d)]
    return activity.resolve_activity_level(valid, typed), errors


# An empty file -> the typed answer (2) is used.
def test_zero_days_falls_back_to_typed():
    (lvl, src, n), _ = resolve(io.BytesIO(b"date,steps,exercise_minutes\n"), typed=2)
    assert (lvl, src, n) == (2, "typed", 0)


# Only 3 days -> not enough (7 needed) -> the typed answer is used.
def test_three_days_falls_back_to_typed():
    (lvl, src, n), _ = resolve(csv_for([60, 60, 60]), typed=1)
    assert (lvl, src, n) == (1, "typed", 0)


# 7 worn days -> the Watch answer is used.
def test_seven_days_uses_watch():
    # 3 of 7 days >= 30 min -> "2–4 days a week" = level 2
    (lvl, src, n), errs = resolve(csv_for([0, 45, 10, 30, 5, 60, 20]), typed=0)
    assert (lvl, src, n) == (2, "watch", 7) and not errs


# With more than 7 worn days, only the 7 most recent are counted.
def test_only_last_seven_valid_days_count():
    # 10 days: first 3 very active, last 7 inactive -> level 0
    (lvl, src, _), _ = resolve(csv_for([90, 90, 90] + [0] * 7), typed=3)
    assert (lvl, src) == (0, "watch")


# Days under 1,000 steps are skipped (not counted as 'no exercise'), so this falls back to typed.
def test_unworn_days_are_missing_not_zero():
    # 7 rows but 2 below the steps threshold -> only 5 valid -> fallback
    days, _ = activity.parse_export(csv_for([40] * 7))
    days[0]["steps"] = days[1]["steps"] = 100
    valid = [d for d in days if activity.validate_day(d)]
    assert activity.resolve_activity_level(valid, 1) == (1, "typed", 0)


# Future days and days older than 28 days are not used; yesterday is.
def test_future_and_stale_days_invalid():
    assert not activity.validate_day({"date": TODAY + dt.timedelta(days=1), "steps": 9000})
    assert not activity.validate_day({"date": TODAY - dt.timedelta(days=60), "steps": 9000})
    assert activity.validate_day({"date": TODAY - dt.timedelta(days=1), "steps": 9000})


# A file with broken rows: bad rows are reported, good rows are still kept.
def test_malformed_rows_reported_and_valid_rows_kept():
    f = io.BytesIO(("date,steps,exercise_minutes\n"
                    f"{TODAY - dt.timedelta(days=1)},5000,30\n"
                    "2026-13-45,5000,30\nnot-a-date,abc,10\n"
                    f"{TODAY - dt.timedelta(days=2)},-5,10\n").encode())
    days, errors = activity.parse_export(f)
    assert len(days) == 1 and len(errors) == 3
    assert all(e.startswith("Row ") for e in errors)


# JSON files and other column names (e.g. Apple Health's) are accepted.
def test_json_and_column_aliases():
    f = io.BytesIO(b'{"days":[{"Date":"2026-09-01","Step Count":"7,000","Apple Exercise Time":12}]}')
    days, errors = activity.parse_export(f)
    assert not errors and days[0]["steps"] == 7000 and days[0]["exercise_minutes"] == 12


# Exercise days -> questionnaire answer: 0 -> 0, 1-2 -> 1, 3-4 -> 2, 5-7 -> 3.
def test_count_to_level_mapping():
    assert [activity.count_to_level(n) for n in range(8)] == [0, 1, 1, 2, 2, 3, 3, 3]
