"""
auth.py — the only place the app learns who the user is, plus the cached
shared resources (model, database engine).

user_id comes exclusively from the authenticated session (st.user, issued by
Google via st.login). Pages get data access through get_store(), which binds
storage.UserStore to that id.
"""
from __future__ import annotations

import streamlit as st

import inference
import storage


def _secret(section: str, key: str, default=None):
    try:
        return st.secrets.get(section, {}).get(key, default)
    except Exception:  # no secrets.toml at all
        return default


def dev_auth_enabled() -> bool:
    """LOCAL DEVELOPMENT ONLY: lets you test without Google configured.
    Must never be enabled in the deployed app's secrets."""
    return bool(_secret("app", "dev_auth", False))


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


def display_name() -> str:
    if dev_auth_enabled():
        return st.session_state.get("dev_user", "")
    return st.user.get("name") or st.user.get("email") or "there"


def login_screen() -> None:
    st.title("Personalized Obesity Risk Dashboard")
    st.write("Log in to answer a short lifestyle questionnaire, optionally add your "
             "Apple Watch activity, and see your saved risk assessments from any device.")
    if dev_auth_enabled():
        st.warning("Developer login is ON. Turn `dev_auth` off before deploying.")
        who = st.selectbox("Test account", ["test-user-a", "test-user-b"])
        if st.button("Continue as test user", type="primary"):
            st.session_state["dev_user"] = who
            st.rerun()
        return
    if st.button("Log in with Google", type="primary"):
        try:
            st.login("google")
        except Exception:
            st.error("We can't log you in right now. Please try again in a moment.")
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
def get_engine():
    url = _secret("database", "url")
    if not url:
        raise storage.StorageError("No database URL configured in secrets ([database] url).")
    engine = storage.make_engine(url)
    storage.init_db(engine)
    return engine


def get_store() -> storage.UserStore:
    uid = current_user_id()
    if not uid:
        st.stop()
    store = storage.UserStore(get_engine(), uid)
    return store
