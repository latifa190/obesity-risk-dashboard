import streamlit as st

import activity
import auth
from assessment import missing_profile_fields
from ui import DISCLAIMER, body_status, db_call, render_result, stat_card

store = auth.get_store()
st.title(f"Hi {auth.display_name().split(' ')[0]} 👋")

profile = db_call(store.get_profile)
latest = db_call(store.get_latest_assessment)   # read from the database, not recalculated
days = db_call(store.get_activity_days)
valid = [d for d in days if activity.validate_day(d)]
n_saved = len(db_call(store.get_history))

missing = missing_profile_fields(profile)
c1, c2, c3 = st.columns(3)
with c1:
    stat_card("Questionnaire", "Complete" if not missing else f"{len(missing)} questions left")
with c2:
    stat_card("Apple Watch days (last 4 weeks)",
              f"{len(valid)} of {activity.REQUIRED_DAYS} needed" if len(valid) < activity.REQUIRED_DAYS
              else f"{len(valid)} days",
              "Optional. Without it, your questionnaire answer is used.")
with c3:
    stat_card("Assessments saved", str(n_saved))

if latest:
    render_result(latest, detailed=False, body=body_status(store, profile))
    st.page_link("app_pages/assessment.py", label="See the full result and try changing your habits →")
else:
    st.markdown("#### How it works")
    st.markdown("1. **Answer the questionnaire** about your usual habits (about 3 minutes).\n"
                "2. **Optional:** add your Apple Watch data, so your exercise is measured "
                "instead of estimated.\n"
                "3. **Get your assessment**: which weight group your habits are most similar to, "
                "and which answers mattered most.")
    if missing:
        st.page_link("app_pages/profile.py", label="Start the questionnaire →")
    else:
        st.page_link("app_pages/assessment.py", label="Get your first assessment →")
st.caption(DISCLAIMER)
