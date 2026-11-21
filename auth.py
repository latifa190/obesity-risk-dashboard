"""
auth.py — the only place the app learns who the user is, plus the cached
shared resources (model, database engine).

user_id comes exclusively from the authenticated session (st.user, issued by
Google via st.login). Pages get data access through get_store(), which binds
storage.UserStore to that id.
"""
from __future__ import annotations

import streamlit as st
from streamlit.errors import StreamlitAuthError

import inference
import storage


# Safely retrieves configuration values, using defaults when secrets are unavailable.
def _secret(section: str, key: str, default=None):
    try:
        return st.secrets.get(section, {}).get(key, default)
    except Exception:  # no secrets.toml at all
        return default


def dev_auth_enabled() -> bool:
    """LOCAL DEVELOPMENT ONLY: lets you test without Google configured.
    Refuses to switch on when [auth] redirect_uri points at a deployed URL,
    so a mistaken dev_auth = true in the cloud secrets can't open test logins."""
    if not bool(_secret("app", "dev_auth", False)):
        return False
    redirect = str(_secret("auth", "redirect_uri", "") or "")
    return redirect == "" or redirect.startswith(("http://localhost", "http://127.0.0.1"))


def is_logged_in() -> bool:
    if dev_auth_enabled():
        return "dev_user" in st.session_state
    return bool(getattr(st.user, "is_logged_in", False))


def current_user_id() -> str | None:
    """Stable id from the verified identity: issuer-scoped 'sub' claim."""
    if dev_auth_enabled():
        u = st.session_state.get("dev_user")
        return f"dev:{u}" if u else None
    if not is_logged_in():
        return None
    sub = st.user.get("sub")
    return f"google:{sub}" if sub else None


DEV_USERS = ["test-user-a", "test-user-b", "test-physician"]


def current_email() -> str | None:
    """Verified email of the signed-in user (None if Google hasn't verified it)."""
    if dev_auth_enabled():
        u = st.session_state.get("dev_user")
        return f"{u}@example.com" if u else None
    if not is_logged_in() or not st.user.get("email_verified", False):
        return None
    email = st.user.get("email")
    return email.strip().lower() if isinstance(email, str) else None


def display_name() -> str:
    if dev_auth_enabled():
        return st.session_state.get("dev_user", "")
    return st.user.get("name") or st.user.get("email") or "there"


# Displays either Google sign-in or local developer login.
def login_screen() -> None:
    st.title("Personalized Obesity Risk Dashboard")
    st.write("Log in to answer a short lifestyle questionnaire, optionally add your "
             "Apple Watch activity, and see your saved risk assessments from any device.")
    if dev_auth_enabled():
        st.warning("Developer login is ON. Turn `dev_auth` off before deploying.")
        who = st.selectbox("Test account", DEV_USERS)
        if st.button("Continue as test user", type="primary"):
            st.session_state["dev_user"] = who
            st.rerun()
        return
    if st.button("Log in with Google", type="primary"):
        try:
            st.login("google")
        except StreamlitAuthError as e:
            # The message names the missing/invalid setting (never its value) and
            # shows up in the Streamlit Cloud logs.
            print(f"[auth] login misconfigured: {e}", flush=True)
            st.error("Sign-in isn't configured correctly. Please contact the team.")
    st.caption("No password is stored by this site — sign-in is handled by Google.")


def logout() -> None:
    if dev_auth_enabled():
        st.session_state.clear()
        st.rerun()
    else:
        st.logout()


@st.cache_resource(show_spinner="Loading model…")
def get_model() -> dict:
    """Loaded once per app lifetime (shared by all sessions, read-only)."""
    return inference.load_model()


@st.cache_resource(show_spinner=False)
# Creates and caches the database connection and initializes the tables.
def get_engine():
    url = _secret("database", "url")
    if not url:
        raise storage.StorageError("No database URL configured in secrets ([database] url).")
    engine = storage.make_engine(url)
    storage.init_db(engine)
    return engine



# Binds database access to the currently authenticated user's ID.
def get_store() -> storage.UserStore:
    uid = current_user_id()
    if not uid:
        st.stop()
    store = storage.UserStore(get_engine(), uid)
    return store


# -- Physician access -------------------------------------------------------
# A physician is a signed-in user whose VERIFIED email is on the allowlist in
# secrets ([app] physician_emails = ["dr@example.com"]). Being a physician
# shows no patient data by itself: PhysicianStore only returns patients who
# have an active share for that email.
def _physician_allowlist() -> set[str]:
    emails = _secret("app", "physician_emails", []) or []
    if isinstance(emails, str):
        emails = [emails]
    return {e.strip().lower() for e in emails if isinstance(e, str) and e.strip()}


def is_physician() -> bool:
    email = current_email()
    return bool(email and email in _physician_allowlist())


def get_physician_store() -> storage.PhysicianStore:
    if not is_physician():
        raise PermissionError("Physician access has not been authorized")
    return storage.PhysicianStore(get_engine(), current_user_id(), current_email())


# -- Phone link (automatic Apple Watch upload) --------------------------------
def phone_upload_config() -> dict | None:
    """Endpoint + public API key the iPhone Shortcut posts to, from secrets
    [phone_upload]. Returns None when the feature isn't configured."""
    url = str(_secret("phone_upload", "supabase_url", "") or "").strip().rstrip("/")
    if url.endswith("/rest/v1"):          # accept the Data API URL as well as the project URL
        url = url[: -len("/rest/v1")]
    key = str(_secret("phone_upload", "api_key", "") or "")
    if not url.startswith("https://") or not key:
        return None
    return {"endpoint": f"{url}/rest/v1/rpc/submit_activity", "api_key": key,
            "legacy_jwt_key": key.startswith("eyJ")}
