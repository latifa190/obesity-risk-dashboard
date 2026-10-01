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
store = auth.get_store()
db_call(store.ensure_user)

with st.sidebar:
    st.write(f"Signed in as **{auth.display_name()}**")
    if auth.dev_auth_enabled():
        st.caption("⚠️ developer login")
    if st.button("Log out"):
        auth.logout()

nav = st.navigation({
    "": [st.Page("pages/home.py", title="Home", icon="🏠", default=True)],
    "Your answers": [st.Page("pages/profile.py", title="Profile", icon="📝"),
                     st.Page("pages/activity.py", title="Apple Watch activity", icon="⌚")],
    "Results": [st.Page("pages/assessment.py", title="Assessment & what-if", icon="📊"),
                st.Page("pages/history.py", title="History", icon="🗂️"),
                st.Page("pages/uae_context.py", title="UAE context", icon="🇦🇪")],
    "Account": [st.Page("pages/account.py", title="Account & data", icon="⚙️")],
})
nav.run()
