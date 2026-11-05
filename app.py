# Copyright (c) 2026 SAFEHR Data
"""Entry point for the PIXL Validate dashboard."""

import streamlit as st

st.set_page_config(page_title="PIXL Validate", layout="wide")
st.navigation(
    [
        st.Page("pages/login.py", title="Login", icon=":material/login:"),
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
    ],
).run()
