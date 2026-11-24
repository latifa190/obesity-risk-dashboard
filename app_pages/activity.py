# ---------------------------------------------------------------------------
# app_pages/activity.py — the "Apple Watch activity" page
#
# WHAT THIS PAGE SHOWS (top to bottom):
#   1. A short explanation of how Watch data are used (an expandable box).
#   2. A file uploader, for users who upload a CSV/JSON file by hand.
#   3. "Automatic sync from your iPhone": is the nightly Shortcut working?
#      (only shown once the user has created a phone link code)
#   4. "What your Watch says right now": the exercise answer the Watch
#      currently gives.
#   5. "Your recorded days": a table of the last 28 days.
#
# HOW STREAMLIT PAGES WORK (important for beginners):
#   Streamlit runs this whole file from top to bottom every time the user
#   opens the page or clicks something. There is no "main()" function: each
#   st.something(...) line draws one thing on the screen, in order.
#   That is also why the "How your Watch data is used" box reopens each time
#   you come back: it is drawn again with expanded=True.
#
# WHERE THE WORK REALLY HAPPENS:
#   - activity.py     (Latifa)  all the rules: reading files, worn days, the
#                               7-day rule, and the sync-health messages.
#   - storage.py      (Sara)    reading and saving to the database, reached
#                               through `store` below.
#   - auth.py         (Sara)    who is signed in; whether phone upload is set up.
#   - ui.py           (Shreya)  shared helpers: db_call, local time formatting.
#   - schema.py       (Shahad)  the questionnaire's answer wording.
#   This page only DISPLAYS things; it contains no database code and no
#   model maths (that separation is on purpose, so each part can be tested).
# ---------------------------------------------------------------------------
import datetime as dt
from zoneinfo import ZoneInfo     # converts times to the UAE time zone

import pandas as pd               # builds the tables shown on the page
import streamlit as st            # draws everything on the screen

import activity                   # Latifa's rules (see activity.py)
import auth                       # sign-in and settings (Sara)
import schema                     # questionnaire options, e.g. "1 to 2 days" (Shahad)
from ui import LOCAL_TZ, db_call, local_time   # shared helpers (Shreya)
# db_call(...) runs a database function and, if the database can't be
# reached, shows "We couldn't reach the database just now..." instead of
# crashing the page.

LOCAL_ZONE = ZoneInfo(LOCAL_TZ)   # LOCAL_TZ is "Asia/Dubai", set in ui.py
store = auth.get_store()          # the signed-in user's data store (storage.py).
                                  # Every store.something() call only ever
                                  # reads or writes THIS user's rows.
st.title("Apple Watch activity")
st.write("Your Apple Watch can answer the questionnaire's exercise question for you, using what it "
         "actually measured instead of a guess.")

# ---- 1. Explanation box ----------------------------------------------------
# The numbers in this text are read from activity.py (MIN_STEPS_WORN etc.),
# not typed here, so the explanation can never disagree with the real rule.
with st.expander("How your Watch data is used", expanded=True):
    st.markdown(
        f"- The questionnaire has **one** question about activity: *on how many days a week do you "
        f"exercise?* The Watch answers that same question; it does not add new questions. The "
        f"estimate itself only uses whether you exercise on at least one day a week.\n"
        f"- A day counts as **worn** if the Watch recorded at least {activity.MIN_STEPS_WORN:,} "
        f"steps. Days below that are skipped, so a day you forgot the Watch isn't counted as a "
        f"day without exercise. That's the only thing steps are used for.\n"
        f"- A worn day counts as an **exercise day** if it has {activity.ACTIVE_DAY_MINUTES} or "
        f"more exercise minutes (the green Exercise ring).\n"
        f"- Once you have **{activity.REQUIRED_DAYS} worn days** in the last "
        f"{activity.RECENT_WINDOW_DAYS} days, the app counts the exercise days in your most "
        f"recent {activity.REQUIRED_DAYS} and uses that instead of your questionnaire answer. "
        f"Until then, your questionnaire answer is used.\n"
        f"- The Watch only counts exercise while it is worn, and Apple only counts minutes at a "
        f"brisk-walk pace or faster. If that misses exercise you do, choose your own answer on the "
        f"assessment page.")

# ---- 2. Manual file upload (the backup to the nightly Shortcut) ------------
# Shows the exact format we accept. Streamlit adds a copy button to code
# boxes automatically.
with st.expander("Expected file format"):
    st.code("date,steps,exercise_minutes\n2026-09-24,8432,35\n2026-09-25,10211,52", language="csv")

# Only these file types can be picked; the server also limits uploads to 5 MB
# (set in .streamlit/config.toml).
up = st.file_uploader("Exported activity file", type=["csv", "json", "txt"])
if up is not None:                                   # the user has chosen a file
    days, errors = activity.parse_export(up)         # activity.py reads and checks every row
    # Show at most 20 row problems, so a very bad file doesn't flood the page.
    for e in errors[:20]:
        st.warning(e)
    if len(errors) > 20:
        st.warning(f"…and {len(errors) - 20} more problems.")
    if days:
        # Mark each day as worn / not worn so the user can see it before saving.
        for d in days:
            d["valid_day"] = activity.validate_day(d)
        # Turn the list of days into a table with friendly column names.
        df = pd.DataFrame(days).rename(columns={"date": "Date", "steps": "Steps",
                                                "exercise_minutes": "Exercise minutes",
                                                "valid_day": "Watch worn?"})
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config={"Steps": st.column_config.NumberColumn(format="%d"),
                                    "Exercise minutes": st.column_config.NumberColumn(format="%d")})
        st.caption(f"{int(df['Watch worn?'].sum())} of {len(df)} days count as worn.")
        # Nothing is saved until the user presses the button: they review first.
        if st.button("Save these days", type="primary"):
            # storage.py saves the days. A date already stored is replaced, not duplicated.
            db_call(store.save_activity_days, days)
            st.success(f"Saved {len(days)} days.")
    elif not errors:
        st.warning("No days found in that file.")

def _local(ts) -> str:
    # Converts a database time (stored in UTC) into UAE time for display,
    # e.g. "Mon 16 Nov, 21:05".
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    return t.tz_convert(LOCAL_TZ).strftime("%a %d %b, %H:%M")


# Friendly words for the status codes written by submit_activity() in
# sql/phone_upload.sql.
RESULT_LABELS = {"ok": "Saved", "partial": "Partly saved", "empty": "No days sent",
                 "error": "Failed"}

# ---- 3. Automatic sync from the iPhone --------------------------------------
# phone_upload_config() (auth.py) returns None if the server isn't set up for
# phone uploads; then this whole section is skipped.
if auth.phone_upload_config() is not None:
    link = db_call(store.get_phone_link)   # does this user have a link code?
    if not link:
        # No code yet: point the user to the Account & sharing page, where
        # the code is created (that page belongs to Shreya; the feature is ours).
        st.caption("Tip: connect your iPhone on the Account & sharing page to upload "
                   "automatically every day.")
    else:
        st.divider()
        st.subheader("Automatic sync from your iPhone")
        # The 30 most recent rows of the upload log, newest first.
        # One row = one run of the Shortcut (NOT one day), which is why the
        # history below can say "last 15" while each run carries 14 days.
        uploads = db_call(store.get_phone_uploads, 30)
        now = dt.datetime.now(dt.timezone.utc)
        # activity.sync_health() decides the message and its colour.
        level, message = activity.sync_health(uploads, now, now.astimezone(LOCAL_ZONE).date())
        if uploads:
            last = uploads[0]
            newest = f"{last['last_day']:%a %d %b}" if last["last_day"] else "none"
            st.markdown(f"**Last synced:** {local_time(last['received_at'], '%a %d %b, %H:%M')}  \n"
                        f"**Days received:** {last['rows_saved']} "
                        f"({last['days_worn']} with the Watch worn) · **Newest day:** {newest}")
        # Pick the box colour from the level: green, yellow, red or blue.
        {"ok": st.success, "warning": st.warning, "error": st.error,
         "none": st.info}[level](message)
        if not uploads and link["last_used_at"]:
            # Older accounts used the Shortcut before the upload log existed.
            st.caption(f"Last upload before the history was switched on: "
                       f"{local_time(link['last_used_at'])}.")
        if uploads:
            with st.expander(f"Upload history (last {len(uploads)})"):
                # One table row per upload run.
                hist = pd.DataFrame([{
                    "Received (UAE time)": _local(u["received_at"]),
                    "Result": RESULT_LABELS.get(u["status"], u["status"]),
                    "Note": u["message"] or "",
                    "Days saved": u["rows_saved"],
                    "Worn days": u["days_worn"],
                    "Days covered": (f"{u['first_day']:%d %b} – {u['last_day']:%d %b}"
                                     if u["first_day"] else "–"),
                } for u in uploads])
                st.dataframe(hist, hide_index=True, width="stretch")
                st.caption("Each run of the Shortcut sends the last 14 days, so one missed "
                           "night is filled in by the next successful upload.")

# ---- 4. What the Watch says right now ---------------------------------------
# This repeats, live, what the assessment page will use when the user next
# presses "Update my assessment". Nothing here is saved.
st.divider()
st.subheader("What your Watch says right now")
stored = db_call(store.get_activity_days)                   # every saved day for this user
valid = [d for d in stored if activity.validate_day(d)]     # keep worn, recent days only
profile = db_call(store.get_profile) or {}                  # the saved questionnaire
typed = profile.get("usual_activity_level")                 # the typed exercise answer (0-3)
if len(valid) < activity.REQUIRED_DAYS:
    # Fewer than 7 worn days: the typed answer is still used.
    st.info(f"Still collecting data: {len(valid)} of {activity.REQUIRED_DAYS} worn days so far. "
            "Until then, your questionnaire answer is used.")
else:
    # Same rule as the assessment page, so both pages always agree.
    level, _, n = activity.resolve_activity_level(valid, typed if typed is not None else 0)
    last7 = sorted(valid, key=lambda d: d["date"])[-activity.REQUIRED_DAYS:]
    active = sum(1 for d in last7 if d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES)
    # schema.OPTIONS['faf'][level] turns the number 0-3 into words such as
    # "1 to 2 days a week".
    st.success(f"In your last {n} worn days you exercised on {active} days, which matches "
               f"\"**{schema.OPTIONS['faf'][level]}**\". This will be used in your next "
               "assessment (you can still change it on the Assessment page).")

# ---- 5. The recorded days table ---------------------------------------------
# Full transparency: the user can see every day, whether it counted as worn,
# whether it counted as exercise, and which 7 days the result uses.
st.divider()
st.subheader("Your recorded days")
# Days from the last 28 days, newest first.
recent_days = sorted((d for d in stored
                      if 0 <= (dt.date.today() - d["date"]).days < activity.RECENT_WINDOW_DAYS),
                     key=lambda d: d["date"], reverse=True)
future_days = sum(1 for d in stored if d["date"] > dt.date.today())   # wrong-clock dates
if not recent_days:
    st.info(f"No days recorded in the last {activity.RECENT_WINDOW_DAYS} days yet.")
else:
    # The set of dates the result uses = the 7 most recent worn days
    # (empty if there aren't 7 yet).
    used = ({d["date"] for d in sorted(valid, key=lambda d: d["date"])[-activity.REQUIRED_DAYS:]}
            if len(valid) >= activity.REQUIRED_DAYS else set())
    rows = []
    for d in recent_days:
        worn = activity.validate_day(d)
        mins = d["exercise_minutes"]
        rows.append({
            "Date": f"{d['date']:%a %d %b}",
            "Steps": d["steps"],
            "Exercise minutes": mins,
            "Watch worn?": "Yes" if worn else "No",
            # "–" for unworn days: we don't judge exercise on a day the Watch wasn't worn.
            "Exercise day?": ("Yes" if mins is not None and mins >= activity.ACTIVE_DAY_MINUTES
                              else "No") if worn else "–",
            "Used for your result?": "Yes" if d["date"] in used else "",
        })
    # Streamlit adds search, download and full-screen buttons to every table
    # automatically; we didn't build those.
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Steps": st.column_config.NumberColumn(format="%d"),
                                "Exercise minutes": st.column_config.NumberColumn(format="%d")})
    st.caption(f"Last {activity.RECENT_WINDOW_DAYS} days, newest first. Worn = at least "
               f"{activity.MIN_STEPS_WORN:,} steps; exercise day = at least "
               f"{activity.ACTIVE_DAY_MINUTES} exercise minutes. \"Used for your result\" marks the "
               f"{activity.REQUIRED_DAYS} most recent worn days the app counts. A day sent again "
               "in a later upload replaces the earlier value.")
if future_days:
    # Future-dated days are saved but ignored until that date arrives.
    st.warning(f"{future_days} saved day{'s are' if future_days != 1 else ' is'} dated in the future "
               "and won't be used until that date. Check the dates in your file.")
