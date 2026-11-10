# Copyright (c) 2026 SAFEHR Data
"""Track the signed-in reviewer for local and single sign-on accounts."""

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError


def oidc_configured() -> bool:
    """Report whether Streamlit has an `[auth]` identity provider configured."""
    try:
        return bool(st.secrets.get("auth"))
    except FileNotFoundError, StreamlitSecretNotFoundError:
        return False


def start_session(validator: str, method: str) -> None:
    """Record who is reviewing; the validator name is stored with each decision."""
    st.session_state["authenticated"] = True
    st.session_state["validator"] = validator
    st.session_state["auth_method"] = method


def sign_out() -> None:
    """Forget the reviewer and end any single sign-on session."""
    method = st.session_state.get("auth_method")
    st.session_state.clear()
    if method == "oidc":
        st.logout()
