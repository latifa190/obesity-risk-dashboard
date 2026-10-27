import streamlit as st

import activity
import auth
import schema
from assessment import build_answers, missing_profile_fields, run_assessment, simulate
from ui import DISCLAIMER, db_call, prob_chart, render_factors, render_result

store = auth.get_store()
bundle = auth.get_model()
st.title("Assessment")

profile = db_call(store.get_profile)
missing = missing_profile_fields(profile)

# ---- Stage 4: resolve the activity value -----------------------------------
activity_level, source, days_used = None, "typed", 0
if not missing:
    typed = int(profile["usual_activity_level"])
    valid = [d for d in db_call(store.get_activity_days) if activity.validate_day(d)]
    watch_level, src, n = activity.resolve_activity_level(valid, typed)
    if src == "watch":
        st.write(f"Your watch suggests **{schema.OPTIONS['faf'][watch_level]}** "
                 f"(last {n} worn days). Confirm or override:")
        opts = list(schema.OPTIONS["faf"])
        chosen = st.selectbox("Physical activity used for this assessment", opts,
                              index=opts.index(watch_level),
                              format_func=lambda c: schema.OPTIONS["faf"][c]
                              + ("  ← from watch" if c == watch_level else ""))
        activity_level = chosen
        source, days_used = ("watch", n) if chosen == watch_level else ("typed", 0)
    else:
        st.caption(f"Using your typed activity answer "
                   f"(**{schema.OPTIONS['faf'][typed]}**) — only {len(valid)} of "
                   f"{activity.REQUIRED_DAYS} valid watch days so far.")
        activity_level = typed

# ---- Stages 5–8 -------------------------------------------------------------
if missing:
    st.warning("Complete your profile to run an assessment. Missing: " +
               ", ".join(m.replace(" is missing", "") for m in missing))
    st.page_link("app_pages/profile.py", label="Go to profile →")

if st.button("Update assessment", type="primary", disabled=bool(missing)):
    result = run_assessment(bundle, build_answers(profile, activity_level), source, days_used)
    db_call(store.save_assessment, result)                       # Stage 8
    st.toast("Assessment saved")

latest = db_call(store.get_latest_assessment)
if not latest:
    st.info("No saved assessment yet.")
    st.stop()

render_result(latest)                                            # Stage 9
st.caption(DISCLAIMER)

# ---- Stage 10: what-if (never saved) ---------------------------------------
st.divider()
st.subheader("What if…?")
st.write("Change some habits to see how the estimate would move. "
         "**Nothing in this section is saved.**")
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
    msg = (f"Most likely category would change from **{schema.CLASS_DISPLAY[a]}** to "
           f"**{schema.CLASS_DISPLAY[b]}**." if a != b else
           f"Most likely category stays **{schema.CLASS_DISPLAY[a]}** "
           f"({latest['probabilities'][a]:.0%} → {sim['probabilities'][a]:.0%}).")
    st.markdown(msg)
    prob_chart({"Saved result": latest["probabilities"], "What-if": sim["probabilities"]},
               height=360)
    render_factors(sim["top_factors"], b)
else:
    st.caption("Change any answer above to compare.")
