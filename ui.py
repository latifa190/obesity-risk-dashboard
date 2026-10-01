"""ui.py — small shared display helpers for the pages."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import schema
import storage

DISCLAIMER = ("This is an educational screening estimate from a model trained on survey "
              "data (UCI Obesity Levels). It is not a diagnosis. Talk to a healthcare "
              "professional about your health.")


def db_call(fn, *args, **kwargs):
    """Run a storage call; on failure tell the user to retry and stop the page.
    Writes are transactional, so nothing is partially saved."""
    try:
        return fn(*args, **kwargs)
    except storage.StorageError:
        st.error("We couldn't reach the database just now. Nothing was saved — "
                 "please try again in a moment.")
        st.stop()


def prob_chart(series: dict[str, dict[str, float]], height: int = 280):
    """series = {"Saved": {class: p}, "What-if": {...}} -> grouped bar chart."""
    rows = [{"Category": schema.CLASS_DISPLAY[c], "Order": i, "Result": name, "Probability": p}
            for name, probs in series.items()
            for i, (c, p) in enumerate((c, probs.get(c, 0)) for c in schema.CATEGORY_LABELS)]
    df = pd.DataFrame(rows)
    order = [schema.CLASS_DISPLAY[c] for c in schema.CATEGORY_LABELS]
    enc = dict(
        y=alt.Y("Category:N", sort=order, title=None),
        x=alt.X("Probability:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
        tooltip=["Result", "Category", alt.Tooltip("Probability:Q", format=".1%")],
    )
    if len(series) > 1:
        enc["color"] = alt.Color("Result:N", legend=alt.Legend(orient="bottom", title=None))
        enc["yOffset"] = "Result:N"
    st.altair_chart(alt.Chart(df).mark_bar().encode(**enc).properties(height=height),
                    use_container_width=True)


def render_result(result: dict, heading: str = "Your latest assessment") -> None:
    st.subheader(heading)
    pc = result["predicted_class"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Most likely category", schema.CLASS_DISPLAY[pc])
    c2.metric("Confidence", result.get("confidence_label") or result.get("confidence"))
    src = result.get("activity_source")
    if src:
        days = result.get("activity_days_used") or 0
        c3.metric("Activity source", "Apple Watch" if src == "watch" else "Typed",
                  f"{days} days" if src == "watch" else None, delta_color="off")
    prob_chart({"Probability": result["probabilities"]})
    render_factors(result.get("top_factors") or [], pc)
    ts = result.get("timestamp")
    if ts:
        st.caption(f"Saved {pd.Timestamp(ts).strftime('%d %b %Y, %H:%M')} UTC · "
                   f"model {result.get('model_version')}")


def render_factors(factors: list[dict], predicted_class: str) -> None:
    if not factors:
        return
    st.markdown(f"**What pushed the estimate towards *{schema.CLASS_DISPLAY[predicted_class]}***")
    for f in factors:
        arrow = "▲" if f["direction"] == "raises" else "▼"
        verb = "raised" if f["direction"] == "raises" else "lowered"
        st.markdown(f"{arrow} **{f['feature_name']}** — your answer *{f['answer']}* "
                    f"{verb} this by {f['magnitude'] * 100:.1f} percentage points")
    st.caption("Explanations come from SHAP values on the underlying random forest.")
