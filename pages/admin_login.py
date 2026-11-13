# Copyright (c) 2026 SAFEHR Data
"""Authenticate an administrator using the separate administrator database."""

import sqlite3

import streamlit as st

from pixl_validate import auth
from pixl_validate.session import set_flash, show_flash, start_session

if st.session_state.get("authenticated"):
    st.info("Sign out before switching accounts.")
    st.stop()

st.title("Administrator login")
show_flash()
with st.form("admin_login"):
    username = st.text_input("Administrator username")
    password = st.text_input("Administrator password", type="password")
    submitted = st.form_submit_button("Log in as administrator")
if submitted:
    try:
        name = auth.authenticate(auth.admin_database(), username, password)
        start_session(name, "admin")
    except auth.AuthError as exc:
        st.error(str(exc))
    except sqlite3.Error, OSError:
        st.error("Administrator login is unavailable.")
    else:
        set_flash(f"Signed in as administrator {name}.")
        st.switch_page("pages/admin.py")
