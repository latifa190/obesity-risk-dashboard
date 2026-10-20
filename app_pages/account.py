import streamlit as st

import auth
from ui import db_call

store = auth.get_store()
st.title("Account & data")
st.write(f"Signed in as **{auth.display_name()}**.")
st.write(f"Stored: profile {'yes' if db_call(store.get_profile) else 'no'}, "
         f"{len(db_call(store.get_activity_days))} activity days, "
         f"{len(db_call(store.get_history))} assessments.")

st.divider()
st.subheader("Delete my account and data")
st.write("This permanently removes your profile, activity days and every saved assessment.")
sure = st.checkbox("I understand this can't be undone")
typed = st.text_input("Type DELETE to confirm")
if st.button("Delete my account and data", type="primary", disabled=not (sure and typed == "DELETE")):
    db_call(store.delete_account)
    st.success("Your data has been deleted.")
    auth.logout()
