import streamlit as st

import activity
import auth
import schema
from assessment import build_answers, missing_profile_fields, run_assessment, simulate
from ui import DISCLAIMER, body_status, db_call, group_name, prob_chart, render_factors, render_result

store = auth.get_store()
bundle = auth.get_model()
st.title("Your assessment")
st.write("The model compares your answers with thousands of people in a health survey and "
         "estimates which weight group your habits are most similar to.")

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
if st.button(label, type="primary", disabled=bool(missing)):
    result = run_assessment(bundle, build_answers(profile, activity_level), source, days_used)
    db_call(store.save_assessment, result)
    st.toast("Assessment saved")
    latest = db_call(store.get_latest_assessment)

if not latest:
    st.info("You don't have an assessment yet. Press the button above to get your first one.")
    st.stop()

render_result(latest, body=body_status(store, profile))
st.caption(DISCLAIMER)

# ---- What-if (never saved) ----------------------------------------------------
st.divider()
st.subheader("Try changing your habits")
st.write("Pick different answers to see how your result could change. "
         "**Nothing here is saved** and your real answers stay the same.")
base = {f: latest["profile_snapshot"][f] for f in schema.FEATURE_ORDER}
changes = {}
cols = st.columns(2)
for i, f in enumerate(schema.MODIFIABLE_FEATURES):
    opts = list(schema.OPTIONS[f])
    with cols[i % 2]:
        v = st.selectbox(schema.DISPLAY_NAMES[f], opts, index=opts.index(int(base[f])),
                         format_func=lambda c, f=f: schema.OPTIONS[f][c], key=f"wi_{f}")
    if v != int(base[f]):
        changes[f] = v

if changes:
    sim = simulate(bundle, base, changes)
    a, b = latest["predicted_class"], sim["predicted_class"]
    pa, pb = latest["probabilities"], sim["probabilities"]
    if a != b:
        st.success(f"With these changes, your answers would be most similar to "
                   f"**{group_name(b)}** ({pb[b]:.0%} chance) instead of "
                   f"**{group_name(a)}** ({pa[a]:.0%} chance).")
    else:
        st.info(f"With these changes, your result would stay **{group_name(a)}**, and its "
                f"chance would go from {pa[a]:.0%} to {pb[a]:.0%}.")
    st.caption("Lighter bars: your saved result. Darker bars: with your changes.")
    prob_chart(pa, compare=pb)
    render_factors(sim["top_factors"], b, {**base, **changes})
    st.caption("What-if uses the same model, so it has the same limits: treat it as a rough "
               "guide, not a promise.")
else:
    st.caption("Change any answer above to compare.")
