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
    "Obesity_Type_III": "#7A2A1C",      # dark red
}
OBESITY_LINE = GROUP_COLOR["Obesity_Type_II"]
OBESE = ["Obesity_Type_I", "Obesity_Type_II", "Obesity_Type_III"]

DISCLAIMER = ("This is an estimate, not a medical diagnosis. It comes from a computer model that "
              "learned from a survey of people aged 14 to 61 in Mexico, Peru and Colombia, so it "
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


def group_name(c: str) -> str:
    return schema.CLASS_DISPLAY[c]


def chance_of_obesity(probs: dict) -> float:
    return sum(probs.get(c, 0.0) for c in OBESE)


# ---- Charts -------------------------------------------------------------------
def prob_chart(probs: dict[str, float], compare: dict[str, float] | None = None,
               highlight: str | None = None, height: int | None = None) -> None:
    """Chance of each weight group as horizontal bars in the group colours.

    compare=None  -> one bar per group; `highlight` group full colour, others faded.
    compare=dict  -> two bars per group: lighter = saved result, darker = what-if.
    """
    order = [group_name(c) for c in schema.CATEGORY_LABELS]
    rows = []
    for i, c in enumerate(schema.CATEGORY_LABELS):
        if compare is None:
            rows.append({"Group": group_name(c), "Chance": probs.get(c, 0.0), "Version": "Result",
                         "Color": GROUP_COLOR[c],
                         "Opacity": 1.0 if (highlight is None or c == highlight) else 0.45})
        else:
            rows.append({"Group": group_name(c), "Chance": probs.get(c, 0.0),
                         "Version": "1. Your saved result", "Color": GROUP_COLOR[c], "Opacity": 0.35})
            rows.append({"Group": group_name(c), "Chance": compare.get(c, 0.0),
                         "Version": "2. With your changes", "Color": GROUP_COLOR[c], "Opacity": 1.0})
    df = pd.DataFrame(rows)
    y = alt.Y("Group:N", sort=order, title=None,
              axis=alt.Axis(labelLimit=0, labelFontSize=13, labelColor=INK, ticks=False,
                            domain=False, labelPadding=8))
    x = alt.X("Chance:Q", scale=alt.Scale(domain=[0, 1]), title="Chance",
              axis=alt.Axis(format="%", values=[0, 0.25, 0.5, 0.75, 1], labelFontSize=12,
                            labelColor=MUTED, titleColor=MUTED, titleFontWeight="normal",
                            gridColor="#EDE6DA", domain=False, ticks=False, labelFlush=True))
    enc = dict(y=y, x=x)
    tip = [alt.Tooltip("Group:N", title="Group"), alt.Tooltip("Chance:Q", title="Chance", format=".0%")]
    if compare is not None:
        enc["yOffset"] = alt.YOffset("Version:N", sort=["1. Your saved result", "2. With your changes"])
        tip = [alt.Tooltip("Version:N", title="")] + tip
    base = alt.Chart(df).encode(**enc)
    bars = base.mark_bar(cornerRadiusEnd=3, height={"band": 0.8}).encode(
        color=alt.Color("Color:N", scale=None), opacity=alt.Opacity("Opacity:Q", scale=None),
        tooltip=tip)
    labels = base.mark_text(align="left", dx=5, fontSize=12, color=INK).encode(
        text=alt.Text("Chance:Q", format=".0%"))
    n = len(schema.CATEGORY_LABELS) * (2 if compare is not None else 1)
    chart = (bars + labels).properties(height=height or (n * (22 if compare is not None else 34) + 30))
    chart = chart.configure_view(strokeWidth=0)
    st.altair_chart(chart, width="stretch")


def trend_chart(df: pd.DataFrame, height: int = 260) -> None:
    """Chance of obesity (any level) over time. df: columns When, Chance, Result."""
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
        y=alt.Y("Chance:Q", title="Chance of obesity (any level)",
                scale=alt.Scale(domain=[0, 1]),
                axis=alt.Axis(format="%", values=[0, 0.25, 0.5, 0.75, 1], labelColor=MUTED,
                              titleColor=MUTED, titleFontWeight="normal", gridColor="#EDE6DA",
                              titleLimit=0)),
        tooltip=[alt.Tooltip("When:T", title="Date (UAE time)", format="%d %b %Y, %H:%M"),
                 alt.Tooltip("Result:N", title="Result"),
                 alt.Tooltip("Chance:Q", title="Chance of obesity", format=".0%")],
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


def body_panel(body: dict | None, result: dict) -> None:
    """Two cards side by side: measured BMI now, and the group the habits resemble."""
    if not body:
        return
    import bmi
    if body["state"] in ("minor", "no_age"):
        return
    if body["state"] == "no_data":
        st.caption("Add your height and weight on the **Weight & BMI** page to see where you are now "
                   "next to where your habits point. It is optional and never changes this result.")
        return
    pc = result["predicted_class"]
    bcol = GROUP_COLOR[bmi.COLOR_GROUP[body["key"]]]
    lo, hi = body["range"]
    when = f"{body['date']:%d %b %Y}"
    card = ("<div style='flex:1 1 230px; min-width:0; background:{bg}; border:1px solid #E4DCCD; "
            "border-left:6px solid {c}; border-radius:10px; padding:12px 14px; overflow-wrap:anywhere;'>"
            "<div style='color:{m}; font-size:0.85rem;'>{lab}</div>"
            "<div style='color:{c}; font-size:1.25rem; font-weight:700; line-height:1.3;'>{val}</div>"
            "<div style='color:{m}; font-size:0.85rem; line-height:1.4; margin-top:2px;'>{note}</div></div>")
    left = card.format(bg=CARD_BG, c=bcol, m=MUTED, lab="Where you are now (measured)",
                       val=_esc(f"BMI {body['bmi']:.1f} · {body['label']}"),
                       note=_esc(f"{body['weight']:.1f} kg on {when}. Healthy range for your height: "
                                 f"{lo:.0f}–{hi:.0f} kg."))
    right = card.format(bg=CARD_BG, c=GROUP_COLOR[pc], m=MUTED, lab="Where your habits point (estimated)",
                        val=_esc(group_name(pc)),
                        note=_esc("From your questionnaire and Apple Watch answers in this assessment."))
    st.markdown("<div style='margin:10px 0 2px 0; font-weight:700; color:" + INK + ";'>"
                "Your weight now and where your habits point</div>"
                f"<div style='display:flex; flex-wrap:wrap; gap:10px; margin:4px 0 8px 0;'>{left}{right}</div>",
                unsafe_allow_html=True)
    msg = bmi.compare(body["key"], pc)
    show = {"good": st.success, "attention": st.warning, "neutral": st.info}[msg["tone"]]
    show(f"**{msg['title']}.** {msg['text']}")
    if body["stale"]:
        st.caption(f"Your latest weigh-in is from {when}. Add a new one on the Weight & BMI page to keep "
                   "this comparison current.")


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


def render_result(result: dict, heading: str = "Your latest assessment",
                  detailed: bool = True, body: dict | None = None) -> None:
    """detailed=False: the result, the scale and the key points (Home).
    detailed=True: also why, the chance of every group, and the details.
    body: optional measured-BMI status (body_status) shown beside the habit result."""
    st.subheader(heading)
    pc = result["predicted_class"]
    result_card(pc)
    body_panel(body, result)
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
