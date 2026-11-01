import pandas as pd
import streamlit as st

import activity
import auth
import schema
from ui import db_call, local_time

store = auth.get_store()
st.title("Apple Watch activity")
st.write("Your Apple Watch can answer the questionnaire's exercise question for you, using what it "
         "actually measured instead of a guess.")
with st.expander("How your Watch data is used", expanded=True):
    st.markdown(
        f"- The model has **one** question about activity: *on how many days a week do you "
        f"exercise?* The Watch answers that same question; it does not add new questions.\n"
        f"- A day counts as **worn** if the Watch recorded at least {activity.MIN_STEPS_WORN:,} "
        f"steps. Days below that are skipped, so a day you forgot the Watch isn't counted as a "
        f"day without exercise. That's the only thing steps are used for.\n"
        f"- A worn day counts as an **exercise day** if it has {activity.ACTIVE_DAY_MINUTES} or "
        f"more exercise minutes (the green Exercise ring).\n"
        f"- Once you have **{activity.REQUIRED_DAYS} worn days** in the last "
        f"{activity.RECENT_WINDOW_DAYS} days, the app counts the exercise days in your most "
        f"recent {activity.REQUIRED_DAYS} and uses that instead of your questionnaire answer. "
        f"Until then, your questionnaire answer is used.")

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

if auth.phone_upload_config() is not None:
    link = db_call(store.get_phone_link)
    if link and link["last_used_at"]:
        st.caption(f"Last automatic upload from your iPhone: "
                   f"{local_time(link['last_used_at'])}.")
    elif not link:
        st.caption("Tip: connect your iPhone on the Account & sharing page to upload "
                   "automatically every day.")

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
