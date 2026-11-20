"""app_pages/history.py — every saved assessment over time, plus any physician notes.

Only results from the same model type are joined into one trend line (comparable_history in ui.py);
results from an earlier model version are listed in the table but never charted against current ones.
"""
import pandas as pd
import streamlit as st

import auth
from ui import chance_of_obesity, clarity_text, comparable_history, db_call, local_time, result_text, trend_chart

store = auth.get_store()
st.title("Your history")
hist = db_call(store.get_history)
if not hist:
    st.info("No assessments yet. Your saved results will appear here.")
    st.stop()


def source(h):
    return "Apple Watch" if h["activity_source"] == "watch" else "Questionnaire"


rows = [{"When": pd.Timestamp(h["timestamp"]),
         "Result": result_text(h),
         "Chance": chance_of_obesity(h["probabilities"]),
         "How clear": clarity_text(h),
         "Activity from": source(h),
         "Model": h["model_version"]} for h in hist]
df = pd.DataFrame(rows)

st.markdown("#### Your estimate over time")
same, is_binary = comparable_history(hist)
cdf = pd.DataFrame([{"When": pd.Timestamp(h["timestamp"]), "Result": result_text(h),
                     "Chance": chance_of_obesity(h["probabilities"])} for h in same])
if cdf["When"].dt.date.nunique() > 1:
    if is_binary:
        trend_chart(cdf, y_title="Estimated share with BMI ≥ 25", tip_title="Estimate")
        st.caption("Your questionnaire answers, including your age, stay as you saved them, so the estimate only "
                   "changes when your exercise answer changes. A flat line is normal. Your measured weight trend "
                   "is on the Weight & BMI page.")
    else:
        trend_chart(cdf)
    if len(same) < len(hist):
        st.caption("Results from earlier model versions are listed below but left off the chart: different "
                   "models can give the same person different estimates, so they are not joined in one line.")
else:
    st.caption("This chart appears once you have results from the current model on at least two different days. "
               "Results from earlier model versions are listed below but are not charted together.")

st.markdown("#### All your saved results")
st.caption("Newest first. \"Clarity\" applies to older seven-group results only (how clearly the answers matched one group).")
table = pd.DataFrame([{
    "Date": local_time(h["timestamp"], "%d %b %Y, %H:%M").replace(" (UAE time)", ""),
    "Result": result_text(h),
    "Model estimate": (f"{chance_of_obesity(h['probabilities']):.0%} with BMI ≥ 25" if "BMI_25_plus" in h["probabilities"]
                       else f"{chance_of_obesity(h['probabilities']):.0%} chance of obesity (older model)"),
    "Clarity": clarity_text(h),
    "Activity from": source(h)} for h in sorted(hist, key=lambda h: h["timestamp"], reverse=True)])
st.table(table.set_index("Date"))
st.caption("Times are UAE time.")

# ---- Physician notes -----------------------------------------------------------
reviews = db_call(store.get_reviews)
if reviews:
    st.markdown("#### Notes from your physician")
    st.caption("Feedback from physicians you shared your results with. "
               "The result itself comes from the model and is not a diagnosis.")
    for h in sorted(hist, key=lambda h: h["timestamp"], reverse=True):
        for r in reviews.get(h["id"], []):
            st.markdown(f"**{r['physician_email']}** reviewed your "
                        f"{pd.Timestamp(h['timestamp']):%d %b %Y} assessment on "
                        f"{pd.Timestamp(r['reviewed_at']):%d %b %Y}:")
            st.info(r["note"])
