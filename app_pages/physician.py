"""app_pages/physician.py — results of patients who chose to share with you.

Access = allowlisted, Google-verified physician email AND an active share from
the patient. Patient ids come only from PhysicianStore.list_patients(), never
from the URL.
"""
import pandas as pd
import streamlit as st

import auth
from ui import (BASE_RATE_BMI25, FEW_DATA_AGE, in_ten, chance_of_obesity, comparable_history, estimate_range, range_text, result_text, db_call, group_name, groups_explainer, local_time, prob_chart,
                render_factors, result_card, summary_points, trend_chart)

if not auth.is_physician():
    st.error("This page is only for registered physicians.")
    st.stop()

pstore = auth.get_physician_store()
st.title("My patients")
st.caption("Research survey associations, not validated clinical predictions. Estimates come from a model trained "
           "on 334 adult survey respondents in Mexico, Peru and Colombia; it has not been tested on UAE residents.")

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
if "BMI_25_plus" in probs:
    p = probs["BMI_25_plus"]
    rng = range_text(estimate_range(latest))
    st.metric("Survey adults with a similar profile who have BMI ≥ 25", f"{in_ten(p)[0].upper() + in_ten(p)[1:]} ({p:.0%})")
    st.caption(f"{rng[0].upper() + rng[1:] + '. ' if rng else ''}Survey average: about "
               f"{round(BASE_RATE_BMI25 * 10)} in 10. Based on age, gender, family history and any regular exercise. "
               "Not measured BMI, not a future risk estimate, and not a diagnosis.")
    if (latest.get("profile_snapshot") or {}).get("age", 0) >= FEW_DATA_AGE:
        st.caption(f"Only 18 of the 334 survey adults were aged {FEW_DATA_AGE} or over, so for this patient's age "
                   "the estimate rests on very few people and on extending the age pattern beyond them.")
else:
    st.warning("This is the patient's most recent result, from an earlier seven-group model that is no longer used "
               "because it was not reliable for real people. A current estimate appears once the patient updates "
               "their assessment.")
    result_card(pc, lead="The patient's habits most resemble", who="Patient's habits",
                note="This describes the patient's habits, not their current weight.")
    summary_points(latest, whose="the patient's")
st.caption(f"Saved {local_time(latest['timestamp'])} · model version {latest['model_version']}")
render_factors(latest.get("top_factors") or [], pc, whose="the patient's")
st.markdown("#### Estimated proportions in the research data" if "BMI_25_plus" in probs else "#### How likely each group is")
prob_chart(probs, highlight=pc)
if "BMI_25_plus" not in probs:
    groups_explainer()

same, is_binary = comparable_history(hist)
if len({pd.Timestamp(h["timestamp"]).date() for h in same}) > 1:
    df = pd.DataFrame([{"When": pd.Timestamp(h["timestamp"]),
                        "Chance": chance_of_obesity(h["probabilities"]),
                        "Result": result_text(h)} for h in same])
    st.markdown("#### Estimate over time (current model version only)")
    if is_binary:
        trend_chart(df, y_title="Estimated share with BMI ≥ 25", tip_title="Estimate")
    else:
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
