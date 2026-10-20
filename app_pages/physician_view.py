"""pages/physician_view.py — password-gated, read-only aggregate summary.

Demonstration of an authorized-reviewer view: population-level patterns,
not individual patient lookup. No per-user identifying data is shown.
"""
import pandas as pd
import streamlit as st

import auth
import schema
from ui import db_call

if not auth.is_logged_in():
    st.stop()

st.title("👩‍⚕️ Reviewer summary")

if not auth.is_reviewer_unlocked():
    st.caption("This page is restricted to authorized reviewers.")
    entered = st.text_input("Reviewer password", type="password")
    if st.button("Unlock"):
        if auth.unlock_reviewer(entered):
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.stop()

top_l, top_r = st.columns([5, 1])
with top_r:
    if st.button("Log out"):
        auth.lock_reviewer()
        st.rerun()

with top_l:
    st.caption(
        "A population-level, de-identified view for authorized reviewers — "
        "not for clinical decision-making. Shows aggregate patterns across "
        "all users, not individual records."
    )

reviewer_store = auth.get_reviewer_store()
summary = db_call(reviewer_store.get_all_assessments_summary)

if not summary or summary["total_assessments"] == 0:
    st.info("No assessments have been recorded yet.")
    st.stop()

c1, c2, c3 = st.columns(3)
c1.metric("Users with assessments", summary["total_users"])
c2.metric("Total assessments", summary["total_assessments"])
c3.metric("High-confidence results", f"{summary['avg_confidence_high_pct']:.0%}")

st.subheader("Predicted category distribution")
counts = summary["category_counts"]
df = pd.DataFrame(
    [{"Category": schema.CLASS_DISPLAY[c], "Count": counts.get(c, 0)}
     for c in schema.CATEGORY_LABELS]
)
st.bar_chart(df.set_index("Category"))

st.caption(
    "This view uses a shared password for demonstration purposes. A "
    "production system would use verified individual reviewer accounts "
    "instead of a single shared password."
)