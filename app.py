# Copyright (c) 2026 SAFEHR Data
"""Entry point for the PIXL Validate dashboard."""

import sqlite3

import streamlit as st

from pixl_validate import auth
from pixl_validate.session import set_flash, sign_out, sso_enabled

st.set_page_config(page_title="PIXL Validate", layout="wide")
if st.session_state.get("authenticated") and st.session_state.get("auth_method") in {
    "local",
    "admin",
}:
    try:
        database = (
            auth.admin_database()
            if st.session_state["auth_method"] == "admin"
            else auth.auth_database()
        )
        marker = auth.account_marker(database, st.session_state["validator"])
    except auth.AuthError, sqlite3.Error, OSError:
        st.error("Could not verify your account. Contact an administrator.")
        st.stop()
    if marker is None or marker != st.session_state.get("account_marker"):
        st.session_state.clear()
        set_flash("Your account is no longer active. Please sign in again.", "info")
if st.session_state.get("auth_method") == "oidc" and not sso_enabled():
    st.session_state.clear()
    set_flash(
        "Single sign-on is disabled. Please sign in with a local account.", "info"
    )
if st.session_state.get("authenticated"):
    with st.sidebar:
        st.caption(f"Signed in as {st.session_state['validator']}")
        st.button("Log out", on_click=sign_out)
st.navigation(
    [
        st.Page("pages/login.py", title="Login", icon=":material/login:"),
        st.Page(
            "pages/admin_login.py",
            title="Admin login",
            icon=":material/admin_panel_settings:",
        ),
        st.Page(
            "pages/setup.py",
            title="Setup",
            icon=":material/person:",
        ),
        st.Page(
            "pages/review.py",
            title="Review",
            icon=":material/rate_review:",
        ),
        st.Page(
            "pages/summary.py",
            title="Summary",
            icon=":material/assessment:",
        ),
        st.Page(
            "pages/account.py",
            title="Account",
            icon=":material/manage_accounts:",
        ),
        st.Page("pages/admin.py", title="Manage users", icon=":material/group:"),
    ],
).run()
