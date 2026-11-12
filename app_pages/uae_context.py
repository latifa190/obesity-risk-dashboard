import streamlit as st

import auth
import uae_context
from ui import db_call, stat_card

store = auth.get_store()
st.title("Obesity in the UAE")
st.write("How common obesity is among people in the UAE who are similar to you, from official "
         "statistics. This is shown **for context only**: it is about the population, not about "
         "you, and it is never mixed into your own result.")

profile = db_call(store.get_profile) or {}
age = profile.get("age")
default_band = 0
if age:
    default_band = 0 if age < 30 else 1 if age < 45 else 2 if age < 60 else 3
gender_default = {0: 0, 1: 1}.get(profile.get("gender"), 2)

c1, c2, c3 = st.columns(3)
band = c1.selectbox("Age group", uae_context.AGE_BANDS, index=default_band)
gender = c2.selectbox("Gender", uae_context.GENDERS, index=gender_default)
nat = c3.selectbox("Nationality", uae_context.NATIONALITY_GROUPS, index=2)

hit = uae_context.lookup(band, gender, nat)
if hit is None:
    st.info("UAE figures haven't been added yet.")
else:
    m = hit["matched_on"]
    pct = hit["prevalence_pct"]
    who = {"Female": "women", "Male": "men"}.get(m["gender"], "people")
    group = f"{who} aged {m['age_band']}"
    if m["nationality_group"] != "All":
        group += f", {m['nationality_group']}"
    stat_card("People in this group who have obesity", f"{pct:.1f}%",
              f"About {round(pct / 10)} in every 10 {group}." if pct >= 10
              else f"About {round(pct)} in every 100 {group}.")
    st.caption("These national figures count obesity (BMI of 30 or more). Your assessment uses a lower "
               "threshold (BMI of 25 or more, which also includes overweight), so the two numbers are not "
               "directly comparable.")
    st.caption(f"Source: {hit.get('source') or 'not given'} "
               f"({hit.get('year') or 'no date'}).")
