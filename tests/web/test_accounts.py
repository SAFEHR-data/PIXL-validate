# Copyright (c) 2026 SAFEHR Data
"""Sign-in, lockout, password changes and account administration."""

from datetime import timedelta
from http import HTTPStatus
from typing import Any

import pytest
from axes.models import AccessAttempt
from django.core.exceptions import ValidationError
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from pixl_validate.forms import INVALID_LOGIN
from pixl_validate.lockout import lockout_response
from pixl_validate.models import User
from pixl_validate.validators import PasswordCompositionValidator

from .conftest import PASSWORD

NEW_PASSWORD = "battery staple 99"  # noqa: S105


def login(client: Client, username: str, password: str = PASSWORD) -> Any:  # noqa: ANN401
    """Post the login form and follow redirects."""
    return client.post(
        reverse("login"), {"username": username, "password": password}, follow=True
    )


@pytest.mark.django_db
def test_home_requires_sign_in(client: Client) -> None:
    """Anonymous visitors are sent to the login page."""
    response = client.get(reverse("home"))
    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith(reverse("login"))


def test_login_is_case_insensitive_and_trims(client: Client, reviewer: User) -> None:
    """Usernames match regardless of case and surrounding spaces."""
    response = login(client, " ALICE ")
    assert response.redirect_chain[-1][0] == reverse("home")
    assert b"Signed in as alice" in response.content
    assert b"Manage users" not in response.content
    assert reviewer.username == "alice"


def test_signed_in_user_skips_login_page(client: Client, reviewer: User) -> None:
    """The login page sends a signed-in user home."""
    client.force_login(reviewer)
    response = client.get(reverse("login"))
    assert response["Location"] == reverse("home")


@pytest.mark.parametrize(
    ("username", "password"),
    [("alice", "wrong password 1"), ("nobody", PASSWORD)],
)
def test_failed_login_message_is_generic(
    client: Client,
    reviewer: User,  # noqa: ARG001
    username: str,
    password: str,
) -> None:
    """Wrong passwords and unknown users get the same message."""
    response = login(client, username, password)
    assert INVALID_LOGIN in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_inactive_user_cannot_sign_in(client: Client, reviewer: User) -> None:
    """Deactivated accounts are refused with the generic message."""
    User.objects.filter(pk=reviewer.pk).update(is_active=False)
    response = login(client, "alice")
    assert INVALID_LOGIN in response.content.decode()

from http import HTTPStatus

@pytest.mark.usefixtures("reviewer")
@pytest.mark.parametrize(
    "username",
    [
        pytest.param("alice", id="same-case"),
        pytest.param("Alice", id="different-case"),
    ],
)
def test_lockout_after_five_failures(client: Client, username: str) -> None:
    """After five failures even the right password is refused, in any case."""
    for _ in range(5):
        login(client, "alice", "wrong password 1")
    response = login(client, username)
    assert response.status_code == HTTPStatus.OK
    assert INVALID_LOGIN in response.content.decode()
    assert "_auth_user_id" not in client.session
    assert f'value="{username}"' in response.content.decode()


def test_login_succeeds_after_lockout_expires(client: Client, reviewer: User) -> None:
    """A locked account can sign in after the cooldown expires."""
    for _ in range(5):
        login(client, reviewer.username, "wrong password 1")

    response = login(client, reviewer.username)
    assert INVALID_LOGIN in response.content.decode()
    assert "_auth_user_id" not in client.session

    attempts = AccessAttempt.objects.filter(username=reviewer.username)
    assert attempts.exists()
    attempts.update(attempt_time=timezone.now() - timedelta(minutes=16))

    response = login(client, reviewer.username)
    assert response.redirect_chain[-1][0] == reverse("home")
    assert client.session["_auth_user_id"] == str(reviewer.pk)


@pytest.mark.django_db
def test_lockout_response_without_credentials(rf: RequestFactory) -> None:
    """A lockout with no credentials still renders an empty login form."""
    response = lockout_response(rf.post(reverse("login")), None)
    assert INVALID_LOGIN in response.content.decode()


def test_logout_requires_post(client: Client, reviewer: User) -> None:
    """Logging out ends the session and returns to the login page."""
    client.force_login(reviewer)
    response = client.post(reverse("logout"))
    assert response["Location"] == reverse("login")
    assert client.get(reverse("home")).status_code == HTTPStatus.FOUND


def test_get_logout_is_rejected(client: Client, reviewer: User) -> None:
    """GET cannot log out an authenticated user."""
    client.force_login(reviewer)
    response = client.get(reverse("logout"))
    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert client.get(reverse("home")).status_code == HTTPStatus.OK


def test_password_change_signs_out_other_sessions(reviewer: User) -> None:
    """Changing a password keeps this session and ends every other one."""
    this, other = Client(), Client()
    this.force_login(reviewer)
    other.force_login(reviewer)
    response = this.post(
        reverse("password_change"),
        {
            "old_password": PASSWORD,
            "new_password1": NEW_PASSWORD,
            "new_password2": NEW_PASSWORD,
        },
        follow=True,
    )
    assert b"Password changed" in response.content
    assert this.get(reverse("home")).status_code == HTTPStatus.OK
    assert other.get(reverse("home")).status_code == HTTPStatus.FOUND
    reviewer.refresh_from_db()
    assert reviewer.check_password(NEW_PASSWORD)
    assert not reviewer.check_password(PASSWORD)

    fresh = Client()
    response = login(fresh, reviewer.username, NEW_PASSWORD)
    assert response.redirect_chain[-1][0] == reverse("home")
    assert fresh.session["_auth_user_id"] == str(reviewer.pk)

    old_credentials = Client()
    response = login(old_credentials, reviewer.username, PASSWORD)
    assert INVALID_LOGIN in response.content.decode()
    assert "_auth_user_id" not in old_credentials.session


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("short1", "at least 12 characters"),
        ("onlylettershere", "at least one digit or symbol"),
        ("password1234", "too common"),
        ("iloveyou12345", "too common"),
        ("alice-secret-42", "must not contain the username"),
    ],
)
def test_password_rules(
    client: Client, reviewer: User, password: str, message: str
) -> None:
    """The Streamlit app's password rules still apply."""
    client.force_login(reviewer)
    response = client.post(
        reverse("password_change"),
        {
            "old_password": PASSWORD,
            "new_password1": password,
            "new_password2": password,
        },
    )
    assert message in response.content.decode()
    reviewer.refresh_from_db()
    assert reviewer.check_password(PASSWORD)
    assert not reviewer.check_password(password)


def test_composition_validator_without_user() -> None:
    """The validator works without a user and describes its rule."""
    validator = PasswordCompositionValidator()
    validator.validate("a fine passphrase 7")
    with pytest.raises(ValidationError):
        validator.validate("123456789012345")
    assert "digit or symbol" in validator.get_help_text()


def test_admin_login_redirects_to_the_single_login_page(client: Client) -> None:
    """Staff sign in through the same page as reviewers."""
    response = client.get("/admin/login/?next=/admin/")
    assert response["Location"] == f"{reverse('login')}?next=/admin/"


def test_reviewer_cannot_open_admin(client: Client, reviewer: User) -> None:
    """Only staff reach the admin site."""
    client.force_login(reviewer)
    assert client.get(reverse("admin:index")).status_code == HTTPStatus.FOUND


def test_admin_creates_a_reviewer(client: Client, admin_user: User) -> None:
    """An administrator creates a reviewer who can then sign in."""
    client.force_login(admin_user)
    assert b"Manage users" in client.get(reverse("home")).content
    response = client.post(
        reverse("admin:pixl_validate_user_add"),
        {
            "username": "bob",
            "email": "bob@example.org",
            "password1": NEW_PASSWORD,
            "password2": NEW_PASSWORD,
        },
    )
    assert response.status_code == HTTPStatus.FOUND
    client.logout()
    response = login(client, "Bob", NEW_PASSWORD)
    assert b"Signed in as bob" in response.content


@pytest.mark.parametrize(
    ("username", "email", "message"),
    [
        ("ALICE", "other@example.org", "That username is already registered."),
        ("carol", "ALICE@example.org", "That email is already registered."),
        ("a b", "carol@example.org", "Username must be 3-64 letters"),
    ],
)
def test_admin_rejects_invalid_reviewers(  # noqa: PLR0913
    client: Client,
    admin_user: User,
    reviewer: User,  # noqa: ARG001
    username: str,
    email: str,
    message: str,
) -> None:
    """Usernames and emails are unique ignoring case, and usernames are restricted."""
    client.force_login(admin_user)
    response = client.post(
        reverse("admin:pixl_validate_user_add"),
        {
            "username": username,
            "email": email,
            "password1": NEW_PASSWORD,
            "password2": NEW_PASSWORD,
        },
    )
    assert message in response.content.decode()
    assert User.objects.count() == 2  # noqa: PLR2004


def test_user_str(reviewer: User) -> None:
    """Users display as their username."""
    assert str(reviewer) == "alice"
