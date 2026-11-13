# Copyright (c) 2026 SAFEHR Data
"""Verify administrator-only reviewer account management."""

import sqlite3
import sys
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from pixl_validate import auth, create_user
from tests.test_support import APP, PASSWORD, authenticated_app


def admin_login() -> AppTest:
    """Provision and sign in an administrator."""
    auth.provision_user(
        auth.admin_database(),
        username="admin",
        email="admin@example.org",
        password=PASSWORD,
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.switch_page("pages/admin_login.py").run()
    app.text_input[0].input("admin")
    app.text_input[1].input(PASSWORD)
    app.button[0].click().run()
    return app.switch_page("pages/admin.py").run()


def test_admin_create_delete_and_revoke() -> None:
    """Admins create users, and deletion revokes an existing reviewer's session."""
    admin = admin_login()
    assert admin.session_state["auth_method"] == "admin"
    for field, value in zip(
        admin.text_input,
        ["reviewer", "reviewer@example.org", PASSWORD, PASSWORD],
        strict=True,
    ):
        field.input(value)
    admin.button[0].click().run()
    assert any("Account created" in item.value for item in admin.success)

    reviewer = AppTest.from_file(str(APP), default_timeout=10).run()
    reviewer.text_input[0].input("reviewer")
    reviewer.text_input[1].input(PASSWORD)
    reviewer.button[0].click().run()
    assert reviewer.session_state["validator"] == "reviewer"
    marker = reviewer.session_state["account_marker"]

    admin.checkbox[0].check()
    admin.button[1].click().run()
    assert any("Account deleted" in item.value for item in admin.success)
    assert auth.account_marker(auth.auth_database(), "reviewer") is None
    revoked = AppTest.from_file(str(APP), default_timeout=10)
    revoked.session_state["authenticated"] = True
    revoked.session_state["validator"] = "reviewer"
    revoked.session_state["auth_method"] = "local"
    revoked.session_state["account_marker"] = marker
    revoked.run()
    assert "authenticated" not in revoked.session_state
    with pytest.raises(auth.AuthError):
        auth.authenticate(auth.auth_database(), "reviewer", PASSWORD)


def test_admin_lists_existing_users() -> None:
    """The administrator page shows usernames and emails in a table."""
    auth.provision_user(
        auth.auth_database(),
        username="reviewer",
        email="reviewer@example.org",
        password=PASSWORD,
    )
    app = admin_login()
    assert len(app.dataframe) == 1
    table = app.dataframe[0].value
    assert table["Username"].to_list() == ["reviewer"]
    assert table["Email"].to_list() == ["reviewer@example.org"]


def test_admin_can_create_another_administrator() -> None:
    """New administrators can sign in without creating a reviewer account."""
    app = admin_login()
    app.radio[0].set_value("Administrator")
    for field, value in zip(
        app.text_input,
        ["other-admin", "other-admin@example.org", PASSWORD, PASSWORD],
        strict=True,
    ):
        field.input(value)
    app.button[0].click().run()
    assert any("Account created" in item.value for item in app.success)
    assert auth.account_marker(auth.auth_database(), "other-admin") is None

    new_admin = AppTest.from_file(str(APP), default_timeout=10).run()
    new_admin.switch_page("pages/admin_login.py").run()
    new_admin.text_input[0].input("other-admin")
    new_admin.text_input[1].input(PASSWORD)
    new_admin.button[0].click().run()
    assert new_admin.session_state["auth_method"] == "admin"
    new_admin.switch_page("pages/admin.py").run()
    assert not new_admin.exception
    assert not new_admin.error


def test_duplicate_administrator_is_rejected() -> None:
    """Creating an existing administrator must not replace their credentials."""
    app = admin_login()
    app.radio[0].set_value("Administrator")
    for field, value in zip(
        app.text_input,
        ["admin", "another@example.org", PASSWORD, PASSWORD],
        strict=True,
    ):
        field.input(value)
    app.button[0].click().run()
    assert any("already registered" in item.value for item in app.error)
    assert auth.authenticate(auth.admin_database(), "admin", PASSWORD) == "admin"


def test_reviewer_cannot_manage_users() -> None:
    """An authenticated reviewer cannot access the administrator page."""
    app = authenticated_app()
    app.switch_page("pages/admin.py").run()
    assert app.error[0].value == "Administrator access is required."
    assert not app.text_input


def test_delete_requires_confirmation() -> None:
    """Accidental deletion attempts leave the user account intact."""
    app = admin_login()
    auth.provision_user(
        auth.auth_database(),
        username="reviewer",
        email="reviewer@example.org",
        password=PASSWORD,
    )
    app.run()
    app.button[1].click().run()
    assert "Confirm the deletion" in app.error[0].value
    assert auth.authenticate(auth.auth_database(), "reviewer", PASSWORD) == "reviewer"


def test_missing_account_during_login(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail closed if an account disappears during login."""
    auth.provision_user(
        auth.auth_database(),
        username="reviewer",
        email="reviewer@example.org",
        password=PASSWORD,
    )
    monkeypatch.setattr(auth, "account_marker", lambda *_: None)
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.text_input[0].input("reviewer")
    app.text_input[1].input(PASSWORD)
    app.button[0].click().run()
    assert "Account no longer exists" in app.error[0].value
    assert "authenticated" not in app.session_state


def test_missing_database_has_no_account_marker() -> None:
    """An absent account database cannot validate a session."""
    assert auth.account_marker(auth.auth_database(), "reviewer") is None


def test_wrong_admin_password_cannot_log_in() -> None:
    """An invalid administrator password is rejected."""
    auth.provision_user(
        auth.admin_database(),
        username="admin",
        email="admin@example.org",
        password=PASSWORD,
    )
    app = AppTest.from_file(str(APP), default_timeout=10).run()
    app.switch_page("pages/admin_login.py").run()
    app.text_input[0].input("admin")
    app.text_input[1].input("wrong password")
    app.button[0].click().run()
    assert "Invalid username or password" in app.error[0].value
    assert "authenticated" not in app.session_state


def test_bootstrap_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    """The interactive command defaults the administrator username to admin."""
    monkeypatch.setattr(sys, "argv", ["create_user", "--admin"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", Mock(side_effect=["", "admin@example.org"]))
    monkeypatch.setattr("getpass.getpass", Mock(side_effect=[PASSWORD, PASSWORD]))
    assert create_user.main() == 0
    assert auth.authenticate(auth.admin_database(), "admin", PASSWORD) == "admin"
    assert not auth.auth_database().exists()


def test_admin_database_must_be_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reviewer credentials cannot become administrator credentials by configuration."""
    monkeypatch.setenv("ADMIN_DB", str(auth.auth_database()))
    with pytest.raises(auth.AuthError, match="separate"):
        auth.admin_database()


def test_delete_missing_user() -> None:
    """Deleting a missing user does not falsely report success."""
    with pytest.raises(auth.AuthError, match="no longer exists"):
        auth.delete_user(auth.auth_database(), "missing")


def test_account_database_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Database errors do not yield successful account verification."""
    monkeypatch.setattr(
        auth, "account_marker", Mock(side_effect=sqlite3.OperationalError)
    )
    app = AppTest.from_file(str(APP), default_timeout=10)
    app.session_state["authenticated"] = True
    app.session_state["validator"] = "reviewer"
    app.session_state["auth_method"] = "local"
    app.run()
    assert "Could not verify" in app.error[0].value
