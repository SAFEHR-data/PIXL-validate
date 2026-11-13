# Copyright (c) 2026 SAFEHR Data
"""Sign in with single sign-on or a local account, or create a local account."""

import os
import sqlite3

import streamlit as st

from pixl_validate import auth
from pixl_validate.session import (
    oidc_configured,
    set_flash,
    show_flash,
    sso_enabled,
    start_session,
)

if st.session_state.get("authenticated"):
    set_flash("You are already signed in.", level="info")
    st.switch_page("pages/setup.py")

st.title("PIXL Validate")
show_flash()
sso = sso_enabled() and oidc_configured()
local = auth.local_auth_enabled()
if not sso and not local:
    st.error("No sign-in method is configured. Contact an administrator.")
    st.stop()

if sso:
    if st.user.get("is_logged_in"):
        sso_email = str(st.user.get("email") or "")
        if auth.oidc_identity_allowed(
            sso_email,
            os.environ.get("OIDC_ALLOWED_DOMAINS", ""),
            os.environ.get("OIDC_ALLOWED_EMAILS", ""),
        ):
            start_session(sso_email, "oidc")
            set_flash(f"Signed in as {sso_email}.")
            st.switch_page("pages/setup.py")
        st.error(f"{sso_email or 'This account'} is not authorised to use this app.")
        st.button("Sign in with a different account", on_click=st.logout)
    else:
        st.button("Sign in with single sign-on", type="primary", on_click=st.login)

if local:
    database = auth.auth_database()
    login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
    with login_tab, st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in")
    if submitted:
        try:
            name = auth.authenticate(database, username, password)
            start_session(name, "local")
        except auth.AuthError as exc:
            with login_tab:
                st.error(str(exc))
        except sqlite3.Error, OSError:
            with login_tab:
                st.error("Login is unavailable.")
        else:
            set_flash(f"Signed in as {name}.")
            st.switch_page("pages/setup.py")
    with signup_tab:
        if not auth.signup_invite_code():
            st.info("Signup is disabled. Ask an administrator for an account.")
        else:
            with st.form("signup"):
                new_username = st.text_input("Choose a username")
                email = st.text_input("Email")
                new_password = st.text_input(
                    "Choose a password",
                    type="password",
                    help=f"At least {auth.MIN_PASSWORD_LENGTH} characters, with "
                    "letters and a digit or symbol.",
                )
                confirm = st.text_input("Confirm password", type="password")
                invite = st.text_input("Invite code", type="password")
                created = st.form_submit_button("Create account")
            if created:
                try:
                    if new_password != confirm:
                        msg = "Passwords do not match."
                        raise auth.AuthError(msg)  # noqa: TRY301 - Shown with other signup errors.
                    name = auth.create_user(
                        database,
                        username=new_username,
                        email=email,
                        password=new_password,
                        invite_code=invite,
                        expected_invite_code=auth.signup_invite_code(),
                    )
                    start_session(name, "local")
                except auth.AuthError as exc:
                    st.error(str(exc))
                except sqlite3.Error, OSError:
                    st.error("Signup is unavailable.")
                else:
                    set_flash(f"Account created. Signed in as {name}.")
                    st.switch_page("pages/setup.py")
