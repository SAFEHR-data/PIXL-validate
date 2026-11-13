# Copyright (c) 2026 SAFEHR Data
"""Let a signed-in reviewer with a local account change their password."""

import sqlite3

import streamlit as st

from pixl_validate import auth
from pixl_validate.session import set_flash, show_flash

if not st.session_state.get("authenticated"):
    set_flash("Please sign in to continue.", level="info")
    st.switch_page("pages/login.py")

st.title("Account")
show_flash()
st.write(f"Signed in as **{st.session_state['validator']}**.")
if st.session_state.get("auth_method") not in {"local", "admin"}:
    st.info("Your password is managed by your single sign-on provider.")
    st.stop()

with st.form("change_password", clear_on_submit=True):
    current = st.text_input("Current password", type="password")
    new = st.text_input("New password", type="password")
    confirm = st.text_input("Confirm new password", type="password")
    submitted = st.form_submit_button("Change password")
if submitted:
    try:
        if new != confirm:
            msg = "Passwords do not match."
            raise auth.AuthError(msg)  # noqa: TRY301 - Shown with other errors.
        auth.change_password(
            auth.admin_database()
            if st.session_state["auth_method"] == "admin"
            else auth.auth_database(),
            st.session_state["validator"],
            current,
            new,
        )
    except auth.AuthError as exc:
        st.error(str(exc))
    except sqlite3.Error:
        st.error("Password change is unavailable.")
    else:
        database = (
            auth.admin_database()
            if st.session_state["auth_method"] == "admin"
            else auth.auth_database()
        )
        st.session_state["account_marker"] = auth.account_marker(
            database, st.session_state["validator"]
        )
        st.success("Password changed.")
