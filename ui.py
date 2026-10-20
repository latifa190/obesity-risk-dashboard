"""ui.py — small shared display helpers for the pages."""
from __future__ import annotations

import altair as alt
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import schema
import storage

DISCLAIMER = ("This is an educational screening estimate from a model trained on survey "
              "data (UCI Obesity Levels). It is not a diagnosis. Talk to a healthcare "
              "professional about your health.")

# Short labels for charts where space is tight; full names still used in
# metrics, headings and tooltips via schema.CLASS_DISPLAY.
_SHORT_CLASS = {
    "Insufficient_Weight": "Insufficient",
    "Normal_Weight": "Normal",
    "Overweight_Level_I": "Overweight I",
    "Overweight_Level_II": "Overweight II",
    "Obesity_Type_I": "Obesity I",
    "Obesity_Type_II": "Obesity II",
    "Obesity_Type_III": "Obesity III",
}

_GAUGE_POSITION = {
    "Insufficient_Weight": 15,
    "Normal_Weight": 25,
    "Overweight_Level_I": 45,
    "Overweight_Level_II": 58,
    "Obesity_Type_I": 72,
    "Obesity_Type_II": 85,
    "Obesity_Type_III": 95,
}

_GAUGE_COLOR = {
    "Insufficient_Weight": "#C98A2E",
    "Normal_Weight": "#2F6B4F",
    "Overweight_Level_I": "#C98A2E",
    "Overweight_Level_II": "#C98A2E",
    "Obesity_Type_I": "#B4442E",
    "Obesity_Type_II": "#B4442E",
    "Obesity_Type_III": "#8C2E1E",
}


def db_call(fn, *args, **kwargs):
    """Run a storage call; on failure tell the user to retry and stop the page.
    Writes are transactional, so nothing is partially saved."""
    try:
        return fn(*args, **kwargs)
    except storage.StorageError:
        st.error("We couldn't reach the database just now. Nothing was saved — "
                 "please try again in a moment.")
        st.stop()


def risk_gauge(predicted_class: str, height: int = 200):
    """A radial gauge showing where the predicted category sits, colored by
    risk tier using the app's palette. A visual headline for the result —
    the probability bar chart below it still carries the actual numbers."""
    position = _GAUGE_POSITION.get(predicted_class, 50)
    color = _GAUGE_COLOR.get(predicted_class, "#2F6B4F")

    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=position,
        number={"suffix": "", "font": {"size": 1}},
        gauge={
            "axis": {"range": [0, 100], "visible": False},
            "bar": {"color": color, "thickness": 0.35},
            "bgcolor": "#EFE8DC",
            "borderwidth": 0,
            "steps": [
                {"range": [0, 30], "color": "#E3EFE7"},
                {"range": [30, 65], "color": "#F5E9D6"},
                {"range": [65, 100], "color": "#F3DEDA"},
            ],
        },
    ))
    fig.update_layout(
        height=height,
        margin=dict(l=40, r=40, t=10, b=40),
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": "#1F2A2E"},
    )
    st.plotly_chart(fig, use_container_width=True)
    st.markdown(
        f"<p style='text-align:center; color:{color}; font-weight:600; margin-top:-20px;'>"
        f"{schema.CLASS_DISPLAY[predicted_class]}</p>",
        unsafe_allow_html=True,
    )


def prob_chart(series: dict[str, dict[str, float]], height: int = 280):
    """series = {"Saved": {class: p}, "What-if": {...}} -> grouped bar chart."""
    rows = [{"Category": _SHORT_CLASS[c], "FullCategory": schema.CLASS_DISPLAY[c],
             "Order": i, "Result": name, "Probability": p}
            for name, probs in series.items()
            for i, (c, p) in enumerate((c, probs.get(c, 0)) for c in schema.CATEGORY_LABELS)]
    df = pd.DataFrame(rows)
    order = [_SHORT_CLASS[c] for c in schema.CATEGORY_LABELS]
    enc = dict(
        y=alt.Y("Category:N", sort=order, title=None),
        x=alt.X("Probability:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
        tooltip=["Result", "FullCategory", alt.Tooltip("Probability:Q", format=".1%")],
    )
    if len(series) > 1:
        enc["color"] = alt.Color("Result:N", legend=alt.Legend(orient="bottom", title=None))
        enc["yOffset"] = "Result:N"
    st.altair_chart(alt.Chart(df).mark_bar().encode(**enc).properties(height=height),
                    use_container_width=True)


def render_result(result: dict, heading: str = "Your latest assessment",
                  detailed: bool = True) -> None:
    """detailed=False shows just the headline (metrics + gauge) — used on
    Home for a quick glance. detailed=True adds the full probability
    breakdown and SHAP explanation — used on the Assessment page."""
    st.subheader(heading)
    pc = result["predicted_class"]

    cat_col, conf_col, src_col = st.columns([2, 1, 1])
    with cat_col:
        st.caption("Most likely category")
        st.markdown(f"<p style='font-size:1.75rem; font-weight:700; margin-top:-8px;'>"
                f"{schema.CLASS_DISPLAY[pc]}</p>", unsafe_allow_html=True)
    conf_col.metric("Confidence", result.get("confidence_label") or result.get("confidence"))
    src = result.get("activity_source")
    if src:
        days = result.get("activity_days_used") or 0
        src_col.metric("Activity source", "Apple Watch" if src == "watch" else "Typed",
                  f"{days} days" if src == "watch" else None, delta_color="off")

    risk_gauge(pc)

    if not detailed:
        ts = result.get("timestamp")
        if ts:
            st.caption(f"Saved {pd.Timestamp(ts).strftime('%d %b %Y, %H:%M')} UTC")
        return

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
    st.caption("Red bars pushed the result higher; green bars pushed it lower. "
               "Longer bars had a bigger effect.")

    rows = [{
        "Feature": f"{f['feature_name']} ({f['answer']})",
        "Impact": f["magnitude"] if f["direction"] == "raises" else -f["magnitude"],
        "AbsImpact": f["magnitude"],
        "Direction": "Raises" if f["direction"] == "raises" else "Lowers",
    } for f in factors]
    df = pd.DataFrame(rows).sort_values("AbsImpact", ascending=False)

    chart = alt.Chart(df).mark_bar().encode(
        y=alt.Y("Feature:N", sort=list(df["Feature"]), title=None),
        x=alt.X("Impact:Q", axis=alt.Axis(format="+.1%"), title="Effect on prediction"),
        color=alt.Color(
            "Direction:N",
            scale=alt.Scale(domain=["Raises", "Lowers"], range=["#B4442E", "#2F6B4F"]),
            legend=alt.Legend(orient="bottom", title=None),
        ),
        tooltip=["Feature", alt.Tooltip("Impact:Q", format="+.1%"), "Direction"],
    ).properties(height=220)
    st.altair_chart(chart, use_container_width=True)

    with st.expander("See exact percentage-point values"):
        for f in factors:
            arrow = "▲" if f["direction"] == "raises" else "▼"
            verb = "raised" if f["direction"] == "raises" else "lowered"
            st.markdown(f"{arrow} **{f['feature_name']}** — your answer *{f['answer']}* "
                        f"{verb} this by {f['magnitude'] * 100:.1f} percentage points")

    st.caption("Explanations come from SHAP values on the underlying random forest.")