# Copyright (c) 2026 SAFEHR Data
"""Collect reviewer details before entering the review page."""

import streamlit as st

st.title("PIXL Validate")
with st.form("reviewer"):
    validator = st.text_input(
        "Validator name",
        value=st.session_state.get("validator", ""),
    ).strip()
    submitted = st.form_submit_button("Start reviewing")

if submitted:
    if validator:
        st.session_state["validator"] = validator
        st.switch_page("pages/review.py")
    else:
        st.error("Enter your name to start reviewing.")
