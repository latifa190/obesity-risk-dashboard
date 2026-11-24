"""Weight & BMI: optional measured body status, tracked over time.

BMI is calculated here from the user's own height and weight and shown beside
the habit-based result. It is never passed to the risk model (bmi.py).
"""
# ---------------------------------------------------------------------------
# app_pages/weight.py — the "Weight & BMI" page
#
# WHAT THIS PAGE SHOWS (top to bottom):
#   1. An explanation of why BMI is kept separate from the assessment.
#   2. Two "gates": no questionnaire yet -> stop; under 20 -> stop.
#   3. "Start tracking" (first visit only): height, optional weight, consent tick.
#   4. "Where you are now": 3 cards (BMI, healthy weight range, trend) and a
#      trend message.
#   5. A chart: weigh-in dots, dashed trend line, green healthy band, and
#      (if there is Watch data) weekly exercise-day bars underneath.
#   6. "Add a weigh-in" and "Import past weigh-ins from a file".
#   7. The weigh-ins table, delete a weigh-in, change height, stop tracking.
#
# HOW STREAMLIT PAGES WORK: the whole file runs top to bottom on every visit
# or click. st.stop() ends the page early (nothing below it is drawn), and
# st.rerun() runs the page again straight away so new data appear.
#
# WHERE THE WORK REALLY HAPPENS:
#   - bmi.py        (Latifa)  every calculation and rule (BMI, categories, trend).
#   - activity.py   (Latifa)  the worn-day and exercise-day thresholds for the bars.
#   - storage.py    (Sara)    saving and reading height and weights, via `store`.
#   - ui.py         (Shreya)  colours, stat_card(), db_call().
#   Nothing on this page is ever sent to the model.
# ---------------------------------------------------------------------------
import datetime as dt
from zoneinfo import ZoneInfo     # UAE time zone, so "today" is the UAE date

import altair as alt              # draws the charts
import pandas as pd               # builds tables for the charts
import streamlit as st            # draws the page

import activity                   # Watch thresholds (Latifa)
import auth                       # the signed-in user's store (Sara)
import bmi                        # all BMI rules (Latifa)
from ui import GROUP_COLOR, GREY, INK, LOCAL_TZ, MUTED, db_call, stat_card   # shared look (Shreya)

store = auth.get_store()                              # this user's data only
today = dt.datetime.now(ZoneInfo(LOCAL_TZ)).date()    # today's date in the UAE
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

# ---- Gates: questionnaire done? adult? ---------------------------------------------
# The age comes from the questionnaire. Adult BMI categories only apply from 20.
profile = db_call(store.get_profile) or {}
if profile.get("age") is None:
    st.info("Please complete the questionnaire first: the BMI categories depend on your age.")
    st.page_link("app_pages/profile.py", label="Go to the questionnaire →")
    st.stop()                                        # nothing below is shown
if not bmi.is_adult(profile["age"]):
    st.info(f"BMI tracking is available from age {bmi.MIN_AGE}. For younger people, doctors use growth "
            "charts that depend on age and sex instead of the adult BMI categories, so this page is "
            "switched off for you.")
    st.stop()

bp = db_call(store.get_body_profile)    # the saved height + consent, or None if not started

# ---- Switch tracking on ------------------------------------------------------------
# First visit only: ask for height (required), weight (optional) and consent.
# The number boxes only accept numbers inside the allowed range, so letters or
# impossible values can't be typed. storage.py checks again before saving.
if not bp:
    st.subheader("Start tracking")
    with st.form("start"):              # a form sends everything only when the button is pressed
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
            # Saving the height creates the body_profiles row = the user's consent.
            # (sql/phone_upload.sql submit_weight() checks for this row too.)
            db_call(store.set_height, h)
            if w is not None:
                db_call(store.save_weights, [{"date": today, "weight_kg": w}], "manual")
            st.rerun()                  # reload the page, now showing the tracker
    st.stop()

weights = db_call(store.get_weights)    # all weigh-ins, oldest first
height = bp["height_cm"]
lo, hi = bmi.healthy_weight_range(height)   # healthy weight range in kg for this height

# ---- Where you are now -------------------------------------------------------------
st.subheader("Where you are now")
if not weights:
    st.info("Add your first weigh-in below to see your BMI.")
else:
    last = weights[-1]                                   # the most recent weigh-in
    b = bmi.bmi(last["weight_kg"], height)
    key, label = bmi.category(b)                         # e.g. ("over", "Overweight")
    color = GROUP_COLOR[bmi.COLOR_GROUP[key]]            # matching colour from ui.py
    t = bmi.trend(weights, today)                        # the trend rule (bmi.py)
    tone, sentence = bmi.trend_sentence(t, key)          # the message under the cards
    # Short text for the third card.
    trend_value = {"down": f"Down {abs(t['slope']):.1f} kg/week" if t["slope"] is not None else "",
                   "up": f"Up {abs(t['slope']):.1f} kg/week" if t["slope"] is not None else "",
                   "unclear": "No clear change yet", "not_enough": "Too early to tell"}[t["status"]]
    c1, c2, c3 = st.columns(3)                           # three cards side by side
    with c1:
        stat_card("Your BMI", f"{b:.1f} · {label}", f"From {last['weight_kg']:.1f} kg on {last['date']:%d %b %Y}",
                  color=color)
    with c2:
        stat_card("Healthy weight for your height", f"{lo:.0f}–{hi:.0f} kg",
                  f"BMI 18.5 to 24.9 at {height:.0f} cm")
    with c3:
        stat_card("Trend (last 8 weeks)", trend_value, f"{t['n']} weigh-ins over {t['span_days']} days")
    # The message box colour follows the tone: green, yellow or blue.
    {"good": st.success, "attention": st.warning, "neutral": st.info}[tone](sentence)
    if (today - last["date"]).days > bmi.STALE_DAYS:
        # No weigh-in for over 30 days: gently ask for a new one.
        st.caption(f"Your latest weigh-in is from {last['date']:%d %b %Y}. Add a new one to keep this current.")

    # ---- Chart: weight with healthy band and trend, exercise days underneath ---------
    st.markdown("#### Your weight over time")
    # Show the last 12 weeks (or everything, if all readings are older).
    start = max(weights[0]["date"], today - dt.timedelta(weeks=12))
    shown = [w for w in weights if w["date"] >= start]
    if not shown:  # all readings are older than 12 weeks
        start, shown = weights[0]["date"], weights
    x0, x1 = start - dt.timedelta(days=3), max(today, shown[-1]["date"]) + dt.timedelta(days=3)  # date axis with a little margin
    xs = alt.Scale(domain=[pd.Timestamp(x0).isoformat(), pd.Timestamp(x1).isoformat()])
    df = pd.DataFrame([{"Date": pd.Timestamp(w["date"]), "Weight": w["weight_kg"]} for w in shown])
    ys = [w["weight_kg"] for w in shown]
    # Show the green healthy band by default only if the weights are near it;
    # otherwise the chart would be squashed and changes hard to see.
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
    # Layer 1: the green healthy band.
    band = alt.Chart(pd.DataFrame([{"a": pd.Timestamp(x0), "b": pd.Timestamp(x1), "lo": lo, "hi": hi}])).mark_rect(
        color=GROUP_COLOR["Normal_Weight"], opacity=0.12).encode(
        x=alt.X("a:T", scale=xs), x2="b:T", y=alt.Y("lo:Q", scale=alt.Scale(domain=[ymin, ymax], nice=False)), y2="hi:Q")
    # Layer 2: the "Healthy range" label on the band.
    band_label = alt.Chart(pd.DataFrame([{"d": pd.Timestamp(x0), "v": hi, "t": "Healthy range"}])).mark_text(
        align="left", baseline="bottom", dx=4, dy=-3, fontSize=11, color=GROUP_COLOR["Normal_Weight"]).encode(
        x=alt.X("d:T", scale=xs), y=alt.Y("v:Q", scale=alt.Scale(domain=[ymin, ymax], nice=False)), text="t:N")
    # Layer 3: one dot per weigh-in (hover shows the date and weight).
    pts = alt.Chart(df).mark_point(filled=True, size=60, color=INK).encode(
        x=alt.X("Date:T", scale=xs, title=None, axis=alt.Axis(format="%d %b", labelColor=MUTED, grid=False)), y=y,
        tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), alt.Tooltip("Weight:Q", format=".1f", title="Weight (kg)")])
    layers = [band, band_label, pts] if with_band else [pts]
    if t["status"] != "not_enough":
        # Layer 4: the dashed trend line, drawn from the first to the last
        # weigh-in using the line trend() fitted. Colour: green if heading
        # towards healthy, orange-red if away, grey if neutral or unclear.
        a = t["x0"]; s_day = t["slope"] / 7
        tl = pd.DataFrame([{"Date": pd.Timestamp(d), "Weight": t["intercept"] + s_day * (d - a).days}
                           for d in (t["points"][0]["date"], t["points"][-1]["date"])])
        tcol = {"good": GROUP_COLOR["Normal_Weight"], "attention": GROUP_COLOR["Obesity_Type_I"]}.get(tone, MUTED)
        layers.append(alt.Chart(tl).mark_line(strokeWidth=2.5, color=tcol, strokeDash=[6, 4]).encode(
            x=alt.X("Date:T", scale=xs), y=y))
    top = alt.layer(*layers).properties(height=260, width="container")

    # exercise days per week from the Apple Watch data, on the same dates
    # (Only worn days count, using the same thresholds as activity.py.
    # Each day is grouped into its week, starting on Monday.)
    days = [d for d in db_call(store.get_activity_days) if x0 <= d["date"] <= x1]
    rows = []
    for d in days:
        if d["steps"] >= activity.MIN_STEPS_WORN:
            wk = d["date"] - dt.timedelta(days=d["date"].weekday())   # Monday of that week
            rows.append({"Week": pd.Timestamp(wk), "Exercise": int(d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES)})
    if rows:
        # Count exercise days and worn days per week.
        wk = pd.DataFrame(rows).groupby("Week").agg(ExerciseDays=("Exercise", "sum"), WornDays=("Exercise", "size")).reset_index()
        wk["Mid"] = wk["Week"] + pd.Timedelta(days=3)             # place each bar mid-week
        bars = alt.Chart(wk).mark_bar(size=14, color=GROUP_COLOR["Normal_Weight"], opacity=0.7, cornerRadiusEnd=3).encode(
            x=alt.X("Mid:T", scale=xs, title=None, axis=alt.Axis(format="%d %b", labelColor=MUTED, grid=False)),
            y=alt.Y("ExerciseDays:Q", title="Exercise days", scale=alt.Scale(domain=[0, 7]),
                    axis=alt.Axis(values=[0, 3, 7], labelColor=MUTED, titleColor=MUTED, titleFontWeight="normal",
                                  gridColor="#EDE6DA")),
            tooltip=[alt.Tooltip("Week:T", title="Week of", format="%d %b"),
                     alt.Tooltip("ExerciseDays:Q", title="Exercise days (30+ min)"),
                     alt.Tooltip("WornDays:Q", title="Days with Watch data")]).properties(height=90, width="container")
        # Weight chart on top, exercise bars below, sharing the same date axis.
        chart = alt.vconcat(top, bars, spacing=6).resolve_scale(x="shared").properties(autosize=alt.AutoSizeParams(type="fit-x", contains="padding"))
        st.altair_chart(chart.configure_view(strokeWidth=0), width="stretch")
        st.caption("Top: each weigh-in (dots), your trend once there is enough data (dashed) and, if switched "
                   "on, the healthy range for your height (green band). Bottom: days per week with 30+ exercise minutes, from "
                   "your Apple Watch. They are shown together so you can see your habits and your weight side "
                   "by side; they do not prove that one caused the other.")
    else:
        # No Watch data: show the weight chart alone.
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
    # The date picker can't go past today, so future dates are impossible here.
    d = c1.date_input("Date", value=today, max_value=today, format="DD/MM/YYYY")
    w = c2.number_input("Weight (kg)", min_value=bmi.WEIGHT_RANGE_KG[0], max_value=bmi.WEIGHT_RANGE_KG[1],
                        value=None, step=0.1, placeholder="For example 72.5")
    if st.form_submit_button("Save weigh-in", type="primary"):
        if w is None:
            st.error("Please enter your weight.")
        else:
            # storage.py replaces any weigh-in already saved for that date.
            db_call(store.save_weights, [{"date": d, "weight_kg": w}], "manual")
            st.rerun()

with st.expander("Import past weigh-ins from a file"):
    st.write("A CSV file with a **date** column and a **weight_kg** column, for example exported from the "
             "Health app or a smart scale. Weights in kilograms.")
    st.code("date,weight_kg\n2026-10-01,84.2\n2026-10-04,83.9", language="csv")
    up = st.file_uploader("Weight file", type=["csv", "txt"], key="weights_file")
    if up is not None:
        parsed, errors = bmi.parse_weights(up.read())   # bmi.py reads and checks every row
        for e in errors[:10]:                           # show at most 10 problems
            st.warning(e)
        # Future-dated rows are dropped here, with a warning.
        future = [r for r in parsed if r["date"] > today]
        parsed = [r for r in parsed if r["date"] <= today]
        if future:
            st.warning(f"{len(future)} row{'s are' if len(future) != 1 else ' is'} dated in the future and will be skipped.")
        if parsed:
            st.caption(f"{len(parsed)} weigh-ins from {parsed[0]['date']:%d %b %Y} to {parsed[-1]['date']:%d %b %Y}.")
            # Nothing is saved until the user presses the button.
            if st.button("Save these weigh-ins", type="primary"):
                n = db_call(store.save_weights, parsed, "file")
                st.success(f"Saved {n} weigh-ins.")
                st.rerun()

# ---- Your readings, height, stop tracking --------------------------------------------
if weights:
    st.divider()
    st.subheader("Your weigh-ins")
    # Where each weigh-in came from: typed here, imported file, or the iPhone
    # (submit_weight() in sql/phone_upload.sql).
    src = {"manual": "Entered here", "file": "Imported file", "iphone": "iPhone"}
    table = pd.DataFrame([{"Date": f"{w['date']:%a %d %b %Y}", "Weight (kg)": round(w["weight_kg"], 1),
                           "BMI": round(bmi.bmi(w["weight_kg"], height), 1), "Source": src.get(w["source"], w["source"])}
                          for w in reversed(weights)])     # newest first
    st.dataframe(table, hide_index=True, width="stretch", height=min(38 * (len(table) + 1) + 3, 360))
    with st.expander("Delete a weigh-in"):
        # Lets the user remove a mistaken reading (e.g. an outlier).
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
    # The delete button stays greyed out until the box is ticked.
    sure = st.checkbox("I understand this cannot be undone")
    if st.button("Stop tracking and delete my weight data", disabled=not sure):
        db_call(store.delete_body_data)      # removes height and all weigh-ins (storage.py)
        st.rerun()
st.caption("BMI here uses the adult categories (WHO): under 18.5 underweight, 18.5–24.9 healthy, 25–29.9 "
           "overweight, 30 and above obesity. It is a screening measure, not a diagnosis.")
