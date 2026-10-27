import streamlit as st

import auth
from ui import db_call

store = auth.get_store()
st.title("Account & sharing")
st.write(f"Signed in as **{auth.display_name()}**.")
st.write(f"Stored: profile {'yes' if db_call(store.get_profile) else 'no'}, "
         f"{len(db_call(store.get_activity_days))} activity days, "
         f"{len(db_call(store.get_history))} assessments.")

# ---- Share with a physician ---------------------------------------------------
st.divider()
st.subheader("Share your results with a physician")
st.write("The physician signs in with Google using this email and can then see your saved "
         "assessments (category, probabilities, main factors, dates) and leave a short review "
         "note. They cannot see your raw watch data or change anything. You can revoke "
         "access at any time.")
with st.form("share", clear_on_submit=True):
    email = st.text_input("Physician's email")
    label = st.text_input("Name shown to the physician", value=auth.display_name(), max_chars=120)
    if st.form_submit_button("Share"):
        try:
            db_call(store.share_with_physician, email, label)
            st.success(f"Shared with {email.strip().lower()}.")
        except ValueError as e:
            st.error(str(e))

shares = db_call(store.get_shares)
if not shares:
    st.caption("You haven't shared your results with anyone.")
for sh in shares:
    c1, c2 = st.columns([4, 1])
    c1.write(f"**{sh['physician_email']}** · since {sh['created_at']:%d %b %Y}")
    if c2.button("Revoke", key=f"revoke_{sh['id']}"):
        db_call(store.revoke_share, sh["id"])
        st.rerun()

# ---- Delete account -----------------------------------------------------------
st.divider()
st.subheader("Delete my account and data")
st.write("This permanently removes your profile, activity days, every saved assessment, "
         "your physician shares and any physician notes.")
sure = st.checkbox("I understand this can't be undone")
typed = st.text_input("Type DELETE to confirm")
if st.button("Delete my account and data", type="primary", disabled=not (sure and typed == "DELETE")):
    db_call(store.delete_account)
    st.success("Your data has been deleted.")
    auth.logout()
