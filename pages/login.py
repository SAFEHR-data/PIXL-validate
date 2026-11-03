# Copyright (c) 2026 SAFEHR Data
"""Accept the two temporary demo accounts for the review app."""

import streamlit as st

USERS = {"dummy_user1", "dummy_user2"}

if st.session_state.get("authenticated"):
    st.switch_page("pages/setup.py")
else:
    st.title("PIXL Validate Login")
    with st.form("login"):
        username = st.text_input("Username").strip()
        st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login")
    if submitted:
        if username in USERS:
            st.session_state["authenticated"] = True
            st.session_state["validator"] = username
            st.switch_page("pages/setup.py")
        else:
            st.error("Invalid username.")
