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
# ---------------------------------------------------------------------------
# WHAT THIS FILE DOES (in plain words)
#
# This file is the "brain" of the Apple Watch feature. It does four jobs:
#   1. parse_export()          reads a file the user uploads (CSV or JSON) and
#                              turns each row into a tidy day:
#                              {date, steps, exercise_minutes}.
#   2. validate_day()          decides if a day can be used: was the Watch worn
#                              (1,000+ steps), and is the day recent (last 28
#                              days) and not in the future?
#   3. resolve_activity_level() turns the 7 most recent worn days into the
#                              questionnaire's exercise answer (0 to 3). If
#                              there aren't 7 worn days yet, it uses the
#                              answer the user typed instead.
#   4. sync_health()           looks at the nightly iPhone upload log and
#                              writes a friendly message: is the automatic
#                              sync working or not?
#
# WHO USES THIS FILE
#   - app_pages/activity.py   (the Apple Watch page) uses all four jobs.
#   - app_pages/assessment.py uses validate_day() and resolve_activity_level()
#                             to decide which exercise answer goes into the
#                             model.
#   - app_pages/home.py       uses validate_day() for the "X of 7" tile.
#   - app_pages/weight.py     uses MIN_STEPS_WORN and ACTIVE_DAY_MINUTES for
#                             the exercise bars under the weight chart.
#   - bmi.py                  borrows _parse_date() so weight files accept the
#                             same date formats.
#   - reports/hardware_eval/participants.py replays real and synthetic
#                             records through this same rule (report Table 6.11).
#   - tests/test_phase6_activity.py and tests/test_phone_upload.py test it.
#
# WHERE THE ANSWER GOES NEXT
#   The 0–3 answer from resolve_activity_level() is passed to the model. The
#   model's first step (any_activity() in binary_model.py, Shahad's file)
#   squashes it to yes/no: 0 = no regular exercise, 1–3 = some exercise.
# ---------------------------------------------------------------------------

# "annotations" lets us write type hints like  list[dict] | None  on older Python.
from __future__ import annotations

import csv              # reads CSV text row by row
import datetime as dt   # dates and times (dt.date, dt.datetime)
import io               # lets us treat a text string like a file, so csv can read it
import json             # reads JSON text

# --- Thresholds (agreed by the team; check them against the UAE survey) ----
# These four numbers ARE the activity rule. Changing one here changes it
# everywhere in the app, because the pages read these names instead of
# typing the numbers themselves.
MIN_STEPS_WORN = 1000        # below this, the watch probably wasn't worn -> missing day
ACTIVE_DAY_MINUTES = 30      # exercise minutes for a day to count as an "exercise day"
                             # (30 minutes = Apple's daily Exercise-ring goal)
REQUIRED_DAYS = 7            # valid days needed before the watch value is used
                             # (7 days = one week, because the question asks "days a week")
RECENT_WINDOW_DAYS = 28      # ignore days older than this (stale exports)
                             # (the dashboard describes current habits, not old ones)

# Different apps name the same column differently ("Step Count", "steps",
# "Apple Exercise Time"...). This table lists the names we accept for each of
# our three columns, so a user doesn't have to rename columns by hand.
ALIASES = {
    "date": {"date", "day", "start date", "startdate"},
    "steps": {"steps", "step count", "stepcount", "steps (count)"},
    "exercise_minutes": {"exercise_minutes", "exercise minutes", "exercise time",
                         "apple exercise time", "apple exercise time (min)",
                         "exercise", "exerciseminutes"},
}


def _norm(name: str) -> str:
    # Makes column names comparable: removes spaces at the ends, lower-cases
    # everything and treats "_" like a space. So "Step_Count " == "step count".
    # (A leading "_" in a function name means "helper used only inside this file".)
    return name.strip().lower().replace("_", " ") if name else ""


def _canonical(name: str) -> str | None:
    # Given any column name from the user's file, return OUR name for it
    # ("date", "steps" or "exercise_minutes"), or None if we don't recognise it
    # (unknown columns are simply ignored).
    n = _norm(name)
    for key, names in ALIASES.items():
        if n in {_norm(a) for a in names}:
            return key
    return None


def _parse_date(value) -> dt.date:
    # Turns text such as "2026-09-24" or "24/09/2026" into a real date.
    # We try each common format in turn; the first one that works wins.
    # bmi.py imports this function too, so weight files accept the same formats.
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue    # this format didn't match: try the next one
    # ISO timestamps such as 2026-09-24T00:00:00+04:00
    try:
        return dt.datetime.fromisoformat(s).date()
    except ValueError:
        # Nothing matched. Raising an error here is caught in parse_export(),
        # which reports "Row N: unrecognised date ..." and skips that row.
        raise ValueError(f"unrecognised date '{s}'")


def _parse_number(value, field: str) -> float:
    # Turns text like "8,432" into the number 8432.0, and refuses empty or
    # negative values (you can't walk -50 steps). The error message names the
    # field so the user knows what to fix.
    if value is None or str(value).strip() == "":
        raise ValueError(f"{field} is empty")
    v = float(str(value).replace(",", "").strip())   # letters here raise ValueError too
    if v < 0:
        raise ValueError(f"{field} is negative")
    return v


def parse_export(uploaded_file) -> tuple[list[dict], list[str]]:
    """Parse an uploaded CSV/JSON export.

    Returns (days, errors): days is a list of {date, steps, exercise_minutes}
    dicts for every row that parsed; errors lists specific per-row problems.
    Malformed rows are reported and skipped — valid rows are still used.
    """
    # Called by the Apple Watch page when the user uploads a file.
    # Design choice: one bad row should NOT throw away the whole file, so we
    # collect good rows in `days` and explain bad rows in `errors`.

    # Step 1: get the file's text. Uploaded files arrive as bytes, so decode
    # them. "utf-8-sig" also removes the invisible marker Excel adds to CSVs.
    raw = uploaded_file.read() if hasattr(uploaded_file, "read") else uploaded_file
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig", errors="replace")
    text = raw.strip()
    if not text:
        return [], ["The file is empty."]

    # Step 2: decide if it's JSON or CSV. JSON always starts with [ or {.
    records: list[dict]
    if text[0] in "[{":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            # Broken JSON: tell the user the line number so they can find it.
            return [], [f"Not valid JSON: {e.msg} (line {e.lineno})."]
        # Accept both a plain list of days, or {"days": [...]}.
        records = obj.get("days", []) if isinstance(obj, dict) else obj
        if not isinstance(records, list):
            return [], ["JSON must be a list of days or an object with a 'days' list."]
    else:
        # CSV: DictReader uses the first line as column names, then gives us
        # each following line as a dictionary {column name: value}.
        reader = csv.DictReader(io.StringIO(text))
        records = list(reader)

    # Step 3: check every row. `seen` remembers dates we've already accepted,
    # so a date that appears twice is only kept once.
    days, errors, seen = [], [], set()
    for i, rec in enumerate(records, start=1):      # i = row number shown to the user
        if not isinstance(rec, dict):
            errors.append(f"Row {i}: not a record.")
            continue
        # Rename the user's columns to our three names (see ALIASES above).
        row = {}
        for k, v in rec.items():
            c = _canonical(k) if k else None
            if c:
                row[c] = v
        missing = [f for f in ("date", "steps", "exercise_minutes") if f not in row]
        if missing:
            errors.append(f"Row {i}: missing column(s) {', '.join(missing)}.")
            continue
        # Convert the text values into a real date and real numbers. If any
        # of them is wrong, report this row and move on to the next one.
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
    # Oldest first, so later code can simply take the last 7 as "most recent".
    days.sort(key=lambda r: r["date"])
    return days, errors


def validate_day(day: dict, today: dt.date | None = None) -> bool:
    """A day counts as worn/valid if its date is real, not in the future, not
    stale, and it clears the minimum-steps threshold (so an unworn watch reads
    as missing data, not as zero activity)."""
    # WHY the steps check matters: a Watch left on the charger records 0
    # exercise minutes. If we counted that day, it would look like "no
    # exercise" and could wrongly raise the user's estimate. So a day under
    # 1,000 steps is treated as "not worn" and skipped instead.
    #
    # `today` can be passed in by tests and by the hardware evaluation script
    # (to replay old records as if each date were "today"); normally it's
    # left empty and the real date is used.
    today = today or dt.date.today()
    d = day.get("date")
    if not isinstance(d, dt.date):
        return False
    # Future dates (a wrong phone clock) and days 28+ days old are not used.
    if d > today or (today - d).days >= RECENT_WINDOW_DAYS:
        return False
    return day.get("steps", 0) >= MIN_STEPS_WORN


def count_to_level(active_days: int) -> int:
    """Map exercise days in a week onto the UCI FAF answers:
    0 = none, 1 = 1–2 days, 2 = 2–4 days, 3 = 4–5 days."""
    # The questionnaire (and the survey the model learned from) asks
    # "how many days a week do you exercise?" with 4 answers. This turns a
    # count of exercise days into the matching answer, so a Watch answer and
    # a typed answer mean exactly the same thing to the model.
    #   0 days -> 0,  1-2 days -> 1,  3-4 days -> 2,  5-7 days -> 3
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
    # This is the ONE place that decides which exercise answer the model gets.
    # The model has a single exercise input, so the Watch and the typed answer
    # can never both be used: this function picks one.
    #
    # The `source` ("watch" or "typed") is saved with every assessment, so
    # anyone looking at a result later (including a physician) can see where
    # the exercise answer came from.
    #
    # The assessment page still lets the user override the Watch's answer;
    # that override happens on the page, after this function.
    if len(valid_days) < REQUIRED_DAYS:
        # Not enough worn days yet: use what the user typed in the questionnaire.
        return int(typed_fallback), "typed", 0
    # Sort oldest -> newest and keep the last 7 = the 7 most recent WORN days
    # (not the last 7 calendar days: unworn days were already filtered out).
    last7 = sorted(valid_days, key=lambda r: r["date"])[-REQUIRED_DAYS:]
    # Count how many of those 7 days had 30+ exercise minutes.
    active = sum(1 for d in last7 if d["exercise_minutes"] >= ACTIVE_DAY_MINUTES)
    return count_to_level(active), "watch", REQUIRED_DAYS


# -- automatic upload health (iPhone Shortcut -> submit_activity) -------------
# The iPhone Shortcut sends data straight to the database function
# submit_activity() in sql/phone_upload.sql. Each run writes one row to the
# phone_uploads log table. The Apple Watch page reads that log (newest first)
# and calls sync_health() to tell the user whether things are working.
SYNC_LATE_HOURS = 36        # a nightly upload older than this means a missed night
                            # (36 not 24, so a slightly late run isn't flagged)


def sync_health(uploads: list[dict], now: dt.datetime, today: dt.date) -> tuple[str, str]:
    """Judge the automatic sync from the upload log (newest first).

    Returns (level, message), level one of "none", "ok", "warning", "error".
    `now` is the current UTC time; `today` is the user's local date.
    """
    # The checks run in order of importance; the FIRST problem found is the
    # message shown. The level decides the colour of the box on the page
    # (green = ok, yellow = warning, red = error, blue = none).
    if not uploads:
        # A link code exists but the Shortcut has never sent anything.
        return "none", ("No automatic uploads have arrived yet. Run the Shortcut once by hand "
                        "to check it, then let the nightly automation take over.")
    last = uploads[0]                   # the newest upload
    received = last["received_at"]
    if received.tzinfo is None:                       # SQLite drops the timezone
        # (the local test database forgets the timezone; treat it as UTC)
        received = received.replace(tzinfo=dt.timezone.utc)
    hours = (now - received).total_seconds() / 3600
    if hours > SYNC_LATE_HOURS:
        # Nothing new for over a day and a half: the nightly run probably failed.
        days = int(hours // 24)
        return "warning", (f"Nothing has arrived for {days} day{'s' if days != 1 else ''}. "
                           "The nightly automation may not have run: check it is set to "
                           "\"Run Immediately\" and runs while the iPhone is usually unlocked.")
    if last["status"] in ("error", "empty"):
        # The upload arrived but nothing could be saved (bad rows, or no rows).
        return "error", (f"The last upload saved nothing: {last.get('message') or 'unknown problem'}. "
                         "Open the Shortcut and run it by hand to see what it sends.")
    if last.get("days_worn", 0) == 0:
        # Rows arrived but every day was under 1,000 steps. Common cause: the
        # iPhone was locked, so iOS didn't let the Shortcut read Health data.
        return "warning", ("The last upload arrived but had no worn days (all under "
                           f"{MIN_STEPS_WORN:,} steps). Health data may have been locked, or the "
                           "Watch hadn't synced to the iPhone yet.")
    if last.get("last_day") and last["last_day"] < today - dt.timedelta(days=1):
        # The newest day sent is older than yesterday: the Watch may not be
        # syncing to the iPhone's Health app.
        return "warning", (f"The newest day in the last upload is {last['last_day']:%d %b}. "
                           "The Watch may not be syncing to the iPhone's Health app.")
    if last["status"] == "partial":
        # Some rows saved, some rejected.
        return "warning", f"Saved, but {last.get('message') or 'some rows could not be read'}."
    return "ok", "Automatic sync is working."
