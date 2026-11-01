import streamlit as st

import auth
import schema
from ui import db_call

store = auth.get_store()
st.title("Your questionnaire")
st.write("Answer these questions about your **usual** habits. They are the same questions used in "
         "the survey the model learned from, so answer as closely as you can. You can change your "
         "answers at any time; results you already saved keep the answers they used.")

current = db_call(store.get_profile) or {}


def pick(feature: str, key: str | None = None):
    opts = list(schema.OPTIONS[feature])
    val = current.get(key or feature)
    return st.selectbox(schema.QUESTIONS[feature], opts,
                        index=opts.index(val) if val in opts else None,
                        format_func=lambda c: schema.OPTIONS[feature][c],
                        placeholder="Choose an answer",
                        key=f"q_{key or feature}")


def note(feature: str):
    if schema.QUESTION_HELP[feature]:
        st.caption(schema.QUESTION_HELP[feature])


with st.form("profile"):
    st.subheader("About you")
    age = st.number_input(schema.QUESTIONS["age"], min_value=schema.AGE_MIN,
                          max_value=schema.AGE_MAX, step=1,
                          value=int(current["age"]) if current.get("age") else None,
                          placeholder=f"{schema.AGE_MIN} to {schema.AGE_MAX}")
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
    st.info("**About this question and your Apple Watch.** The model has one question about "
            "activity: how many days a week you exercise. Your answer here is used for your "
            "first assessments. If you add Apple Watch data, the Watch answers this same "
            "question for you once it has 7 days of data (it counts the days with 30 minutes or "
            "more of exercise). Steps are not a separate question: they are only used to check "
            "that you wore the Watch that day.")
    submitted = st.form_submit_button("Save my answers", type="primary")

if submitted:
    problems = schema.validate_answers(answers, schema.PROFILE_FEATURES)
    if answers["usual_activity_level"] is None:
        problems.append(f"{schema.DISPLAY_NAMES['faf']} is missing")
    if problems:
        st.error("Please answer: " + ", ".join(p.replace(" is missing", "") for p in problems))
    else:
        db_call(store.save_profile, answers)
        st.success("Your answers are saved.")
        st.page_link("app_pages/assessment.py", label="Get your assessment →")
