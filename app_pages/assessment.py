"""app_pages/assessment.py — runs and saves one assessment, the never-saved what-if activity
comparison, and the published guidance for the questionnaire answers the model does not use.

The estimate itself is computed in assessment.py; this page only wires it to the activity source,
the save/duplicate check, and the display helpers in ui.py.
"""
import streamlit as st

import activity
import auth
import schema
from assessment import build_answers, missing_profile_fields, run_assessment, same_inputs, simulate
from ui import DISCLAIMER, db_call, in_ten, prob_chart, render_guidance, render_result

store = auth.get_store()
bundle = auth.get_model()
st.title("Your assessment")
st.write("This research model estimates how common BMI ≥ 25 is among survey participants with a similar age, "
         "gender and family history, and whether they exercised regularly. Your other answers are compared "
         "with health guidance further down this page; they do not change the estimate.")

profile = db_call(store.get_profile)
missing = missing_profile_fields(profile)
latest = db_call(store.get_latest_assessment)

# ---- Where the activity answer comes from -------------------------------------
activity_level, source, days_used = None, "typed", 0
if not missing:
    typed = int(profile["usual_activity_level"])
    valid = [d for d in db_call(store.get_activity_days) if activity.validate_day(d)]
    watch_level, src, n = activity.resolve_activity_level(valid, typed)
    st.markdown("#### Activity information for this assessment")
    if src == "watch":
        last7 = sorted(valid, key=lambda d: d["date"])[-activity.REQUIRED_DAYS:]
        active = sum(1 for d in last7 if d["exercise_minutes"] >= activity.ACTIVE_DAY_MINUTES)
        st.info(f"**From your Apple Watch.** In your last {n} days of wearing the Watch, you "
                f"exercised for 30 minutes or more on **{active} of {n} days**, which matches "
                f"\"**{schema.OPTIONS['faf'][watch_level]}**\". This replaces your questionnaire "
                f"answer (\"{schema.OPTIONS['faf'][typed]}\"). If it doesn't look right, choose "
                f"a different answer below.")
        import datetime as _dt
        _today = _dt.date.today()
        _unworn = sum(1 for d in db_call(store.get_activity_days)
                      if d.get("steps", 0) < activity.MIN_STEPS_WORN
                      and 0 <= (_today - d["date"]).days < activity.RECENT_WINDOW_DAYS)
        if _unworn:
            st.caption(f"The Watch was not worn on {_unworn} of the last {activity.RECENT_WINDOW_DAYS} days. "
                       "Exercise on those days is not counted, and Apple only counts minutes at a brisk-walk "
                       "pace or faster. If you exercised without the Watch, choose your own answer below.")
        opts = list(schema.OPTIONS["faf"])
        chosen = st.selectbox("Exercise per week to use", opts, index=opts.index(watch_level),
                              format_func=lambda c: schema.OPTIONS["faf"][c]
                              + ("  (from your Apple Watch)" if c == watch_level else ""))
        activity_level = chosen
        source, days_used = ("watch", n) if chosen == watch_level else ("typed", 0)
        if chosen != watch_level:
            st.caption("You changed the Watch's answer, so this assessment will be saved as "
                       "using your own answer.")
    else:
        st.info(f"**From your questionnaire.** Your answer: \"**{schema.OPTIONS['faf'][typed]}**\". "
                f"Once you have {activity.REQUIRED_DAYS} days of Apple Watch data, the Watch will "
                f"answer this for you (you have {len(valid)} so far). See the Apple Watch "
                f"activity page.")
        activity_level = typed

# ---- Run and save -------------------------------------------------------------
if missing:
    st.warning("Please finish your questionnaire first. Still to answer: " +
               ", ".join(m.replace(" is missing", "") for m in missing))
    st.page_link("app_pages/profile.py", label="Go to the questionnaire →")

label = "Update my assessment" if latest else "Get my assessment"
if profile and profile.get("age") is not None and not 20 <= profile["age"] <= 61:
    st.warning("The revised research model supports ages 20–61. Your saved older assessments can still be viewed, but you cannot generate a new estimate for this age.")
if st.button(label, key="run_assessment", type="primary", disabled=bool(missing) or bool(profile and profile.get("age") is not None and not 20 <= profile["age"] <= 61)):
    try:
        result = run_assessment(bundle, build_answers(profile, activity_level), source, days_used)
    except (ValueError, KeyError) as exc:
        st.error(f"Could not create assessment: {exc}")
        st.stop()
    if same_inputs(result, latest):
        st.info("Nothing has changed since your last assessment (same answers, same exercise answer and "
                "same model), so the result is the same and no duplicate was added to your history.")
    else:
        db_call(store.save_assessment, result)
        st.toast("Assessment saved")
        latest = db_call(store.get_latest_assessment)

if not latest:
    st.info("You don't have an assessment yet. Press the button above to get your first one.")
    st.stop()

render_result(latest)
# Measured BMI is shown only on the Weight & BMI page, so the model estimate and the
# measurement are never read side by side as two versions of the same number.
st.page_link("app_pages/weight.py", label="See your measured BMI and weight trend →", icon=":material/monitor_weight:")
st.caption(DISCLAIMER)

# ---- What-if (never saved) ----------------------------------------------------
st.divider()
st.subheader("Try a different activity level")
if "BMI_25_plus" not in latest.get("probabilities", {}):
    st.info("This is a result from an older model. Press the button above to create a new assessment "
            "with the current model, then compare here.")
elif not 20 <= latest["profile_snapshot"]["age"] <= 61:
    st.info("This saved assessment cannot be compared with the current adult research model.")
else:
    st.write("Activity is the one answer in the estimate that you can change. Pick the other option to "
             "compare. **Nothing here is saved** and your real answers stay the same.")
    base = {f: latest["profile_snapshot"][f] for f in schema.FEATURE_ORDER}
    active_now = int(base["faf"]) > 0
    labels = ["No regular exercise", "Exercise on at least 1 day a week"]
    pick = st.radio("Activity to compare", labels, index=int(active_now), horizontal=True, key="wi_active")
    active_alt = pick == labels[1]
    if active_alt != active_now:
        try:
            sim = simulate(bundle, base, {"faf": 1 if active_alt else 0})
        except (ValueError, KeyError) as exc:
            st.error(f"Cannot compare: {exc}")
            st.stop()
        p = latest["probabilities"]["BMI_25_plus"]
        q = sim["probabilities"]["BMI_25_plus"]
        st.info(f"Saved estimate: **{in_ten(p)}** ({p:.0%}) · With the other option: "
                f"**{in_ten(q)}** ({q:.0%})")
        prob_chart(latest["probabilities"], compare=sim["probabilities"])
    st.caption("In the survey, the difference was between people who did no regular exercise and people who did "
               "any. Exercising more often than 1 to 2 days a week showed no further difference for this outcome, "
               "although more activity is recommended for health in general. This compares groups of people; "
               "it is not evidence that changing your activity will change your BMI.")

# ---- General guidance (not from the model) -------------------------------------
st.divider()
render_guidance(latest["profile_snapshot"])
