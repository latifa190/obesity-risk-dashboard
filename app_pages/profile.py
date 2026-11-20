"""app_pages/profile.py — the one-time, 14-question questionnaire (schema.py).

Answers can only be submitted once: a second save raises storage.ProfileLockedError and changes
nothing. After saving, this page only displays the stored answers (show_saved) and links onward.
"""
import streamlit as st

import auth
import schema
import storage
from ui import db_call, local_time

store = auth.get_store()
st.title("Your questionnaire")

current = db_call(store.get_profile)


def show_saved(profile: dict) -> None:
    """Read-only view of the saved answers. The questionnaire can only be submitted once."""
    st.success("Your questionnaire is saved." + (f" Saved {local_time(profile['last_edited'])}."
                                                    if profile.get("last_edited") else ""))
    st.write("Your answers are final and cannot be changed, so your results always refer to the "
             "same questionnaire. Your assessment uses your age, gender, family history and "
             "activity; the other answers are compared with health guidance on the assessment page.")
    rows = [("About you", "age", "Age", f"{int(profile['age'])}" if profile.get("age") is not None else "—")]
    sections = [("About you", ["gender", "family_history"]),
                ("Eating and drinking", ["favc", "fcvc", "ncp", "caec", "ch2o", "calc"]),
                ("Daily life", ["smoke", "scc", "mtrans", "tue"])]
    for section, feats in sections:
        for f in feats:
            v = profile.get(f)
            rows.append((section, f, schema.DISPLAY_NAMES[f], schema.label_for(f, v) if v is not None else "—"))
    rows.append(("Exercise", "faf", schema.DISPLAY_NAMES["faf"],
                 schema.label_for("faf", profile.get("usual_activity_level"))))
    import pandas as pd
    st.table(pd.DataFrame([{"Section": r[0], "Question": r[2], "Your answer": r[3]} for r in rows])
             .set_index("Section"))
    st.caption("Apple Watch data can replace the exercise answer for an assessment, and you can choose a "
               "different exercise level on the assessment page; this saved answer itself stays the same. "
               "To start again with new answers, delete your account on the Account & sharing page.")
    st.page_link("app_pages/assessment.py", label="Go to your assessment →")


if current:
    just = st.session_state.pop("questionnaire_just_saved", None)
    if just is True:
        st.toast("Questionnaire saved")
    elif just is False:
        st.info("Your questionnaire had already been saved, so nothing was changed.")
    show_saved(current)
    st.stop()

st.write("Answer these questions about your usual habits. **You can submit the questionnaire once**: "
         "please check your answers before saving. The estimate uses your age, gender, family history "
         "and activity; the other answers are compared with health guidance.")


def pick(feature: str, key: str | None = None):
    opts = list(schema.OPTIONS[feature])
    return st.selectbox(schema.QUESTIONS[feature], opts, index=None,
                        format_func=lambda c: schema.OPTIONS[feature][c],
                        placeholder="Choose an answer", key=f"q_{key or feature}")


def note(feature: str):
    if schema.QUESTION_HELP[feature]:
        st.caption(schema.QUESTION_HELP[feature])


with st.form("profile"):
    st.subheader("About you")
    age = st.number_input(schema.QUESTIONS["age"], min_value=storage.APP_AGE_MIN, max_value=storage.APP_AGE_MAX,
                          step=1, value=None, placeholder=f"{storage.APP_AGE_MIN} to {storage.APP_AGE_MAX}")
    st.caption(f"This dashboard is for adults aged {storage.APP_AGE_MIN} to {storage.APP_AGE_MAX}, the ages "
               "the research model covers.")
    answers = {"age": age}
    for f in ["gender", "family_history"]:
        answers[f] = pick(f)
        note(f)

    st.subheader("Eating and drinking")
    for f in ["favc", "fcvc", "ncp", "caec", "ch2o", "calc"]:
        answers[f] = pick(f)
        note(f)

    st.subheader("Daily life")
    for f in ["smoke", "scc", "mtrans", "tue"]:
        answers[f] = pick(f)
        note(f)

    st.subheader("Exercise")
    answers["usual_activity_level"] = pick("faf", key="usual_activity_level")
    note("faf")
    st.info("**About this question and your Apple Watch.** If you add Apple Watch data, the Watch can answer "
            "this question for an assessment once it has 7 days of data (it counts days with 30 minutes or "
            "more of exercise). The Watch only counts exercise while it is worn and at a brisk pace, so you "
            "can always choose your own answer on the assessment page.")
    confirm = st.checkbox("I have checked my answers. I understand they cannot be changed after saving.")
    submitted = st.form_submit_button("Save my answers", type="primary")

if submitted:
    problems = schema.validate_answers(answers, schema.PROFILE_FEATURES)
    if answers["usual_activity_level"] is None:
        problems.append(f"{schema.DISPLAY_NAMES['faf']} is missing")
    if problems:
        st.error("Please answer: " + ", ".join(p.replace(" is missing", "") for p in problems))
    elif not confirm:
        st.warning("Please tick the box to confirm your answers before saving.")
    else:
        try:
            store.save_profile(answers)
            st.session_state["questionnaire_just_saved"] = True
        except storage.ProfileLockedError:
            st.session_state["questionnaire_just_saved"] = False   # e.g. a second click: nothing changed
        except schema.SchemaError as exc:
            st.error(f"Some answers are not valid: {exc}")
            st.stop()
        except storage.StorageError:
            st.error("We couldn't reach the database just now. Nothing was saved — please try again in a moment.")
            st.stop()
        st.rerun()
