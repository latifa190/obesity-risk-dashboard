"""app_pages/physician.py — results of patients who chose to share with you.

Access = allowlisted, Google-verified physician email AND an active share from
the patient. Patient ids come only from PhysicianStore.list_patients(), never
from the URL.
"""
import altair as alt
import pandas as pd
import streamlit as st

import auth
import schema
from ui import db_call, prob_chart, render_factors

if not auth.is_physician():
    st.error("This page is only for registered physicians.")
    st.stop()

pstore = auth.get_physician_store()
st.title("🩺 My patients")
st.caption("Model estimates from a screening tool trained on survey data (macro-F1 about 0.45 on "
           "real-world rows). Not a diagnosis; use alongside clinical judgement.")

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
c1, c2, c3 = st.columns([2, 1, 1])
c1.metric("Latest estimate", schema.CLASS_DISPLAY[pc])
c2.metric("Confidence", latest["confidence_label"])
c3.metric("Activity source", "Apple Watch" if latest["activity_source"] == "watch" else "Typed")
st.caption(f"Saved {pd.Timestamp(latest['timestamp']):%d %b %Y, %H:%M} UTC · "
           f"model {latest['model_version']}")
prob_chart({"Probability": latest["probabilities"]})
render_factors(latest.get("top_factors") or [], pc)

if len(hist) > 1:
    OBESE = ["Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III"]
    df = pd.DataFrame([{"When": pd.Timestamp(h["timestamp"]),
                        "P(any obesity category)": sum(h["probabilities"][c] for c in OBESE),
                        "Most likely category": schema.CLASS_DISPLAY[h["predicted_class"]]}
                       for h in hist])
    st.subheader("Trend")
    st.altair_chart(alt.Chart(df).mark_line(point=True).encode(
        x=alt.X("When:T", title=None),
        y=alt.Y("P(any obesity category):Q", axis=alt.Axis(format="%"),
                scale=alt.Scale(domain=[0, 1])),
        tooltip=["When:T", "Most likely category"]))

st.divider()
st.subheader("Review the latest assessment")
for r in reviews.get(latest["id"], []):
    st.write(f"Reviewed {pd.Timestamp(r['reviewed_at']):%d %b %Y} by {r['physician_email']}:")
    st.info(r["note"])
with st.form("review", clear_on_submit=True):
    note = st.text_area("Feedback for the patient (optional, max 500 characters)", max_chars=500)
    if st.form_submit_button("Mark reviewed", type="primary"):
        try:
            db_call(pstore.add_review, pid, latest["id"], note)
            st.success("Review saved. The patient will see it on their History page.")
            st.rerun()
        except (PermissionError, ValueError) as e:
            st.error(str(e))
