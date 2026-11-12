# Copyright (c) 2026 SAFEHR Data
"""Entry point for the PIXL Validate dashboard."""

import streamlit as st

from pixl_validate.session import set_flash, sign_out, sso_enabled

st.set_page_config(page_title="PIXL Validate", layout="wide")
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
    ],
).run()
