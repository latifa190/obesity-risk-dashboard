import altair as alt
import pandas as pd
import streamlit as st

import auth
import schema
from ui import db_call

store = auth.get_store()
st.title("History")
hist = db_call(store.get_history)
if not hist:
    st.info("No assessments yet.")
    st.stop()

OBESE = ["Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III"]
rows = [{"When": pd.Timestamp(h["timestamp"]),
         "Most likely category": schema.CLASS_DISPLAY[h["predicted_class"]],
         "Confidence": h["confidence_label"],
         "P(any obesity category)": sum(h["probabilities"][c] for c in OBESE),
         "Activity": ("Watch, %d days" % h["activity_days_used"]) if h["activity_source"] == "watch"
                     else "Typed",
         "Model": h["model_version"]} for h in hist]
df = pd.DataFrame(rows)

if len(df) > 1:
    st.altair_chart(
        alt.Chart(df).mark_line(point=True).encode(
            x=alt.X("When:T", title=None),
            y=alt.Y("P(any obesity category):Q", axis=alt.Axis(format="%"),
                    scale=alt.Scale(domain=[0, 1])),
            tooltip=["When:T", "Most likely category", "Confidence"]),
        width="stretch")
st.dataframe(df.sort_values("When", ascending=False).style.format(
    {"P(any obesity category)": "{:.0%}", "When": lambda t: t.strftime("%d %b %Y %H:%M")}),
    hide_index=True, width="stretch")

# ---- Physician notes -----------------------------------------------------------
reviews = db_call(store.get_reviews)
if reviews:
    st.subheader("Physician notes")
    st.caption("Feedback from physicians you shared your results with. "
               "The risk estimate itself is from the model, not a diagnosis.")
    for h in sorted(hist, key=lambda h: h["timestamp"], reverse=True):
        for r in reviews.get(h["id"], []):
            st.markdown(f"**{r['physician_email']}** reviewed your "
                        f"{pd.Timestamp(h['timestamp']):%d %b %Y} assessment on "
                        f"{pd.Timestamp(r['reviewed_at']):%d %b %Y}:")
            st.info(r["note"])
