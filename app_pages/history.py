import pandas as pd
import streamlit as st

import auth
from ui import chance_of_obesity, db_call, group_name, local_time, trend_chart

store = auth.get_store()
st.title("Your history")
hist = db_call(store.get_history)
if not hist:
    st.info("No assessments yet. Your saved results will appear here.")
    st.stop()


def source(h):
    return "Apple Watch" if h["activity_source"] == "watch" else "Questionnaire"


rows = [{"When": pd.Timestamp(h["timestamp"]),
         "Result": group_name(h["predicted_class"]),
         "Chance": chance_of_obesity(h["probabilities"]),
         "How clear": h["confidence_label"],
         "Activity from": source(h),
         "Model": h["model_version"]} for h in hist]
df = pd.DataFrame(rows)

st.markdown("#### Chance of obesity over time")
if df["When"].dt.date.nunique() > 1:
    st.caption("The model's chance that your answers belong to any of the three obesity levels. "
               "Lower is better.")
    trend_chart(df)
else:
    st.caption("This chart appears once you have saved results on at least two different days.")

st.markdown("#### All your saved results")
st.caption("Newest first. \"Clarity\" is how clearly your answers matched one group.")
table = pd.DataFrame([{
    "Date": local_time(h["timestamp"], "%d %b %Y, %H:%M").replace(" (UAE time)", ""),
    "Result": group_name(h["predicted_class"]),
    "Obesity chance": f"{chance_of_obesity(h['probabilities']):.0%}",
    "Clarity": h["confidence_label"],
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
