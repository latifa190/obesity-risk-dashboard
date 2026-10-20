import streamlit as st

import auth
import schema
from ui import db_call

store = auth.get_store()
st.title("Your profile")
st.write("These are the same questions the model was trained on. "
         "You can edit them any time; your past assessments keep the answers they used.")

current = db_call(store.get_profile) or {}


def pick(feature: str, key: str | None = None, question: str | None = None):
    opts = list(schema.OPTIONS[feature])
    val = current.get(key or feature)
    return st.selectbox(question or schema.QUESTIONS[feature], opts,
                        index=opts.index(val) if val in opts else None,
                        format_func=lambda c: schema.OPTIONS[feature][c],
                        placeholder="Choose an answer")


with st.form("profile"):
    st.subheader("About you")
    age = st.number_input(schema.QUESTIONS["age"], min_value=schema.AGE_MIN,
                          max_value=schema.AGE_MAX, step=1,
                          value=int(current["age"]) if current.get("age") else None,
                          placeholder=f"{schema.AGE_MIN}–{schema.AGE_MAX}")
    answers = {"age": age}
    for f in ["gender", "family_history"]:
        answers[f] = pick(f)
    st.subheader("Eating and drinking")
    for f in ["favc", "fcvc", "ncp", "caec", "ch2o", "calc"]:
        answers[f] = pick(f)
    st.subheader("Daily life")
    for f in ["smoke", "scc", "mtrans", "tue"]:
        answers[f] = pick(f)
    answers["usual_activity_level"] = pick(
        "faf", key="usual_activity_level",
        question=schema.QUESTIONS["faf"] + " (used when there isn't enough watch data)")
    submitted = st.form_submit_button("Save profile", type="primary")

if submitted:
    problems = schema.validate_answers(answers, schema.PROFILE_FEATURES)
    if answers["usual_activity_level"] is None:
        problems.append("Physical activity frequency is missing")
    if problems:
        st.error("Please complete: " + ", ".join(p.replace(" is missing", "") for p in problems))
    else:
        db_call(store.save_profile, answers)
        st.success("Profile saved.")
        st.page_link("app_pages/assessment.py", label="Go to your assessment →")
