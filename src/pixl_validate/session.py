# Copyright (c) 2026 SAFEHR Data
"""Track the signed-in reviewer for local and single sign-on accounts."""

import os
from typing import Literal

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from pixl_validate import auth


def sso_enabled() -> bool:
    """Enable the retained single sign-on integration only by explicit opt-in."""
    return os.environ.get("ENABLE_SSO", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def oidc_configured() -> bool:
    """Report whether Streamlit has an `[auth]` identity provider configured."""
    try:
        return bool(st.secrets.get("auth"))
    except FileNotFoundError, StreamlitSecretNotFoundError:
        return False


def start_session(validator: str, method: str) -> None:
    """Record who is reviewing; the validator name is stored with each decision."""
    if method in {"local", "admin"}:
        database = auth.admin_database() if method == "admin" else auth.auth_database()
        marker = auth.account_marker(database, validator)
        if marker is None:
            msg = "Account no longer exists."
            raise auth.AuthError(msg)
        st.session_state["account_marker"] = marker
    st.session_state["authenticated"] = True
    st.session_state["validator"] = validator
    st.session_state["auth_method"] = method


def set_flash(message: str, level: Literal["info", "success"] = "success") -> None:
    """Queue a one-time message to show after the next page transition."""
    if "flash_message" not in st.session_state:
        st.session_state["flash_message"] = message
        st.session_state["flash_level"] = level


def show_flash() -> None:
    """Display and clear a queued page-transition message."""
    message = st.session_state.pop("flash_message", None)
    level = st.session_state.pop("flash_level", "success")
    if message:
        if level == "info":
            st.info(message)
        else:
            st.success(message)


def sign_out() -> None:
    """Forget the reviewer and end any single sign-on session."""
    method = st.session_state.get("auth_method")
    st.session_state.clear()
    set_flash("You have been signed out.", level="info")
    if method == "oidc":
        st.logout()
