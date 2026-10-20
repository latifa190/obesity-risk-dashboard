import streamlit as st

import auth
import uae_context
from ui import db_call

store = auth.get_store()
st.title("UAE context")
st.write("Published UAE obesity prevalence for people like you. This is shown **next to** "
         "your result for context only — it is never combined with the model's estimate.")

profile = db_call(store.get_profile) or {}
age = profile.get("age")
default_band = 0
if age:
    default_band = 0 if age < 30 else 1 if age < 45 else 2 if age < 60 else 3
gender_default = {0: 0, 1: 1}.get(profile.get("gender"), 2)

c1, c2, c3 = st.columns(3)
band = c1.selectbox("Age band", uae_context.AGE_BANDS, index=default_band)
gender = c2.selectbox("Gender", uae_context.GENDERS, index=gender_default)
nat = c3.selectbox("Nationality group", uae_context.NATIONALITY_GROUPS, index=2)

hit = uae_context.lookup(band, gender, nat)
if hit is None:
    st.info("UAE reference figures haven't been added yet (data/uae_context.csv).")
else:
    st.metric("Obesity prevalence", f"{hit['prevalence_pct']:.1f}%")
    m = hit["matched_on"]
    st.caption(f"Group: age {m['age_band']}, {m['gender']}, {m['nationality_group']} · "
               f"Source: {hit.get('source') or '—'} ({hit.get('year') or 'n.d.'})")
