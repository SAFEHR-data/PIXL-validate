# Copyright (c) 2026 SAFEHR Data
"""Exercise local accounts, lockout, and identity-provider allow-lists."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from pixl_validate import auth

PASSWORD = "correct horse 42"  # noqa: S105
INVITE = "letmein"


def signup(database: Path, **overrides: str) -> str:
    """Create a valid account unless a field is overridden."""
    fields = {
        "username": "alice",
        "email": "alice@example.org",
        "password": PASSWORD,
        "invite_code": INVITE,
        "expected_invite_code": INVITE,
    }
    return auth.create_user(database, **(fields | overrides))


def test_signup_and_login_round_trip(tmp_path: Path) -> None:
    """Passwords are stored hashed and usernames match case-insensitively."""
    database = tmp_path / "users.sqlite3"
    assert signup(database) == "alice"
    assert auth.authenticate(database, " ALICE ", PASSWORD) == "alice"
    with closing(sqlite3.connect(database)) as connection:
        stored = connection.execute("SELECT password_hash FROM users").fetchone()[0]
    assert stored.startswith("scrypt$")
    assert PASSWORD not in stored


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"expected_invite_code": ""}, "disabled"),
        ({"invite_code": "wrong"}, "invite code"),
        ({"username": "a b"}, "Username"),
        ({"email": "not-an-email"}, "email"),
        ({"password": "short1"}, "at least"),
        ({"password": "onlyletterslong"}, "digit or symbol"),
        ({"password": "Password1234"}, "too common"),
        ({"password": "xx-alice-12345"}, "username"),
    ],
)
def test_signup_rejects_invalid_input(
    tmp_path: Path, overrides: dict[str, str], message: str
) -> None:
    """Every signup rule reports an actionable message."""
    with pytest.raises(auth.AuthError, match=message):
        signup(tmp_path / "users.sqlite3", **overrides)


def test_duplicate_username_or_email_is_rejected(tmp_path: Path) -> None:
    """Accounts are unique by username and by email, ignoring case."""
    database = tmp_path / "users.sqlite3"
    signup(database)
    with pytest.raises(auth.AuthError, match="already registered"):
        signup(database, username="ALICE", email="other@example.org")
    with pytest.raises(auth.AuthError, match="already registered"):
        signup(database, username="bob", email="ALICE@example.org")


def test_login_failures_are_generic_and_lock_the_account(tmp_path: Path) -> None:
    """Wrong passwords never reveal whether an account exists, then lock it."""
    database = tmp_path / "users.sqlite3"
    signup(database)
    with pytest.raises(auth.AuthError, match="Invalid username or password"):
        auth.authenticate(database, "nobody", PASSWORD)
    for _ in range(auth.MAX_FAILED_ATTEMPTS):
        with pytest.raises(auth.AuthError, match="Invalid username or password"):
            auth.authenticate(database, "alice", "wrong password 1")
    with pytest.raises(auth.AuthError, match="temporarily locked"):
        auth.authenticate(database, "alice", PASSWORD)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "UPDATE users SET locked_until = '2000-01-01T00:00:00+00:00'"
        )
    assert auth.authenticate(database, "alice", PASSWORD) == "alice"


def test_success_resets_failed_attempts(tmp_path: Path) -> None:
    """Failures below the limit do not accumulate across a successful login."""
    database = tmp_path / "users.sqlite3"
    signup(database)
    for _ in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(auth.AuthError):
            auth.authenticate(database, "alice", "wrong password 1")
    auth.authenticate(database, "alice", PASSWORD)
    with pytest.raises(auth.AuthError):
        auth.authenticate(database, "alice", "wrong password 1")
    assert auth.authenticate(database, "alice", PASSWORD) == "alice"


def test_change_password(tmp_path: Path) -> None:
    """The current password is required and the new one must be strong."""
    database = tmp_path / "users.sqlite3"
    signup(database)
    with pytest.raises(auth.AuthError):
        auth.change_password(database, "alice", "wrong password 1", "new password 99")
    with pytest.raises(auth.AuthError, match="at least"):
        auth.change_password(database, "alice", PASSWORD, "short")
    auth.change_password(database, "alice", PASSWORD, "new password 99")
    with pytest.raises(auth.AuthError):
        auth.authenticate(database, "alice", PASSWORD)
    assert auth.authenticate(database, "alice", "new password 99") == "alice"


def test_malformed_stored_hash_never_verifies() -> None:
    """Corrupt or foreign hashes fail closed."""
    assert not auth.verify_password("x", "plaintext")
    assert not auth.verify_password("x", "scrypt$a$b$c$!!$!!")
    assert not auth.verify_password("x", "md5$1$1$1$AA==$AA==")


def test_environment_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Paths and switches come from the environment."""
    monkeypatch.delenv("AUTH_DB", raising=False)
    monkeypatch.setenv("REVIEW_DB", "/var/lib/pixl/reviews.sqlite3")
    assert auth.auth_database() == Path("/var/lib/pixl/users.sqlite3")
    monkeypatch.setenv("AUTH_DB", "/tmp/custom.sqlite3")  # noqa: S108
    assert auth.auth_database() == Path("/tmp/custom.sqlite3")  # noqa: S108
    monkeypatch.delenv("SIGNUP_INVITE_CODE", raising=False)
    assert auth.signup_invite_code() == ""
    assert auth.local_auth_enabled()
    monkeypatch.setenv("LOCAL_AUTH", "False")
    assert not auth.local_auth_enabled()


@pytest.mark.parametrize(
    ("email", "domains", "emails", "allowed"),
    [
        ("a@nhs.net", "", "", True),
        ("a@nhs.net", "nhs.net, ucl.ac.uk", "", True),
        ("a@other.org", "nhs.net", "", False),
        ("Boss@Other.org", "nhs.net", "boss@other.org", True),
        ("", "", "", False),
    ],
)
def test_oidc_allow_list(email: str, domains: str, emails: str, allowed: bool) -> None:  # noqa: FBT001
    """Identity-provider users can be restricted by domain or address."""
    assert auth.oidc_identity_allowed(email, domains, emails) is allowed
