# Copyright (c) 2026 SAFEHR Data
"""Exercise signup, login, logout, password change, and single sign-on."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from pixl_validate import auth
from tests.test_support import APP, PASSWORD, authenticated_app


def fresh_app() -> AppTest:
    """Open the app signed out."""
    return AppTest.from_file(str(APP), default_timeout=5).run()


def signed_in_app(validator: str, method: str) -> AppTest:
    """Start with an existing session so the sidebar is rendered on the first run."""
    app = AppTest.from_file(str(APP), default_timeout=5)
    app.session_state["authenticated"] = True
    app.session_state["validator"] = validator
    app.session_state["auth_method"] = method
    if method == "local":
        auth.provision_user(
            auth.auth_database(),
            username=validator,
            email="validator@example.org",
            password=PASSWORD,
        )
        app.session_state["account_marker"] = auth.account_marker(
            auth.auth_database(), validator
        )
    return app.run()


def test_login_rejects_wrong_password_and_unknown_user() -> None:
    """Failed logins stay on the login page with a generic message."""
    authenticated_app()  # Creates the dummy_user1 account.
    for username in ("dummy_user1", "nobody"):
        app = fresh_app()
        app.text_input[0].input(username)
        app.text_input[1].input("wrong password 1")
        app.button[0].click().run()
        assert "Invalid username or password" in app.error[0].value
        assert "authenticated" not in app.session_state


def test_signup_creates_account_and_signs_in() -> None:
    """A valid invite code creates an account and opens Setup as that reviewer."""
    app = fresh_app()
    for index, value in enumerate(
        [
            "newuser",
            "new@example.org",
            "a long pass 123",
            "a long pass 123",
            "test-invite",
        ],
        start=2,
    ):
        app.text_input[index].input(value)
    app.button[1].click().run()
    assert not app.exception
    assert app.session_state["validator"] == "newuser"
    assert app.session_state["auth_method"] == "local"
    assert app.success[0].value == "Account created. Signed in as newuser."
    assert auth.authenticate(auth.auth_database(), "newuser", "a long pass 123")


@pytest.mark.parametrize(
    ("confirm", "invite", "message"),
    [
        ("different 12345", "test-invite", "do not match"),
        ("a long pass 123", "wrong", "invite code"),
    ],
)
def test_signup_errors_are_reported(confirm: str, invite: str, message: str) -> None:
    """Mismatched passwords and bad invite codes do not create accounts."""
    app = fresh_app()
    for index, value in enumerate(
        ["newuser", "new@example.org", "a long pass 123", confirm, invite], start=2
    ):
        app.text_input[index].input(value)
    app.button[1].click().run()
    assert message in app.error[0].value
    assert "authenticated" not in app.session_state


def test_signup_disabled_without_invite_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no invite code configured, the signup tab explains how to get access."""
    monkeypatch.delenv("SIGNUP_INVITE_CODE")
    app = fresh_app()
    assert "Signup is disabled" in app.info[0].value
    assert len(app.text_input) == 2  # noqa: PLR2004 - Only the login fields.


def test_local_auth_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production can turn off local accounts and rely on single sign-on."""
    monkeypatch.setenv("LOCAL_AUTH", "false")
    app = fresh_app()
    assert "No sign-in method" in app.error[0].value
    assert not app.text_input


def test_logout_returns_to_login() -> None:
    """Logging out clears the reviewer and shows the login form again."""
    app = signed_in_app("dummy_user1", "local")
    assert "dummy_user1" in app.sidebar.caption[0].value
    app.sidebar.button[0].click().run()
    assert "authenticated" not in app.session_state
    assert len(app.text_input) >= 2  # noqa: PLR2004 - Login fields are back.
    assert app.info[0].value == "You have been signed out."


def test_change_password_from_account_page() -> None:
    """Local accounts can rotate their password from the Account page."""
    app = authenticated_app()
    app.switch_page("pages/account.py").run()
    for index, value in enumerate([PASSWORD, "brand new pass 7", "brand new pass 7"]):
        app.text_input[index].input(value)
    app.button[0].click().run()
    assert app.success[0].value == "Password changed."
    assert auth.authenticate(auth.auth_database(), "dummy_user1", "brand new pass 7")
    app.switch_page("pages/account.py").run()
    for index, value in enumerate([PASSWORD, "x", "y"]):
        app.text_input[index].input(value)
    app.button[0].click().run()
    assert "do not match" in app.error[0].value


def test_account_page_requires_login() -> None:
    """Unauthenticated visitors are sent back to the login page."""
    app = fresh_app()
    app.switch_page("pages/account.py").run()
    assert len(app.text_input) >= 2  # noqa: PLR2004 - Redirected to login.


class FakeLogout:
    """Record calls to Streamlit's logout."""

    called = False


def single_sign_on(monkeypatch: pytest.MonkeyPatch, email: str) -> None:
    """Pretend an OIDC provider is configured and has authenticated a user."""
    monkeypatch.setenv("ENABLE_SSO", "true")
    monkeypatch.setattr("pixl_validate.session.oidc_configured", lambda: True)
    monkeypatch.setattr(
        st, "user", {"is_logged_in": True, "email": email}, raising=False
    )


def test_single_sign_on_allowed_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """An allowed identity is signed in using its email as the reviewer name."""
    single_sign_on(monkeypatch, "doctor@nhs.net")
    monkeypatch.setenv("OIDC_ALLOWED_DOMAINS", "nhs.net")
    app = fresh_app()
    assert app.session_state["validator"] == "doctor@nhs.net"
    assert app.session_state["auth_method"] == "oidc"
    assert app.success[0].value == "Signed in as doctor@nhs.net."
    app.switch_page("pages/account.py").run()
    assert "managed by your single sign-on" in app.info[0].value


def test_single_sign_on_works_when_local_auth_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SSO remains available when local accounts are disabled."""
    single_sign_on(monkeypatch, "doctor@nhs.net")
    monkeypatch.setenv("LOCAL_AUTH", "false")
    monkeypatch.setenv("OIDC_ALLOWED_EMAILS", "doctor@nhs.net")
    app = fresh_app()
    assert app.session_state["validator"] == "doctor@nhs.net"
    assert app.session_state["auth_method"] == "oidc"
    assert "Password" not in {field.label for field in app.text_input}


def test_single_sign_on_rejects_unlisted_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """An identity outside the allow-list is told it is not authorised."""
    single_sign_on(monkeypatch, "someone@other.org")
    monkeypatch.setenv("OIDC_ALLOWED_DOMAINS", "nhs.net")
    app = fresh_app()
    assert "not authorised" in app.error[0].value
    assert "authenticated" not in app.session_state


def test_single_sign_on_logout_ends_provider_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Logging out of an SSO session also calls Streamlit's logout."""
    monkeypatch.setenv("ENABLE_SSO", "true")
    monkeypatch.setattr(st, "logout", lambda: setattr(FakeLogout, "called", True))
    app = signed_in_app("doctor@nhs.net", "oidc")
    app.sidebar.button[0].click().run()
    assert FakeLogout.called


def test_single_sign_on_button_when_signed_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Signed-out visitors see the SSO button alongside local login."""
    monkeypatch.setenv("ENABLE_SSO", "true")
    monkeypatch.setattr("pixl_validate.session.oidc_configured", lambda: True)
    monkeypatch.setattr(st, "user", {"is_logged_in": False}, raising=False)
    app = fresh_app()
    assert app.button[0].label == "Sign in with single sign-on"


def test_oidc_not_configured_without_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing secrets file means no single sign-on rather than an error."""
    monkeypatch.setenv("ENABLE_SSO", "true")
    monkeypatch.chdir(tmp_path)
    app = fresh_app()
    assert not app.exception
    assert app.button[0].label == "Log in"


@pytest.mark.parametrize("setting", [None, "false", "invalid"])
def test_sso_disabled_even_with_authenticated_provider(
    monkeypatch: pytest.MonkeyPatch, setting: str | None
) -> None:
    """Provider configuration and an existing provider login cannot enable SSO."""
    single_sign_on(monkeypatch, "doctor@nhs.net")
    if setting is None:
        monkeypatch.delenv("ENABLE_SSO")
    else:
        monkeypatch.setenv("ENABLE_SSO", setting)
    app = fresh_app()
    assert "authenticated" not in app.session_state
    assert app.button[0].label == "Log in"
    assert not any(
        button.label == "Sign in with single sign-on" for button in app.button
    )


def test_disabled_sso_invalidates_existing_session() -> None:
    """A previously authenticated OIDC session cannot access the app when disabled."""
    app = signed_in_app("doctor@nhs.net", "oidc")
    assert "authenticated" not in app.session_state
    assert "Single sign-on is disabled" in app.info[0].value
    assert app.button[0].label == "Log in"
