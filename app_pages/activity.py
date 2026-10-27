import pandas as pd
import streamlit as st

import activity
import auth
import schema
from ui import db_call

store = auth.get_store()
st.title("Apple Watch activity")
st.write(
    f"Upload the file your iPhone Shortcut exported (CSV or JSON, one row per day with "
    f"date, steps and exercise minutes). A day counts as **worn** if it has at least "
    f"{activity.MIN_STEPS_WORN:,} steps, and as an **exercise day** if it has at least "
    f"{activity.ACTIVE_DAY_MINUTES} exercise minutes. You need {activity.REQUIRED_DAYS} "
    f"worn days from the last {activity.RECENT_WINDOW_DAYS} for the watch to be used.")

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
        df = pd.DataFrame(days)
        st.dataframe(df.rename(columns={"valid_day": "counts as worn"}),
                     hide_index=True, width="stretch")
        st.caption(f"{df['valid_day'].sum()} of {len(df)} days are valid.")
        if st.button("Save these days", type="primary"):
            db_call(store.save_activity_days, days)
            st.success(f"Saved {len(days)} days.")
    elif not errors:
        st.warning("No days found in that file.")

if auth.phone_upload_config() is not None:
    link = db_call(store.get_phone_link)
    if link and link["last_used_at"]:
        st.caption(f"Last automatic upload from your iPhone: "
                   f"{link['last_used_at']:%d %b %Y, %H:%M} UTC.")
    elif not link:
        st.caption("Tip: connect your iPhone on the Account & sharing page to upload "
                   "automatically every day.")

st.divider()
st.subheader("What the watch says right now")
stored = db_call(store.get_activity_days)
valid = [d for d in stored if activity.validate_day(d)]
profile = db_call(store.get_profile) or {}
typed = profile.get("usual_activity_level")
if len(valid) < activity.REQUIRED_DAYS:
    st.info(f"Still collecting data: {len(valid)} of {activity.REQUIRED_DAYS} valid days. "
            "Your typed answer will be used for now.")
else:
    level, _, n = activity.resolve_activity_level(valid, typed if typed is not None else 0)
    st.success(f"Suggested level from your last {n} worn days: "
               f"**{schema.OPTIONS['faf'][level]}**. You can confirm or change this on "
               "the Assessment page.")
