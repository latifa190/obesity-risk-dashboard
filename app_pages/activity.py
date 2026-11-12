import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import activity
import auth
import schema
from ui import LOCAL_TZ, db_call, local_time

LOCAL_ZONE = ZoneInfo(LOCAL_TZ)
store = auth.get_store()
st.title("Apple Watch activity")
st.write("Your Apple Watch can answer the questionnaire's exercise question for you, using what it "
         "actually measured instead of a guess.")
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

with st.expander("Expected file format"):
    st.code("date,steps,exercise_minutes\n2026-09-24,8432,35\n2026-09-25,10211,52", language="csv")

up = st.file_uploader("Exported activity file", type=["csv", "json", "txt"])
if up is not None:
    days, errors = activity.parse_export(up)
    for e in errors[:20]:
        st.warning(e)
    if len(errors) > 20:
        st.warning(f"…and {len(errors) - 20} more problems.")
    if days:
        for d in days:
            d["valid_day"] = activity.validate_day(d)
        df = pd.DataFrame(days).rename(columns={"date": "Date", "steps": "Steps",
                                                "exercise_minutes": "Exercise minutes",
                                                "valid_day": "Watch worn?"})
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config={"Steps": st.column_config.NumberColumn(format="%d"),
                                    "Exercise minutes": st.column_config.NumberColumn(format="%d")})
        st.caption(f"{int(df['Watch worn?'].sum())} of {len(df)} days count as worn.")
        if st.button("Save these days", type="primary"):
            db_call(store.save_activity_days, days)
            st.success(f"Saved {len(days)} days.")
    elif not errors:
        st.warning("No days found in that file.")

def _local(ts) -> str:
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    return t.tz_convert(LOCAL_TZ).strftime("%a %d %b, %H:%M")


RESULT_LABELS = {"ok": "Saved", "partial": "Partly saved", "empty": "No days sent",
                 "error": "Failed"}

if auth.phone_upload_config() is not None:
    link = db_call(store.get_phone_link)
    if not link:
        st.caption("Tip: connect your iPhone on the Account & sharing page to upload "
                   "automatically every day.")
    else:
        st.divider()
        st.subheader("Automatic sync from your iPhone")
        uploads = db_call(store.get_phone_uploads, 30)
        now = dt.datetime.now(dt.timezone.utc)
        level, message = activity.sync_health(uploads, now, now.astimezone(LOCAL_ZONE).date())
        if uploads:
            last = uploads[0]
            newest = f"{last['last_day']:%a %d %b}" if last["last_day"] else "none"
            st.markdown(f"**Last synced:** {local_time(last['received_at'], '%a %d %b, %H:%M')}  \n"
                        f"**Days received:** {last['rows_saved']} "
                        f"({last['days_worn']} with the Watch worn) · **Newest day:** {newest}")
        {"ok": st.success, "warning": st.warning, "error": st.error,
         "none": st.info}[level](message)
        if not uploads and link["last_used_at"]:
            st.caption(f"Last upload before the history was switched on: "
                       f"{local_time(link['last_used_at'])}.")
        if uploads:
            with st.expander(f"Upload history (last {len(uploads)})"):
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

st.divider()
st.subheader("What your Watch says right now")
stored = db_call(store.get_activity_days)
valid = [d for d in stored if activity.validate_day(d)]
profile = db_call(store.get_profile) or {}
typed = profile.get("usual_activity_level")
if len(valid) < activity.REQUIRED_DAYS:
    st.info(f"Still collecting data: {len(valid)} of {activity.REQUIRED_DAYS} worn days so far. "
            "Until then, your questionnaire answer is used.")
else:
    level, _, n = activity.resolve_activity_level(valid, typed if typed is not None else 0)
    last7 = sorted(valid, key=lambda d: d["date"])[-activity.REQUIRED_DAYS:]
    active = sum(1 for d in last7 if d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES)
    st.success(f"In your last {n} worn days you exercised on {active} days, which matches "
               f"\"**{schema.OPTIONS['faf'][level]}**\". This will be used in your next "
               "assessment (you can still change it on the Assessment page).")

st.divider()
st.subheader("Your recorded days")
recent_days = sorted((d for d in stored
                      if 0 <= (dt.date.today() - d["date"]).days < activity.RECENT_WINDOW_DAYS),
                     key=lambda d: d["date"], reverse=True)
future_days = sum(1 for d in stored if d["date"] > dt.date.today())
if not recent_days:
    st.info(f"No days recorded in the last {activity.RECENT_WINDOW_DAYS} days yet.")
else:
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
            "Exercise day?": ("Yes" if mins is not None and mins >= activity.ACTIVE_DAY_MINUTES
                              else "No") if worn else "–",
            "Used for your result?": "Yes" if d["date"] in used else "",
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Steps": st.column_config.NumberColumn(format="%d"),
                                "Exercise minutes": st.column_config.NumberColumn(format="%d")})
    st.caption(f"Last {activity.RECENT_WINDOW_DAYS} days, newest first. Worn = at least "
               f"{activity.MIN_STEPS_WORN:,} steps; exercise day = at least "
               f"{activity.ACTIVE_DAY_MINUTES} exercise minutes. \"Used for your result\" marks the "
               f"{activity.REQUIRED_DAYS} most recent worn days the app counts. A day sent again "
               "in a later upload replaces the earlier value.")
if future_days:
    st.warning(f"{future_days} saved day{'s are' if future_days != 1 else ' is'} dated in the future "
               "and won't be used until that date. Check the dates in your file.")
