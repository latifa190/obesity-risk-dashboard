"""Weight & BMI: optional measured body status, tracked over time.

BMI is calculated here from the user's own height and weight and shown beside
the habit-based result. It is never passed to the risk model (bmi.py).
"""
import datetime as dt
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

import activity
import auth
import bmi
from ui import GROUP_COLOR, GREY, INK, LOCAL_TZ, MUTED, db_call, stat_card

store = auth.get_store()
today = dt.datetime.now(ZoneInfo(LOCAL_TZ)).date()
st.title("Weight & BMI")
st.write("This page shows where your **body** is now, measured from your height and weight, and how "
         "your weight changes over time. Your assessment is different: it estimates how common BMI ≥ 25 "
         "is among survey participants with a profile like yours. The two are kept on separate pages so "
         "a group estimate is never mistaken for your own measurement.")
with st.expander("Why is BMI shown separately from your assessment?"):
    st.markdown(
        "- **Your assessment never uses your height or weight.** It is based on your age, gender, family "
        "history and activity. Measured BMI is a fact about you; the assessment is an estimate about "
        "people like you.\n"
        "- **Your body takes time to catch up with new habits.** If you have just become more active, your "
        "weight may change slowly. The trend below shows that honestly, only when the change is clear.\n"
        "- **BMI is a simple, standard measure, with limits.** It does not tell muscle from fat, so "
        "if you are building muscle your weight may change slowly even while your health improves. "
        "It is not a diagnosis.\n"
        "- **It is optional.** Your height and weights are only stored if you switch tracking on, and "
        "you can delete them at any time.")

profile = db_call(store.get_profile) or {}
if profile.get("age") is None:
    st.info("Please complete the questionnaire first: the BMI categories depend on your age.")
    st.page_link("app_pages/profile.py", label="Go to the questionnaire →")
    st.stop()
if not bmi.is_adult(profile["age"]):
    st.info(f"BMI tracking is available from age {bmi.MIN_AGE}. For younger people, doctors use growth "
            "charts that depend on age and sex instead of the adult BMI categories, so this page is "
            "switched off for you.")
    st.stop()

bp = db_call(store.get_body_profile)

# ---- Switch tracking on ------------------------------------------------------------
if not bp:
    st.subheader("Start tracking")
    with st.form("start"):
        h = st.number_input("Your height (cm)", min_value=bmi.HEIGHT_RANGE_CM[0], max_value=bmi.HEIGHT_RANGE_CM[1],
                            value=None, step=0.5, placeholder="For example 170")
        w = st.number_input("Your weight today (kg, optional)", min_value=bmi.WEIGHT_RANGE_KG[0],
                            max_value=bmi.WEIGHT_RANGE_KG[1], value=None, step=0.1, placeholder="For example 72.5")
        ok = st.checkbox("I agree that my height and weight are stored with my account. I can delete them "
                         "at any time on this page or by deleting my account.")
        go = st.form_submit_button("Start tracking", type="primary")
    if go:
        if h is None or not ok:
            st.error("Please enter your height and tick the agreement to start.")
        else:
            db_call(store.set_height, h)
            if w is not None:
                db_call(store.save_weights, [{"date": today, "weight_kg": w}], "manual")
            st.rerun()
    st.stop()

weights = db_call(store.get_weights)
height = bp["height_cm"]
lo, hi = bmi.healthy_weight_range(height)

# ---- Where you are now -------------------------------------------------------------
st.subheader("Where you are now")
if not weights:
    st.info("Add your first weigh-in below to see your BMI.")
else:
    last = weights[-1]
    b = bmi.bmi(last["weight_kg"], height)
    key, label = bmi.category(b)
    color = GROUP_COLOR[bmi.COLOR_GROUP[key]]
    t = bmi.trend(weights, today)
    tone, sentence = bmi.trend_sentence(t, key)
    trend_value = {"down": f"Down {abs(t['slope']):.1f} kg/week" if t["slope"] is not None else "",
                   "up": f"Up {abs(t['slope']):.1f} kg/week" if t["slope"] is not None else "",
                   "unclear": "No clear change yet", "not_enough": "Too early to tell"}[t["status"]]
    c1, c2, c3 = st.columns(3)
    with c1:
        stat_card("Your BMI", f"{b:.1f} · {label}", f"From {last['weight_kg']:.1f} kg on {last['date']:%d %b %Y}",
                  color=color)
    with c2:
        stat_card("Healthy weight for your height", f"{lo:.0f}–{hi:.0f} kg",
                  f"BMI 18.5 to 24.9 at {height:.0f} cm")
    with c3:
        stat_card("Trend (last 8 weeks)", trend_value, f"{t['n']} weigh-ins over {t['span_days']} days")
    {"good": st.success, "attention": st.warning, "neutral": st.info}[tone](sentence)
    if (today - last["date"]).days > bmi.STALE_DAYS:
        st.caption(f"Your latest weigh-in is from {last['date']:%d %b %Y}. Add a new one to keep this current.")

    # ---- Chart: weight with healthy band and trend, exercise days underneath ---------
    st.markdown("#### Your weight over time")
    start = max(weights[0]["date"], today - dt.timedelta(weeks=12))
    shown = [w for w in weights if w["date"] >= start]
    if not shown:  # all readings are older than 12 weeks
        start, shown = weights[0]["date"], weights
    x0, x1 = start - dt.timedelta(days=3), max(today, shown[-1]["date"]) + dt.timedelta(days=3)
    xs = alt.Scale(domain=[pd.Timestamp(x0).isoformat(), pd.Timestamp(x1).isoformat()])
    df = pd.DataFrame([{"Date": pd.Timestamp(w["date"]), "Weight": w["weight_kg"]} for w in shown])
    ys = [w["weight_kg"] for w in shown]
    near = min(ys) <= hi + 8 and max(ys) >= lo - 8          # healthy band close enough to show by default
    with_band = st.toggle("Show the healthy range on the chart", value=near,
                          help="Off: the chart zooms in on your weigh-ins so changes are easy to see.")
    if with_band:
        ymin, ymax = min(min(ys), lo) - 2, max(max(ys), hi) + 2
    else:
        pad = max(1.5, (max(ys) - min(ys)) * 0.25)
        ymin, ymax = min(ys) - pad, max(ys) + pad
    y = alt.Y("Weight:Q", title="Weight (kg)", scale=alt.Scale(domain=[ymin, ymax], nice=False),
              axis=alt.Axis(labelColor=MUTED, titleColor=MUTED, titleFontWeight="normal", gridColor="#EDE6DA"))
    band = alt.Chart(pd.DataFrame([{"a": pd.Timestamp(x0), "b": pd.Timestamp(x1), "lo": lo, "hi": hi}])).mark_rect(
        color=GROUP_COLOR["Normal_Weight"], opacity=0.12).encode(
        x=alt.X("a:T", scale=xs), x2="b:T", y=alt.Y("lo:Q", scale=alt.Scale(domain=[ymin, ymax], nice=False)), y2="hi:Q")
    band_label = alt.Chart(pd.DataFrame([{"d": pd.Timestamp(x0), "v": hi, "t": "Healthy range"}])).mark_text(
        align="left", baseline="bottom", dx=4, dy=-3, fontSize=11, color=GROUP_COLOR["Normal_Weight"]).encode(
        x=alt.X("d:T", scale=xs), y=alt.Y("v:Q", scale=alt.Scale(domain=[ymin, ymax], nice=False)), text="t:N")
    pts = alt.Chart(df).mark_point(filled=True, size=60, color=INK).encode(
        x=alt.X("Date:T", scale=xs, title=None, axis=alt.Axis(format="%d %b", labelColor=MUTED, grid=False)), y=y,
        tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), alt.Tooltip("Weight:Q", format=".1f", title="Weight (kg)")])
    layers = [band, band_label, pts] if with_band else [pts]
    if t["status"] != "not_enough":
        a = t["x0"]; s_day = t["slope"] / 7
        tl = pd.DataFrame([{"Date": pd.Timestamp(d), "Weight": t["intercept"] + s_day * (d - a).days}
                           for d in (t["points"][0]["date"], t["points"][-1]["date"])])
        tcol = {"good": GROUP_COLOR["Normal_Weight"], "attention": GROUP_COLOR["Obesity_Type_I"]}.get(tone, MUTED)
        layers.append(alt.Chart(tl).mark_line(strokeWidth=2.5, color=tcol, strokeDash=[6, 4]).encode(
            x=alt.X("Date:T", scale=xs), y=y))
    top = alt.layer(*layers).properties(height=260, width="container")

    # exercise days per week from the Apple Watch data, on the same dates
    days = [d for d in db_call(store.get_activity_days) if x0 <= d["date"] <= x1]
    rows = []
    for d in days:
        if d["steps"] >= activity.MIN_STEPS_WORN:
            wk = d["date"] - dt.timedelta(days=d["date"].weekday())
            rows.append({"Week": pd.Timestamp(wk), "Exercise": int(d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES)})
    if rows:
        wk = pd.DataFrame(rows).groupby("Week").agg(ExerciseDays=("Exercise", "sum"), WornDays=("Exercise", "size")).reset_index()
        wk["Mid"] = wk["Week"] + pd.Timedelta(days=3)
        bars = alt.Chart(wk).mark_bar(size=14, color=GROUP_COLOR["Normal_Weight"], opacity=0.7, cornerRadiusEnd=3).encode(
            x=alt.X("Mid:T", scale=xs, title=None, axis=alt.Axis(format="%d %b", labelColor=MUTED, grid=False)),
            y=alt.Y("ExerciseDays:Q", title="Exercise days", scale=alt.Scale(domain=[0, 7]),
                    axis=alt.Axis(values=[0, 3, 7], labelColor=MUTED, titleColor=MUTED, titleFontWeight="normal",
                                  gridColor="#EDE6DA")),
            tooltip=[alt.Tooltip("Week:T", title="Week of", format="%d %b"),
                     alt.Tooltip("ExerciseDays:Q", title="Exercise days (30+ min)"),
                     alt.Tooltip("WornDays:Q", title="Days with Watch data")]).properties(height=90, width="container")
        chart = alt.vconcat(top, bars, spacing=6).resolve_scale(x="shared").properties(autosize=alt.AutoSizeParams(type="fit-x", contains="padding"))
        st.altair_chart(chart.configure_view(strokeWidth=0), width="stretch")
        st.caption("Top: each weigh-in (dots), your trend once there is enough data (dashed) and, if switched "
                   "on, the healthy range for your height (green band). Bottom: days per week with 30+ exercise minutes, from "
                   "your Apple Watch. They are shown together so you can see your habits and your weight side "
                   "by side; they do not prove that one caused the other.")
    else:
        st.altair_chart(top.configure_view(strokeWidth=0), width="stretch")
        st.caption("Dots: your weigh-ins. Dashed line: your trend, once there is enough data. Switch on "
                   "\"Show the healthy range\" to add the healthy range for your height (green band). Add Apple Watch data to see your exercise days here too.")

# ---- Add weigh-ins -------------------------------------------------------------------
st.divider()
st.subheader("Add a weigh-in")
st.caption("For the clearest picture, weigh yourself at least twice a week, at the same time of day "
           "(for example in the morning before eating). A date entered again replaces the earlier weight.")
with st.form("add", clear_on_submit=True):
    c1, c2 = st.columns(2)
    d = c1.date_input("Date", value=today, max_value=today, format="DD/MM/YYYY")
    w = c2.number_input("Weight (kg)", min_value=bmi.WEIGHT_RANGE_KG[0], max_value=bmi.WEIGHT_RANGE_KG[1],
                        value=None, step=0.1, placeholder="For example 72.5")
    if st.form_submit_button("Save weigh-in", type="primary"):
        if w is None:
            st.error("Please enter your weight.")
        else:
            db_call(store.save_weights, [{"date": d, "weight_kg": w}], "manual")
            st.rerun()

with st.expander("Import past weigh-ins from a file"):
    st.write("A CSV file with a **date** column and a **weight_kg** column, for example exported from the "
             "Health app or a smart scale. Weights in kilograms.")
    st.code("date,weight_kg\n2026-10-01,84.2\n2026-10-04,83.9", language="csv")
    up = st.file_uploader("Weight file", type=["csv", "txt"], key="weights_file")
    if up is not None:
        parsed, errors = bmi.parse_weights(up.read())
        for e in errors[:10]:
            st.warning(e)
        future = [r for r in parsed if r["date"] > today]
        parsed = [r for r in parsed if r["date"] <= today]
        if future:
            st.warning(f"{len(future)} row{'s are' if len(future) != 1 else ' is'} dated in the future and will be skipped.")
        if parsed:
            st.caption(f"{len(parsed)} weigh-ins from {parsed[0]['date']:%d %b %Y} to {parsed[-1]['date']:%d %b %Y}.")
            if st.button("Save these weigh-ins", type="primary"):
                n = db_call(store.save_weights, parsed, "file")
                st.success(f"Saved {n} weigh-ins.")
                st.rerun()

# ---- Your readings, height, stop tracking --------------------------------------------
if weights:
    st.divider()
    st.subheader("Your weigh-ins")
    src = {"manual": "Entered here", "file": "Imported file", "iphone": "iPhone"}
    table = pd.DataFrame([{"Date": f"{w['date']:%a %d %b %Y}", "Weight (kg)": round(w["weight_kg"], 1),
                           "BMI": round(bmi.bmi(w["weight_kg"], height), 1), "Source": src.get(w["source"], w["source"])}
                          for w in reversed(weights)])
    st.dataframe(table, hide_index=True, width="stretch", height=min(38 * (len(table) + 1) + 3, 360))
    with st.expander("Delete a weigh-in"):
        pick = st.selectbox("Weigh-in", [w["date"] for w in reversed(weights)],
                            format_func=lambda d: f"{d:%d %b %Y}")
        if st.button("Delete this weigh-in"):
            db_call(store.delete_weight, pick)
            st.rerun()

with st.expander("Change height or stop tracking"):
    nh = st.number_input("Height (cm)", min_value=bmi.HEIGHT_RANGE_CM[0], max_value=bmi.HEIGHT_RANGE_CM[1],
                         value=float(height), step=0.5)
    if st.button("Update height"):
        db_call(store.set_height, nh)
        st.rerun()
    st.markdown("**Stop tracking** deletes your height and all your weigh-ins. Your assessments are not affected.")
    sure = st.checkbox("I understand this cannot be undone")
    if st.button("Stop tracking and delete my weight data", disabled=not sure):
        db_call(store.delete_body_data)
        st.rerun()
st.caption("BMI here uses the adult categories (WHO): under 18.5 underweight, 18.5–24.9 healthy, 25–29.9 "
           "overweight, 30 and above obesity. It is a screening measure, not a diagnosis.")
