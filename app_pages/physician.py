"""app_pages/physician.py — results of patients who chose to share with you.

Access = allowlisted, Google-verified physician email AND an active share from
the patient. Patient ids come only from PhysicianStore.list_patients(), never
from the URL.
"""
import pandas as pd
import streamlit as st

import auth
from ui import (chance_of_obesity, db_call, group_name, groups_explainer, local_time, prob_chart,
                render_factors, result_card, summary_points, trend_chart)

if not auth.is_physician():
    st.error("This page is only for registered physicians.")
    st.stop()

pstore = auth.get_physician_store()
st.title("🩺 My patients")
st.caption("Estimates from a screening model trained on survey data (macro-F1 0.80 on the "
           "held-out test set, 0.45 on real, non-synthetic participants). Not a diagnosis; use "
           "alongside clinical judgement.")

patients = db_call(pstore.list_patients)
if not patients:
    st.info("No patients have shared their results with you yet. Patients add your email "
            f"(**{pstore.email}**) on their Account & sharing page.")
    st.stop()

labels = {p["patient_user_id"]: f"{p['patient_label']} (shared {p['created_at']:%d %b %Y})"
          for p in patients}
pid = st.selectbox("Patient", list(labels), format_func=labels.get)

try:
    hist = db_call(pstore.get_patient_history, pid)
    reviews = db_call(pstore.get_patient_reviews, pid)
except PermissionError:
    st.error("This patient no longer shares their results with you.")
    st.stop()

if not hist:
    st.info("This patient hasn't saved an assessment yet.")
    st.stop()

latest = hist[-1]
pc = latest["predicted_class"]
probs = latest["probabilities"]
result_card(pc, lead="The patient's habits most resemble", who="Patient's habits",
            note="This describes the patient's habits, not their current weight.")
summary_points(latest, whose="the patient's")
st.caption(f"Saved {local_time(latest['timestamp'])} · model version {latest['model_version']}")
render_factors(latest.get("top_factors") or [], pc, whose="the patient's")
st.markdown("#### How likely each group is")
prob_chart(probs, highlight=pc)
groups_explainer()

if len({pd.Timestamp(h["timestamp"]).date() for h in hist}) > 1:
    df = pd.DataFrame([{"When": pd.Timestamp(h["timestamp"]),
                        "Chance": chance_of_obesity(h["probabilities"]),
                        "Result": group_name(h["predicted_class"])} for h in hist])
    st.markdown("#### Chance of obesity over time")
    trend_chart(df)

st.divider()
st.subheader("Review the latest assessment")
for r in reviews.get(latest["id"], []):
    st.write(f"Reviewed {pd.Timestamp(r['reviewed_at']):%d %b %Y} by {r['physician_email']}:")
    st.info(r["note"])
with st.form("review", clear_on_submit=True):
    note = st.text_area("Feedback for the patient (optional, up to 500 characters)", max_chars=500)
    if st.form_submit_button("Mark as reviewed", type="primary"):
        try:
            db_call(pstore.add_review, pid, latest["id"], note)
            st.success("Review saved. The patient will see it on their History page.")
            st.rerun()
        except (PermissionError, ValueError) as e:
            st.error(str(e))
