"""
activity.py — converts an exported Apple Watch file into the model's 0–3
physical-activity scale (the UCI 'FAF' question).

Accepted file formats (one entry per day):
    CSV:  date,steps,exercise_minutes
          2026-09-24,8432,35
    JSON: [{"date": "2026-09-24", "steps": 8432, "exercise_minutes": 35}, ...]
          or {"days": [ ...same... ]}
Common Health/Shortcuts column names are accepted as aliases (see ALIASES).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json

# --- Thresholds (agreed by the team; check them against the UAE survey) ----
MIN_STEPS_WORN = 1000        # below this, the watch probably wasn't worn -> missing day
ACTIVE_DAY_MINUTES = 30      # exercise minutes for a day to count as an "exercise day"
REQUIRED_DAYS = 7            # valid days needed before the watch value is used
RECENT_WINDOW_DAYS = 28      # ignore days older than this (stale exports)

ALIASES = {
    "date": {"date", "day", "start date", "startdate"},
    "steps": {"steps", "step count", "stepcount", "steps (count)"},
    "exercise_minutes": {"exercise_minutes", "exercise minutes", "exercise time",
                         "apple exercise time", "apple exercise time (min)",
                         "exercise", "exerciseminutes"},
}


def _norm(name: str) -> str:
    return name.strip().lower().replace("_", " ") if name else ""


def _canonical(name: str) -> str | None:
    n = _norm(name)
    for key, names in ALIASES.items():
        if n in {_norm(a) for a in names}:
            return key
    return None


def _parse_date(value) -> dt.date:
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    # ISO timestamps such as 2026-09-24T00:00:00+04:00
    try:
        return dt.datetime.fromisoformat(s).date()
    except ValueError:
        raise ValueError(f"unrecognised date '{s}'")


def _parse_number(value, field: str) -> float:
    if value is None or str(value).strip() == "":
        raise ValueError(f"{field} is empty")
    v = float(str(value).replace(",", "").strip())
    if v < 0:
        raise ValueError(f"{field} is negative")
    return v


def parse_export(uploaded_file) -> tuple[list[dict], list[str]]:
    """Parse an uploaded CSV/JSON export.

    Returns (days, errors): days is a list of {date, steps, exercise_minutes}
    dicts for every row that parsed; errors lists specific per-row problems.
    Malformed rows are reported and skipped — valid rows are still used.
    """
    raw = uploaded_file.read() if hasattr(uploaded_file, "read") else uploaded_file
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig", errors="replace")
    text = raw.strip()
    if not text:
        return [], ["The file is empty."]

    records: list[dict]
    if text[0] in "[{":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            return [], [f"Not valid JSON: {e.msg} (line {e.lineno})."]
        records = obj.get("days", []) if isinstance(obj, dict) else obj
        if not isinstance(records, list):
            return [], ["JSON must be a list of days or an object with a 'days' list."]
    else:
        reader = csv.DictReader(io.StringIO(text))
        records = list(reader)

    days, errors, seen = [], [], set()
    for i, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            errors.append(f"Row {i}: not a record.")
            continue
        row = {}
        for k, v in rec.items():
            c = _canonical(k) if k else None
            if c:
                row[c] = v
        missing = [f for f in ("date", "steps", "exercise_minutes") if f not in row]
        if missing:
            errors.append(f"Row {i}: missing column(s) {', '.join(missing)}.")
            continue
        try:
            d = _parse_date(row["date"])
            steps = int(round(_parse_number(row["steps"], "steps")))
            mins = _parse_number(row["exercise_minutes"], "exercise minutes")
        except ValueError as e:
            errors.append(f"Row {i}: {e}.")
            continue
        if d in seen:
            errors.append(f"Row {i}: duplicate date {d.isoformat()} (first entry kept).")
            continue
        seen.add(d)
        days.append({"date": d, "steps": steps, "exercise_minutes": float(mins)})
    days.sort(key=lambda r: r["date"])
    return days, errors


def validate_day(day: dict, today: dt.date | None = None) -> bool:
    """A day counts as worn/valid if its date is real, not in the future, not
    stale, and it clears the minimum-steps threshold (so an unworn watch reads
    as missing data, not as zero activity)."""
    today = today or dt.date.today()
    d = day.get("date")
    if not isinstance(d, dt.date):
        return False
    if d > today or (today - d).days >= RECENT_WINDOW_DAYS:
        return False
    return day.get("steps", 0) >= MIN_STEPS_WORN


def count_to_level(active_days: int) -> int:
    """Map exercise days in a week onto the UCI FAF answers:
    0 = none, 1 = 1–2 days, 2 = 2–4 days, 3 = 4–5 days."""
    if active_days <= 0:
        return 0
    if active_days <= 2:
        return 1
    if active_days <= 4:
        return 2
    return 3


def resolve_activity_level(valid_days: list[dict], typed_fallback: int) -> tuple[int, str, int]:
    """Returns (activity_level, source, days_used).

    With >= 7 valid days: counts how many of the 7 most recent crossed the
    exercise-minutes threshold and maps that count to 0–3; source='watch'.
    Otherwise falls back to the typed answer; source='typed', days_used=0.
    """
    if len(valid_days) < REQUIRED_DAYS:
        return int(typed_fallback), "typed", 0
    last7 = sorted(valid_days, key=lambda r: r["date"])[-REQUIRED_DAYS:]
    active = sum(1 for d in last7 if d["exercise_minutes"] >= ACTIVE_DAY_MINUTES)
    return count_to_level(active), "watch", REQUIRED_DAYS


# -- automatic upload health (iPhone Shortcut -> submit_activity) -------------
SYNC_LATE_HOURS = 36        # a nightly upload older than this means a missed night


def sync_health(uploads: list[dict], now: dt.datetime, today: dt.date) -> tuple[str, str]:
    """Judge the automatic sync from the upload log (newest first).

    Returns (level, message), level one of "none", "ok", "warning", "error".
    `now` is the current UTC time; `today` is the user's local date.
    """
    if not uploads:
        return "none", ("No automatic uploads have arrived yet. Run the Shortcut once by hand "
                        "to check it, then let the nightly automation take over.")
    last = uploads[0]
    received = last["received_at"]
    if received.tzinfo is None:                       # SQLite drops the timezone
        received = received.replace(tzinfo=dt.timezone.utc)
    hours = (now - received).total_seconds() / 3600
    if hours > SYNC_LATE_HOURS:
        days = int(hours // 24)
        return "warning", (f"Nothing has arrived for {days} day{'s' if days != 1 else ''}. "
                           "The nightly automation may not have run: check it is set to "
                           "\"Run Immediately\" and runs while the iPhone is usually unlocked.")
    if last["status"] in ("error", "empty"):
        return "error", (f"The last upload saved nothing: {last.get('message') or 'unknown problem'}. "
                         "Open the Shortcut and run it by hand to see what it sends.")
    if last.get("days_worn", 0) == 0:
        return "warning", ("The last upload arrived but had no worn days (all under "
                           f"{MIN_STEPS_WORN:,} steps). Health data may have been locked, or the "
                           "Watch hadn't synced to the iPhone yet.")
    if last.get("last_day") and last["last_day"] < today - dt.timedelta(days=1):
        return "warning", (f"The newest day in the last upload is {last['last_day']:%d %b}. "
                           "The Watch may not be syncing to the iPhone's Health app.")
    if last["status"] == "partial":
        return "warning", f"Saved, but {last.get('message') or 'some rows could not be read'}."
    return "ok", "Automatic sync is working."
