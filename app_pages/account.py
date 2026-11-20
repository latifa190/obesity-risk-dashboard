"""app_pages/account.py — storage summary, physician sharing, the iPhone link code, and account
deletion.

Every action on this page calls storage.py through UserStore; the page holds no logic of its own.
"""
import streamlit as st

import auth
from ui import db_call, local_time

store = auth.get_store()
st.title("Account & sharing")
st.write(f"Signed in as **{auth.display_name()}**.")
def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


st.write(f"Stored: questionnaire {'yes' if db_call(store.get_profile) else 'no'}, "
         f"{_count(len(db_call(store.get_activity_days)), 'activity day', 'activity days')}, "
         f"{_count(len(db_call(store.get_history)), 'assessment', 'assessments')}, "
         f"{_count(len(db_call(store.get_weights)), 'weigh-in', 'weigh-ins')}.")

# ---- Share with a physician ---------------------------------------------------
st.divider()
st.subheader("Share your results with a physician")
st.write("The physician signs in with Google using this email and can then see your saved "
         "assessments (the estimate and its likely range, the inputs that raised or lowered it, and "
         "dates) and leave a short review "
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

# ---- Phone link (automatic Apple Watch upload) ---------------------------------
st.divider()
st.subheader("Connect your iPhone (automatic Watch upload)")
cfg = auth.phone_upload_config()
if cfg is None:
    st.caption("Automatic upload isn't set up on this server yet. You can still upload "
               "your file on the Apple Watch activity page.")
else:
    st.write("Your iPhone Shortcut can send your steps and exercise minutes here every day, "
             "so you don't have to upload a file. The code below links the Shortcut to **your** "
             "account only. Anyone with the code can add activity to your account, so keep it "
             "private, and click **Disconnect** if your phone is lost.")
    link = db_call(store.get_phone_link)
    if link:
        last = (local_time(link["last_used_at"]) if link["last_used_at"]
                else "not yet")
        st.success(f"iPhone connected since {link['created_at']:%d %b %Y}. "
                   f"Last automatic upload: {last}.")
    new_code = st.session_state.pop("_new_phone_code", None)
    if new_code:
        st.warning("Copy these into your Shortcut now. The code is shown only once; "
                   "if you lose it, create a new one.")
        st.caption("1. URL (Get Contents of URL)")
        st.code(cfg["endpoint"], language=None)
        st.caption("2. Header **apikey** (public project key)")
        st.code(cfg["api_key"], language=None)
        if cfg["legacy_jwt_key"]:
            st.caption("Also add header **Authorization** with this value:")
            st.code(f"Bearer {cfg['api_key']}", language=None)
        st.caption("3. JSON field **p_token** (your private phone link code)")
        st.code(new_code, language=None)
    c1, c2 = st.columns(2)
    label = "Create a new code" if link else "Create phone link code"
    if c1.button(label, help="Creating a new code stops any old code from working."):
        st.session_state["_new_phone_code"] = db_call(store.create_phone_token)
        st.rerun()
    if link and c2.button("Disconnect iPhone"):
        db_call(store.revoke_phone_token)
        st.rerun()

# ---- Delete account -----------------------------------------------------------
st.divider()
st.subheader("Delete my account and data")
st.write("This permanently removes your questionnaire answers, activity days, every saved assessment, "
         "your height and weigh-ins, your physician shares, any physician notes and your iPhone link. "
         "Questionnaire answers cannot be edited once saved, so this is also the way to start again "
         "with new answers.")
sure = st.checkbox("I understand this can't be undone")
typed = st.text_input("Type DELETE to confirm")
if st.button("Delete my account and data", type="primary", disabled=not (sure and typed == "DELETE")):
    db_call(store.delete_account)
    st.success("Your data has been deleted.")
    auth.logout()
