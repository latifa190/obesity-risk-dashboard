import streamlit as st

import activity
import auth
from assessment import missing_profile_fields
from ui import DISCLAIMER, db_call, render_result

store = auth.get_store()
st.title(f"Hi {auth.display_name().split(' ')[0]} 👋")

profile = db_call(store.get_profile)
latest = db_call(store.get_latest_assessment)   # Stage 12: no re-inference
days = db_call(store.get_activity_days)
valid = [d for d in days if activity.validate_day(d)]

missing = missing_profile_fields(profile)
c1, c2, c3 = st.columns(3)
c1.metric("Profile", "Complete" if not missing else f"{len(missing)} missing")
c2.metric("Valid watch days (last 4 weeks)", len(valid))
c3.metric("Assessments saved", len(db_call(store.get_history)))

if latest:
    render_result(latest, detailed=False)
    st.page_link("app_pages/assessment.py", label="Update assessment or try what-if →")
else:
    st.info("You don't have an assessment yet.")
    if missing:
        st.page_link("app_pages/profile.py", label="Start with your profile →")
    else:
        st.page_link("app_pages/assessment.py", label="Run your first assessment →")
st.caption(DISCLAIMER)