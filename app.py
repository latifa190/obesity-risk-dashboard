"""
app.py — entry point for the hosted Streamlit app.

    streamlit run app.py
"""
import streamlit as st

import auth
import inference

st.set_page_config(page_title="Obesity Risk Dashboard", page_icon="🌴", layout="centered")

# Model is loaded once and cached. If it is missing/corrupt, show a maintenance
# message instead of crashing mid-session.
try:
    auth.get_model()
except inference.ModelLoadError:
    st.title("Down for maintenance")
    st.info("The risk model is temporarily unavailable. Please check back soon.")
    st.stop()

if not auth.is_logged_in():
    auth.login_screen()
    st.stop()

# Make sure this user has a row in `users` (created on first login).
from ui import db_call  # noqa: E402
store = db_call(auth.get_store)
db_call(store.ensure_user)

with st.sidebar:
    st.write(f"Signed in as **{auth.display_name()}**")
    if auth.dev_auth_enabled():
        st.caption("⚠️ developer login")
    if st.button("Log out"):
        auth.logout()

pages = {
    "": [st.Page("app_pages/home.py", title="Home", icon="🏠", default=True)],
    "Your answers": [st.Page("app_pages/profile.py", title="Questionnaire", icon="📝"),
                     st.Page("app_pages/activity.py", title="Apple Watch activity", icon="⌚"),
                     st.Page("app_pages/weight.py", title="Weight & BMI", icon="⚖️")],
    "Results": [st.Page("app_pages/assessment.py", title="My assessment", icon="📊"),
                st.Page("app_pages/history.py", title="History", icon="🗂️"),
                st.Page("app_pages/uae_context.py", title="Obesity in the UAE", icon="🇦🇪")],
    "Account": [st.Page("app_pages/account.py", title="Account & sharing", icon="⚙️")],
}
# Allowlisted physicians get a focused view: their patients + account only.
# (My patients still shows only patients who shared with this physician.)
if auth.is_physician():
    pages = {
        "Physician": [st.Page("app_pages/physician.py", title="My patients", icon="🩺", default=True)],
        "Account": [st.Page("app_pages/account.py", title="Account & sharing", icon="⚙️")],
    }
nav = st.navigation(pages)
nav.run()
