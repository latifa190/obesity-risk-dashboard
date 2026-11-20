"""ui.py — shared display helpers for the pages.

Written for people with no health or data background: plain words, short
sentences, every number explained, and nothing that can be cut off on a phone
(long text is drawn as wrapping HTML, never squeezed into st.metric).

One colour system everywhere: each weight group has ONE colour (GROUP_COLOR),
used for its bar, its result card and the answers that pushed toward it.
Grey means "other" or "before".
"""
from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st

import schema
import storage

# ---- Colours (match .streamlit/config.toml) ---------------------------------
PRIMARY = "#2F6B4F"      # date-palm green: buttons, links, healthy weight
INK = "#1F2A2E"
MUTED = "#6B7478"
GREY = "#C9C2B6"
CARD_BG = "#FFFFFF"

GROUP_COLOR = {
    "Insufficient_Weight": "#C98A2E",   # amber: below healthy
    "Normal_Weight": "#2F6B4F",         # green: healthy
    "Overweight_Level_I": "#D9A13B",    # light amber
    "Overweight_Level_II": "#C77A2A",   # dark amber
    "Obesity_Type_I": "#C0573D",        # light red
    "Obesity_Type_II": "#A2402B",       # red
    "Obesity_Type_III": "#7A2A1C",
    "BMI_below_25": "#2F6B4F",  # below threshold; not necessarily healthy
    "BMI_25_plus": "#B54735",   # caution red      # dark red
}
OBESITY_LINE = GROUP_COLOR["Obesity_Type_II"]
OBESE = ["Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III"]

DISCLAIMER = ("This is an estimate, not a medical diagnosis. It comes from a computer model that "
              "learned from a survey of adults aged 20 to 61 in Mexico, Peru and Colombia, so it "
              "may not fit everyone. For advice about your weight or health, please talk to a "
              "doctor.")

CONFIDENCE_HELP = {
    "High": "The answers point clearly to this group: the model gives it more than a 60% chance.",
    "Moderate": ("This group is the most likely, but one or two other groups are also possible "
                 "(the model gives it a 40% to 60% chance)."),
    "Low": ("The answers fit several groups about equally (less than a 40% chance for this one), "
            "so treat this result with extra caution."),
}
CONFIDENCE_NOTE = ("This shows how clearly your answers match one group. "
                   "It is not a measure of how accurate the result is.")


def db_call(fn, *args, **kwargs):
    """Run a storage call; on failure tell the user to retry and stop the page.
    Writes are transactional, so nothing is partially saved."""
    try:
        return fn(*args, **kwargs)
    except storage.StorageError:
        st.error("We couldn't reach the database just now. Nothing was saved — "
                 "please try again in a moment.")
        st.stop()


def _esc(text) -> str:
    return html.escape(str(text))


# ---- Small building blocks ----------------------------------------------------
def stat_card(label: str, value: str, note: str | None = None, color: str = INK) -> None:
    """A labelled value that wraps instead of being cut off (unlike st.metric)."""
    note_html = (f"<div style='color:{MUTED}; font-size:0.85rem; margin-top:4px; "
                 f"line-height:1.35;'>{_esc(note)}</div>") if note else ""
    st.markdown(
        f"<div style='background:{CARD_BG}; border:1px solid #E4DCCD; border-radius:10px; "
        f"padding:12px 14px; height:100%; overflow-wrap:anywhere;'>"
        f"<div style='color:{MUTED}; font-size:0.85rem; line-height:1.3;'>{_esc(label)}</div>"
        f"<div style='color:{color}; font-size:1.15rem; font-weight:700; line-height:1.3; "
        f"margin-top:2px;'>{_esc(value)}</div>{note_html}</div>",
        unsafe_allow_html=True)


def activity_source_text(result: dict, whose: str = "your") -> tuple[str, str]:
    """(value, note) describing where the activity answer for a result came from."""
    level = result.get("activity_level_used")
    level_txt = schema.OPTIONS["faf"].get(level, "") if level is not None else ""
    if result.get("activity_source") == "watch":
        days = result.get("activity_days_used") or 7
        return "Apple Watch", f"From {whose} last {days} days of wearing the Watch: {level_txt.lower()}."
    return "Questionnaire", f"{whose.capitalize()} own answer: {level_txt.lower()}."


LOCAL_TZ = "Asia/Dubai"


def local_time(ts, fmt: str = "%d %b %Y, %H:%M") -> str:
    """A saved UTC timestamp shown in UAE time (the app's audience)."""
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    return t.tz_convert(LOCAL_TZ).strftime(fmt) + " (UAE time)"


# Readable names for the two outcomes of the current model (chart labels and tooltips).
BINARY_DISPLAY = {"BMI_below_25": "BMI below 25", "BMI_25_plus": "BMI 25 or above"}


def group_name(c: str) -> str:
    return BINARY_DISPLAY.get(c) or schema.CLASS_DISPLAY.get(c, str(c))


# Share of adults with BMI >= 25 in the model's training data (137 of 334); checked against the
# saved model in tests/test_calibrated_binary_model.py.
BASE_RATE_BMI25 = 0.41
# Published UAE reference, shown beside the estimate because the survey adults (young, Latin American)
# are not the dashboard's users. UAE National Health Survey 2017-18 (WHO STEPS, measured, Emirati
# nationals aged 18-69), as reported by the World Obesity Observatory: BMI >= 25 in 70.7% of men
# (38.5% overweight + 32.2% obesity) and 71.1% of women (29.3% + 41.8%). No sex-combined figure
# is published there; both sexes are about 7 in 10. Expatriates (most UAE residents) are not covered.
UAE_BMI25 = 0.71
FEW_DATA_AGE = 40    # only 18 of the 334 survey adults were 40 or older
LEVEL_COLOR = {"lower": "#2F6B4F", "similar": "#B7791F", "higher": "#B54735"}


def in_ten(p: float) -> str:
    """'about N in 10', without implying certainty at the ends of the scale."""
    if p >= 0.95:
        return "more than 9 in 10"
    if p < 0.05:
        return "fewer than 1 in 10"
    return f"about {round(p * 10)} in 10"


def bmi25_level(p: float) -> str:
    """Compare an estimate with the average adult in the data (about 4 in 10)."""
    return "higher" if p >= BASE_RATE_BMI25 + 0.10 else "lower" if p <= BASE_RATE_BMI25 - 0.10 else "similar"


def result_text(h: dict) -> str:
    """Short result for tables: the estimate for binary assessments (never a yes/no verdict,
    because a 0.5 cut-off misses most people with BMI >= 25), the group for older ones."""
    probs = h.get("probabilities", {})
    if "BMI_25_plus" in probs:
        t = in_ten(probs['BMI_25_plus'])
        return f"{t[0].upper() + t[1:]} with BMI ≥ 25"
    return group_name(h["predicted_class"])


def clarity_text(h: dict) -> str:
    """The older seven-group confidence label, or '—' for a binary result (no such label applies)."""
    return "—" if "BMI_25_plus" in h.get("probabilities", {}) else h["confidence_label"]


def chance_of_obesity(probs: dict) -> float:
    """One probability of obesity-range membership, however the result stores it: the binary
    model's own value, or the sum of the three obesity classes for an older seven-group result."""
    if "BMI_25_plus" in probs:
        return float(probs["BMI_25_plus"])
    return sum(probs.get(c, 0.0) for c in OBESE)


# ---- Charts -------------------------------------------------------------------
def prob_chart(probs: dict[str, float], compare: dict[str, float] | None = None,
               highlight: str | None = None, height: int | None = None) -> None:
    """Chance of each weight group as horizontal bars in the group colours.

    compare=None  -> one bar per group; `highlight` group full colour, others faded.
    compare=dict  -> two bars per group: lighter = saved result, darker = what-if.
    """
    binary = "BMI_25_plus" in probs
    classes = ["BMI_below_25", "BMI_25_plus"] if binary else schema.CATEGORY_LABELS
    order = [group_name(c) for c in classes]
    rows = []
    for c in classes:
        if compare is None:
            rows.append({"Group": group_name(c), "Chance": probs.get(c, 0.0), "Version": "Result",
                         "Color": GROUP_COLOR.get(c, GREY),
                         "Opacity": 1.0 if (highlight is None or c == highlight) else 0.55})
        else:
            rows.append({"Group": group_name(c), "Chance": probs.get(c, 0.0),
                         "Version": "1. Saved", "Color": GROUP_COLOR.get(c, GREY), "Opacity": 0.45})
            rows.append({"Group": group_name(c), "Chance": compare.get(c, 0.0),
                         "Version": "2. Alternative", "Color": GROUP_COLOR.get(c, GREY), "Opacity": 1.0})
    df = pd.DataFrame(rows)
    # A two-outcome chart needs wider, shorter labels and generous vertical spacing.
    y = alt.Y("Group:N", sort=order, title=None,
              axis=alt.Axis(labelLimit=240, labelFontSize=13, labelColor=INK,
                            ticks=False, domain=False, labelPadding=12))
    x = alt.X("Chance:Q", scale=alt.Scale(domain=[0, 1.12]), title="Estimated proportion",
              axis=alt.Axis(format="%", values=[0, 0.25, 0.5, 0.75, 1],
                            labelColor=MUTED, gridColor="#EDE6DA", domain=False, ticks=False))
    enc = dict(y=y, x=x)
    tip = [alt.Tooltip("Group:N", title="BMI group"),
           alt.Tooltip("Chance:Q", title="Estimated proportion", format=".0%")]
    if compare is not None:
        enc["yOffset"] = alt.YOffset("Version:N", sort=["1. Saved", "2. Alternative"])
        tip.insert(0, alt.Tooltip("Version:N", title="Scenario"))
    base = alt.Chart(df).encode(**enc)
    bars = base.mark_bar(cornerRadiusEnd=3).encode(
        color=alt.Color("Color:N", scale=None),
        opacity=alt.Opacity("Opacity:Q", scale=None), tooltip=tip)
    labels = base.mark_text(align="left", dx=7, fontSize=12, color=INK).encode(
        text=alt.Text("Chance:Q", format=".0%"))
    per_group = 88 if binary and compare is not None else 62 if binary else 42
    chart = (bars + labels).properties(height=height or len(classes) * per_group)
    st.altair_chart(chart.configure_view(strokeWidth=0), width="stretch")


def trend_chart(df: pd.DataFrame, height: int = 260, y_title: str = "Chance of obesity (any level)",
                tip_title: str = "Chance of obesity") -> None:
    """A model estimate over time. df: columns When, Chance, Result."""
    df = df.copy()
    when = pd.to_datetime(df["When"], utc=True).dt.tz_convert(LOCAL_TZ).dt.tz_localize(None)
    df["When"] = when
    days = sorted(when.dt.normalize().unique())
    ticks = [alt.DateTime(year=d.year, month=d.month, date=d.day) for d in
             (pd.Timestamp(x) for x in days[:: max(1, len(days) // 6)])]
    chart = alt.Chart(df).mark_line(
        point=alt.OverlayMarkDef(size=70, filled=True, color=OBESITY_LINE),
        color=OBESITY_LINE, strokeWidth=2.5).encode(
        x=alt.X("When:T", title=None,
                scale=alt.Scale(nice="day"),
                axis=alt.Axis(format="%d %b", labelAngle=0, labelLimit=0, labelColor=MUTED,
                              grid=False, values=ticks, labelFlush=True)),
        y=alt.Y("Chance:Q", title=y_title,
                scale=alt.Scale(domain=[0, 1]),
                axis=alt.Axis(format="%", values=[0, 0.25, 0.5, 0.75, 1], labelColor=MUTED,
                              titleColor=MUTED, titleFontWeight="normal", gridColor="#EDE6DA",
                              titleLimit=0)),
        tooltip=[alt.Tooltip("When:T", title="Date (UAE time)", format="%d %b %Y, %H:%M"),
                 alt.Tooltip("Result:N", title="Result"),
                 alt.Tooltip("Chance:Q", title=tip_title, format=".0%")],
    ).properties(height=height, padding={"left": 5, "top": 5, "bottom": 5, "right": 30}
                 ).configure_view(strokeWidth=0)
    st.altair_chart(chart, width="stretch")


# ---- Result display -----------------------------------------------------------
CONF_PLAIN = {"High": "Quite sure", "Moderate": "Somewhat sure", "Low": "Not sure"}


def _out_of_100(p: float) -> str:
    return f"{round(p * 100)} out of 100"


def scale_strip(pc: str, who: str = "You") -> None:
    """The 7 groups from lightest to heaviest, with a 'You are here' marker.
    Families (underweight, healthy, overweight, obesity) are labelled once."""
    idx = schema.CATEGORY_LABELS.index(pc)
    families = [("Under&shy;weight", ["Insufficient_Weight"]), ("Healthy", ["Normal_Weight"]),
                ("Overweight", ["Overweight_Level_I", "Overweight_Level_II"]),
                ("Obesity", ["Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III"])]
    cols = []
    for label, members in families:
        segs = "".join(
            f"<div style='flex:1; height:{18 if c == pc else 12}px; align-self:center; "
            f"background:{GROUP_COLOR[c]}; opacity:{1 if c == pc else 0.35}; border-radius:4px; "
            f"{'box-shadow:0 0 0 2px ' + INK + ';' if c == pc else ''}'></div>" for c in members)
        cols.append(f"<div style='flex:{len(members)}; min-width:0;'>"
                    f"<div style='display:flex; gap:3px; height:20px;'>{segs}</div>"
                    f"<div style='text-align:center; color:{MUTED}; font-size:0.78rem; "
                    f"line-height:1.2; margin-top:4px; hyphens:manual;'>{label}</div></div>")
    left = (idx + 0.5) / 7 * 100
    align = ("left:0;" if idx == 0 else "right:0;" if idx == 6
             else f"left:{left:.1f}%; transform:translateX(-50%);")
    marker = (f"<div style='position:relative; height:22px; margin-top:2px;'>"
              f"<div style='position:absolute; {align} white-space:nowrap; color:{INK}; "
              f"font-size:0.85rem; font-weight:700;'>▲ {_esc(who)}</div></div>")
    st.markdown(f"<div style='margin:6px 0 4px 0;'><div style='display:flex; gap:6px;'>"
                f"{''.join(cols)}</div>{marker}</div>", unsafe_allow_html=True)


HABITS_NOTE = "This describes your habits, not your current weight."


def result_card(predicted_class: str, lead: str = "Your habits most resemble",
                who: str = "Your habits", note: str | None = HABITS_NOTE) -> None:
    """Older seven-group result: a coloured card naming the predicted weight group, plus the
    seven-group scale strip (scale_strip) marking where it sits."""
    color = GROUP_COLOR[predicted_class]
    note_html = (f"<div style='color:{MUTED}; font-size:0.85rem; margin:2px 0 6px 0;'>{_esc(note)}</div>"
                 if note else "")
    st.markdown(
        f"<div style='border-left:6px solid {color}; background:{CARD_BG}; border-radius:10px; "
        f"padding:14px 16px 6px 16px; margin:4px 0 4px 0; overflow-wrap:anywhere;'>"
        f"<div style='color:{MUTED}; font-size:0.95rem;'>{_esc(lead)}</div>"
        f"<div style='color:{color}; font-size:1.6rem; font-weight:700; line-height:1.25; "
        f"margin:2px 0 0 0;'>{_esc(group_name(predicted_class))}</div>{note_html}</div>",
        unsafe_allow_html=True)
    scale_strip(predicted_class, who)


# ---- Measured BMI beside the habit result (bmi.py; never a model input) ------------
def body_status(store, profile: dict | None) -> dict:
    """What the 'where you are now' panel can show for this user."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    import bmi
    age = (profile or {}).get("age")
    if age is None:
        return {"state": "no_age"}
    if not bmi.is_adult(age):
        return {"state": "minor"}
    bp = db_call(store.get_body_profile)
    weights = db_call(store.get_weights) if bp else []
    if not bp or not weights:
        return {"state": "no_data", "tracking": bool(bp)}
    last = weights[-1]
    b = bmi.bmi(last["weight_kg"], bp["height_cm"])
    key, label = bmi.category(b)
    today = _dt.datetime.now(ZoneInfo(LOCAL_TZ)).date()
    return {"state": "ok", "bmi": b, "key": key, "label": label, "weight": last["weight_kg"],
            "date": last["date"], "height": bp["height_cm"], "range": bmi.healthy_weight_range(bp["height_cm"]),
            "stale": (today - last["date"]).days > bmi.STALE_DAYS, "weights": weights, "today": today}


def summary_points(result: dict, whose: str = "your", short: bool = False) -> None:
    """'What this means' in everyday words. whose='your' or "the patient's"."""
    pc = result["predicted_class"]
    probs = result["probabilities"]
    you = "you" if whose == "your" else "the patient"
    You = you.capitalize()
    conf = result.get("confidence_label") or result.get("confidence")
    others = sorted((c for c in schema.CATEGORY_LABELS if c != pc), key=lambda c: -probs.get(c, 0))[:2]
    src_value, src_note = activity_source_text(result, whose)
    level_note = schema.CLASS_LEVEL_NOTE[pc]
    points = [
        f"<b>{_esc(whose.capitalize())} habits are most like those of people in the survey who "
        f"{_esc(schema.CLASS_MEANING[pc])}.</b> {_esc(level_note)}",
        f"This is an <b>estimate from {_esc(whose)} answers</b>, not a measurement. "
        f"{_esc(You)} {'were' if whose == 'your' else 'was'} never asked for weight or height.",
        f"<b>How sure the model is: {_esc(CONF_PLAIN.get(conf, conf))}.</b> Out of 100 people in "
        f"the survey with answers like {'yours' if whose == 'your' else 'these'}, about "
        f"{round(probs[pc] * 100)} were in this group. Next most likely: "
        + " and ".join(f"{_esc(group_name(c))} (about {round(probs[c] * 100)})" for c in others) + ".",
    ]
    if not short:
        raising = [f for f in (result.get("top_factors") or []) if f["direction"] == "raises"][:2]
        snap = result.get("profile_snapshot") or {}
        if raising:
            names = []
            for f in raising:
                feat = f.get("feature")
                ans = (schema.label_for(feat, snap[feat]) if feat in snap and snap[feat] is not None
                       else f.get("answer", ""))
                names.append(f"{schema.DISPLAY_NAMES.get(feat, feat).lower()} ({ans.lower()})")
            points.append(f"The answers that pushed towards this result the most: "
                          f"<b>{_esc(' and '.join(names))}</b>. See below for more.")
        points.append(f"Exercise information came from <b>{_esc(src_value)}</b>. {_esc(src_note)}")
        points.append(_esc(schema.CLASS_HEALTH_NOTE[pc]) +
                      (" This result is not a diagnosis: for advice, talk to a doctor."
                       if whose == "your" else " This is a screening estimate, not a diagnosis."))
    items = "".join(f"<li style='margin:6px 0;'>{p}</li>" for p in points)
    st.markdown(f"<div style='color:{INK}; font-size:0.98rem; line-height:1.5;'>"
                f"<b>What this means</b><ul style='margin:4px 0 8px 0; padding-left:20px;'>{items}"
                f"</ul></div>", unsafe_allow_html=True)


def groups_explainer() -> None:
    """Older seven-group result: an expander defining each weight group, for a reader unfamiliar
    with BMI categories. Not shown for the current binary model."""
    with st.expander("What do the weight groups mean?"):
        st.write("The groups describe weight compared with height, from lightest to heaviest. "
                 "Doctors measure this with BMI (body mass index): weight in kg divided by height "
                 "in metres squared. This app does not use your weight or height. It estimates "
                 "your group from your habits, by comparing your answers with people in the survey.")
        for c in schema.CATEGORY_LABELS:
            st.markdown(f"<div style='margin:6px 0;'><span style='color:{GROUP_COLOR[c]}; "
                        f"font-weight:700;'>{_esc(group_name(c))}</span>: "
                        f"people who {_esc(schema.CLASS_MEANING[c])}. "
                        f"<span style='color:{MUTED};'>{_esc(schema.CLASS_EXPLAIN[c].split('(')[-1].rstrip(').'))}"
                        f"</span></div>", unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def _bundle():
    import inference
    return inference.load_model()


def estimate_range(result: dict):
    """(low, high) 95% range for a saved or fresh estimate, or None when it cannot be computed
    (older model versions, or a model without stored bootstrap refits)."""
    if result.get("interval"):
        return tuple(result["interval"])
    try:
        import binary_model
        bundle, snap = _bundle(), result["profile_snapshot"]
        if result.get("model_version") != bundle["version"]:
            return None
        return binary_model.predict_interval(
            bundle, snap["age"], schema.OPTIONS["gender"][int(snap["gender"])],
            "yes" if int(snap["family_history"]) == 1 else "no", int(snap["faf"]))
    except Exception:
        return None


def range_text(interval) -> str:
    if not interval:
        return ""
    lo, hi = interval
    a, b = round(lo * 10), round(hi * 10)
    if hi >= 0.95 and a != b:
        return f"likely range {a} in 10 or more"
    return f"likely range {a} to {b} in 10" if a != b else f"likely range {lo:.0%} to {hi:.0%}"


LEGACY_NOTE = ("This result comes from an earlier version of the model (seven weight groups) that is no longer "
               "used: testing showed it was not reliable for real people. Press **Update my assessment** on the "
               "assessment page for a current estimate. Older results stay in your history.")


def render_result(result: dict, heading: str = "Your latest assessment",
                  detailed: bool = True) -> None:
    """detailed=False: the result and key points (Home).
    detailed=True: also why, the chance of every group, and the details."""
    if "BMI_25_plus" in result.get("probabilities", {}):
        st.subheader(heading)
        pc = result["predicted_class"]
        p = result["probabilities"]["BMI_25_plus"]
        level = bmi25_level(p)
        colour = LEVEL_COLOR[level]
        compared = {"higher": "higher than", "lower": "lower than", "similar": "close to"}[level]
        rng = range_text(estimate_range(result))
        st.markdown(f"<div style='background:white;border-left:6px solid {colour};border-radius:10px;padding:16px;margin:8px 0'><div style='color:#6B7478'>Survey-based BMI threshold estimate</div><div style='font-size:1.7rem;font-weight:700;color:{colour}'>{in_ten(p)[0].upper() + in_ten(p)[1:]} people like you have BMI ≥ 25</div><div style='color:#6B7478;margin-top:4px'>{(rng[0].upper() + rng[1:] + ' · ') if rng else ''}{compared} the average adult in the survey (about {round(BASE_RATE_BMI25 * 10)} in 10)</div></div>",unsafe_allow_html=True)
        st.write("This estimate comes from people in the survey with a similar age, gender and family history, "
                 "and whether they exercised regularly. It is not your measured BMI.")
        st.caption("The range shows how much the estimate could move with a different sample of survey participants; "
                   "it is based on 334 adults. This is an observational survey association, not a prediction of "
                   "future weight or a diagnosis. BMI below 25 also includes underweight.")
        st.caption(f"For comparison, about {round(UAE_BMI25 * 10)} in 10 Emirati adults aged 18–69 had BMI ≥ 25 when "
                   "measured in the UAE National Health Survey 2017–18 (figures for expatriate residents are not "
                   "included). The survey this model learned from had younger participants from Latin America, so "
                   "its average is lower.")
        if (result.get("profile_snapshot") or {}).get("age", 0) >= FEW_DATA_AGE:
            st.warning(f"Only 18 of the 334 survey adults were aged {FEW_DATA_AGE} or over, so for your age the estimate "
                       "relies mostly on the trend seen in younger people. Treat it, and its range, as less certain "
                       "than it looks.")
        if detailed:
            st.markdown("#### Estimated proportions in the research data")
            prob_chart(result['probabilities'],highlight=pc)
            render_factors(result.get('top_factors') or [],pc,result.get('profile_snapshot'))
        st.warning("Research prototype. The model uses the dataset's original survey records (adults in Mexico, "
                   "Peru and Colombia), identified by their position and format in the file, not by a formal label. "
                   "It is not clinically validated and has not been tested on UAE residents.")
        if result.get('timestamp'):
            st.caption(f"Saved {local_time(result['timestamp'])} · model version {result.get('model_version')}")
        return
    st.subheader(heading)
    pc = result["predicted_class"]
    st.warning(LEGACY_NOTE)
    result_card(pc)
    summary_points(result, short=not detailed)
    ts = result.get("timestamp")
    if not detailed:
        if ts:
            st.caption(f"Saved {local_time(ts)}")
        return
    render_factors(result.get("top_factors") or [], pc, result.get("profile_snapshot"))
    st.markdown("#### How likely each group is")
    st.caption("Out of 100 people in the survey with answers like yours, roughly how many were in "
               "each group. The darker bar is your result.")
    prob_chart(result["probabilities"], highlight=pc)
    groups_explainer()
    with st.expander("What does \"how sure the model is\" mean?"):
        st.write("It shows how clearly your answers point to one group. **Quite sure**: more than "
                 "60 out of 100. **Somewhat sure**: 40 to 60 out of 100, so another group is also "
                 "possible. **Not sure**: under 40 out of 100, so several groups are about equally "
                 "likely. It is not a measure of how accurate the model is.")
    if ts:
        st.caption(f"Saved {local_time(ts)} · model version {result.get('model_version')}")


def _strength(m: float) -> str:
    return "strong effect" if m >= 0.05 else ("medium effect" if m >= 0.02 else "small effect")


def render_factors(factors: list[dict], predicted_class: str,
                   snapshot: dict | None = None, whose: str = "your") -> None:
    """The answers that mattered most, as a plain list with a bar each
    (wraps on any screen; no axis to cut off)."""
    if not factors:
        return
    if predicted_class in ('BMI_below_25', 'BMI_25_plus'):
        st.markdown('#### Which inputs influenced the estimate?')
        st.caption('Compared with the average adult in the survey, strongest first. These are associations '
                   'in the survey data, not causes.')
        for factor in factors:
            direction = factor['direction']
            if factor.get('relative_to') != 'BMI_25_plus' and predicted_class == 'BMI_below_25':
                direction = 'lowers' if direction == 'raises' else 'raises'   # older saved results
            arrow, colour = ('▲', '#B54735') if direction == 'raises' else ('▼', '#2F6B4F')
            st.markdown(f"<div style='margin:4px 0'><span style='color:{colour};font-weight:700'>{arrow} {direction} "
                        f"the estimate</span> · <b>{_esc(factor['feature_name'])}</b>: {_esc(factor['answer'])}</div>",
                        unsafe_allow_html=True)
        return
    name = group_name(predicted_class)
    color = GROUP_COLOR[predicted_class]
    you = "you" if whose == "your" else "the patient"
    st.markdown(f"#### Why {you} got this result")
    st.caption(f"These {len(factors)} answers affected the result the most. A coloured bar means "
               f"the answer pushed towards **{name}**; a grey bar means it pushed away from it. "
               f"Longer bar = bigger effect.")
    top = max(f["magnitude"] for f in factors) or 1
    rows = []
    for f in factors:
        feat = f.get("feature")
        label = schema.DISPLAY_NAMES.get(feat, f.get("feature_name", feat))
        if snapshot and feat in snapshot and snapshot[feat] is not None:
            answer = schema.label_for(feat, snapshot[feat])
        else:
            answer = f.get("answer", "")
        up = f["direction"] == "raises"
        bar_color = color if up else GREY
        effect = (f"pushed towards {name}" if up else f"pushed away from {name}")
        width = max(6, round(100 * f["magnitude"] / top))
        rows.append(
            f"<div style='margin:12px 0; overflow-wrap:anywhere;'>"
            f"<div style='color:{INK}; font-size:0.95rem;'><b>{_esc(label)}</b>: {_esc(answer)}</div>"
            f"<div style='color:{MUTED}; font-size:0.85rem; margin-top:1px;'>{_esc(effect)} "
            f"· {_esc(_strength(f['magnitude']))}</div>"
            f"<div style='width:{width}%; height:10px; margin-top:4px; background:{bar_color}; "
            f"border-radius:5px;'></div></div>")
    st.markdown("".join(rows), unsafe_allow_html=True)
    st.caption("These are patterns the model learned from the survey data. They show what the "
               "model paid attention to, not medical advice. Some may look surprising "
               "(for example about alcohol) because of how the survey data was collected.")
    with st.expander("See the exact numbers"):
        st.write("Each number is how many **percentage points** the answer moved the chance of "
                 f"{name}. For example, +5 means it moved the chance from, say, 40% to 45%.")
        for f in factors:
            feat = f.get("feature")
            label = schema.DISPLAY_NAMES.get(feat, f.get("feature_name", feat))
            sign = "+" if f["direction"] == "raises" else "−"
            st.markdown(f"- **{label}**: {sign}{f['magnitude'] * 100:.1f} percentage points")


def comparable_history(hist: list[dict]) -> tuple[list[dict], bool]:
    """Assessments that can share one trend line: same model version as the newest one.
    Returns (rows, is_binary). Different model versions are never joined, because the same
    person can get a different estimate from a different model."""
    if not hist:
        return [], False
    latest = max(hist, key=lambda h: h["timestamp"])
    rows = [h for h in hist if h.get("model_version") == latest.get("model_version")]
    return rows, "BMI_25_plus" in latest.get("probabilities", {})


def render_guidance(answers: dict) -> None:
    """General public-health guidance for the answers the model does not use."""
    import guidance
    items = guidance.habit_guidance(answers)
    if not items:
        return
    st.subheader("General guidance on your habits")
    st.caption("This compares your answers with published health guidance. It is **not** a prediction from the "
               "model and does not change your estimate: the survey data cannot show what changing these habits "
               "would do to your weight.")
    groups = [("Worth looking at", guidance.IMPROVE, "#B7791F"), ("Already in line with guidance", guidance.GOOD, "#2F6B4F"),
              ("Good to know", guidance.INFO, "#6B7478")]
    for title, status, colour in groups:
        rows = [i for i in items if i["status"] == status]
        if not rows:
            continue
        st.markdown(f"<div style='font-weight:700;color:{colour};margin-top:10px'>{title}</div>", unsafe_allow_html=True)
        for i in rows:
            src = f" <span style='color:#8A9296;font-size:0.8rem'>({_esc(i['source'])})</span>" if i["source"] else ""
            st.markdown(f"<div style='border-left:4px solid {colour};background:white;border-radius:8px;padding:10px 14px;"
                        f"margin:6px 0'><b>{_esc(i['topic'])}</b>: {_esc(i['answer'])}<br>"
                        f"<span style='color:#3A4347'>{_esc(i['message'])}</span>{src}</div>", unsafe_allow_html=True)
