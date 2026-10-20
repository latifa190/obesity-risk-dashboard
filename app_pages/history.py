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
        use_container_width=True)
st.dataframe(df.sort_values("When", ascending=False).style.format(
    {"P(any obesity category)": "{:.0%}", "When": lambda t: t.strftime("%d %b %Y %H:%M")}),
    hide_index=True, use_container_width=True)
