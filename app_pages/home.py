"""app_pages/home.py — the signed-in landing page.

Shows questionnaire/Watch/BMI status tiles and the latest assessment if one exists, or a short
"how it works" for a user who hasn't completed the questionnaire yet.
"""
import streamlit as st

import activity
import auth
from assessment import missing_profile_fields
from ui import DISCLAIMER, body_status, db_call, render_result, stat_card

store = auth.get_store()
st.title(f"Hi {auth.display_name().split(' ')[0]}")

profile = db_call(store.get_profile)
latest = db_call(store.get_latest_assessment)   # read from the database, not recalculated
days = db_call(store.get_activity_days)
valid = [d for d in days if activity.validate_day(d)]

missing = missing_profile_fields(profile)
c1, c2, c3 = st.columns(3)
with c1:
    stat_card("Questionnaire", "Complete" if not missing else f"{len(missing)} questions left")
with c2:
    stat_card("Apple Watch worn days (last 4 weeks)",
              f"{len(valid)} of {activity.REQUIRED_DAYS} needed" if len(valid) < activity.REQUIRED_DAYS
              else f"{len(valid)} days",
              "Optional. Without it, your questionnaire answer is used.")
with c3:
    # Measured BMI gets its own tile, separate from the model estimate below.
    body = body_status(store, profile)
    if body.get("state") == "ok":
        stat_card("Measured BMI", f"{body['bmi']:.1f}", f"{body['label']} · from your Weight & BMI page")
    elif body.get("state") == "minor":
        stat_card("Measured BMI", "Adults only", "BMI categories apply from age 20")
    else:
        stat_card("Measured BMI", "Not added", "Optional. Add height and weight on the Weight & BMI page.")

if latest:
    render_result(latest, detailed=False)
    st.page_link("app_pages/assessment.py", label="See the full result and try changing your activity →")
else:
    st.markdown("#### How it works")
    st.markdown("1. **Answer the questionnaire** about your usual habits (about 3 minutes).\n"
                "2. **Optional:** add your Apple Watch data, so your exercise is measured "
                "instead of estimated.\n"
                "3. **Get your assessment**: the estimated survey proportion with BMI ≥ 25, "
                "and which model inputs mattered most.")
    if missing:
        st.page_link("app_pages/profile.py", label="Start the questionnaire →")
    else:
        st.page_link("app_pages/assessment.py", label="Get your first assessment →")
st.caption(DISCLAIMER)
