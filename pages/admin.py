# Copyright (c) 2026 SAFEHR Data
"""Manage accounts as an authenticated administrator."""

import sqlite3

import streamlit as st

from pixl_validate import auth
from pixl_validate.session import show_flash

if (
    not st.session_state.get("authenticated")
    or st.session_state.get("auth_method") != "admin"
):
    st.error("Administrator access is required.")
    st.stop()

st.title("Manage users")
show_flash()
database = auth.auth_database()
with st.form("create_reviewer", clear_on_submit=True):
    account_type = st.radio("Account type", ["Reviewer", "Administrator"])
    username = st.text_input("Username")
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")
    confirmation = st.text_input("Confirm password", type="password")
    create = st.form_submit_button("Create user")
if create:
    try:
        if password != confirmation:
            msg = "Passwords do not match."
            raise auth.AuthError(msg)  # noqa: TRY301 - Display with other account errors.
        account_database = (
            auth.admin_database() if account_type == "Administrator" else database
        )
        name = auth.provision_user(
            account_database, username=username, email=email, password=password
        )
    except auth.AuthError as exc:
        st.error(str(exc))
    except sqlite3.Error, OSError:
        st.error("Could not create the user.")
    else:
        st.success(f"Account created for {name}.")

try:
    users = auth.list_users(database)
except sqlite3.Error, OSError:
    st.error("Could not load user accounts.")
    st.stop()

st.subheader("Existing users")
if not users:
    st.info("No reviewer accounts exist.")
else:
    st.dataframe(
        [{"Username": name, "Email": email} for name, email in users],
        hide_index=True,
        width="stretch",
    )

st.subheader("Delete a user")
if users:
    with st.form("delete_reviewer"):
        target = st.selectbox("User", [name for name, _ in users])
        confirm = st.checkbox("I understand this deletes the account.")
        delete = st.form_submit_button("Delete user")
    if delete and target:
        if not confirm:
            st.error("Confirm the deletion before continuing.")
        else:
            try:
                auth.delete_user(database, target)
            except auth.AuthError as exc:
                st.error(str(exc))
            except sqlite3.Error, OSError:
                st.error("Could not delete the user.")
            else:
                st.success(f"Account deleted for {target}.")
