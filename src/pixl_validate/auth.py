# Copyright (c) 2026 SAFEHR Data
"""Manage local reviewer accounts independently of the user interface."""

import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 2**26
MIN_PASSWORD_LENGTH = 12
MAX_FAILED_ATTEMPTS = 5
LOCKOUT = timedelta(minutes=15)
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]{3,64}")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
COMMON_PASSWORDS = frozenset(
    {
        "password1234",
        "passw0rd1234",
        "123456789012",
        "qwertyuiop12",
        "letmein12345",
        "welcome12345",
        "administrator",
        "iloveyou12345",
    },
)
INVALID_LOGIN = "Invalid username or password, or the account is temporarily locked."


class AuthError(ValueError):
    """A user-facing authentication or account error."""


def auth_database() -> Path:
    """Locate the accounts database, next to the review database by default."""
    configured = os.environ.get("AUTH_DB")
    if configured:
        return Path(configured)
    review_db = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    return review_db.parent / "users.sqlite3"


def admin_database() -> Path:
    """Locate the administrator database separately from reviewer accounts."""
    configured = os.environ.get("ADMIN_DB")
    database = (
        Path(configured) if configured else auth_database().parent / "admins.sqlite3"
    )
    if database.resolve() == auth_database().resolve():
        msg = "ADMIN_DB must be separate from AUTH_DB."
        raise AuthError(msg)
    return database


def signup_invite_code() -> str:
    """Return the configured invite code; an empty value disables signup."""
    return os.environ.get("SIGNUP_INVITE_CODE", "")


def local_auth_enabled() -> bool:
    """Allow username and password accounts unless explicitly disabled."""
    return os.environ.get("LOCAL_AUTH", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=SCRYPT_MAXMEM,
    )
    encoded = (base64.b64encode(value).decode() for value in (salt, digest))
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${'$'.join(encoded)}"


def verify_password(password: str, stored: str) -> bool:
    """Compare a password with a stored hash in constant time."""
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=SCRYPT_MAXMEM,
            dklen=len(expected),
        )
    except ValueError, binascii.Error:
        return False
    return scheme == "scrypt" and hmac.compare_digest(actual, expected)


def validate_password(password: str, username: str = "") -> None:
    """Reject weak passwords with a message describing the rule."""
    if len(password) < MIN_PASSWORD_LENGTH:
        msg = f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        raise AuthError(msg)
    if not (
        any(char.isalpha() for char in password)
        and any(not char.isalpha() for char in password)
    ):
        msg = "Password must include letters and at least one digit or symbol."
        raise AuthError(msg)
    if password.casefold() in COMMON_PASSWORDS:
        msg = "Password is too common."
        raise AuthError(msg)
    if username and username.casefold() in password.casefold():
        msg = "Password must not contain the username."
        raise AuthError(msg)


def _connect(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT NOT NULL DEFAULT ''
        )
        """,
    )
    return connection


def create_user(  # noqa: PLR0913
    database: Path,
    *,
    username: str,
    email: str,
    password: str,
    invite_code: str,
    expected_invite_code: str,
) -> str:
    """Create an account after checking the invite code and field rules."""
    if not expected_invite_code:
        msg = "Signup is disabled."
        raise AuthError(msg)
    if not hmac.compare_digest(invite_code.encode(), expected_invite_code.encode()):
        msg = "Invalid invite code."
        raise AuthError(msg)
    return provision_user(database, username=username, email=email, password=password)


def provision_user(database: Path, *, username: str, email: str, password: str) -> str:
    """Create a local account from a trusted administrator context."""
    username = username.strip()
    email = email.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        msg = "Username must be 3-64 letters, digits, '.', '_' or '-'."
        raise AuthError(msg)
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):  # noqa: PLR2004 - RFC limit.
        msg = "Enter a valid email address."
        raise AuthError(msg)
    validate_password(password, username)
    try:
        with closing(_connect(database)) as connection, connection:
            connection.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                (username, email, hash_password(password)),
            )
    except sqlite3.IntegrityError as exc:
        msg = "That username or email is already registered."
        raise AuthError(msg) from exc
    return username


def account_marker(database: Path, username: str) -> str | None:
    """Return the account's password hash as a session revocation marker."""
    if not database.exists():
        return None
    with closing(_connect(database)) as connection:
        row = connection.execute(
            "SELECT password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
    return row[0] if row else None


def list_users(database: Path) -> list[tuple[str, str]]:
    """List local reviewer accounts without exposing password hashes."""
    with closing(_connect(database)) as connection:
        return connection.execute(
            "SELECT username, email FROM users ORDER BY username COLLATE NOCASE"
        ).fetchall()


def delete_user(database: Path, username: str) -> None:
    """Delete one reviewer account, or report if it no longer exists."""
    with closing(_connect(database)) as connection, connection:
        result = connection.execute("DELETE FROM users WHERE username = ?", (username,))
        if result.rowcount != 1:
            msg = "That user no longer exists."
            raise AuthError(msg)


def authenticate(database: Path, username: str, password: str) -> str:
    """Return the canonical username, or raise after counting a failed attempt."""
    username = username.strip()
    now = datetime.now(UTC)
    with closing(_connect(database)) as connection, connection:
        row = connection.execute(
            "SELECT id, username, password_hash, failed_attempts, locked_until "
            "FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        # Hash even for unknown users so response time does not reveal accounts.
        stored = row[2] if row else hash_password("unknown-user")
        valid = verify_password(password, stored)
        if row is None:
            raise AuthError(INVALID_LOGIN)
        user_id, name, _, failed, locked_until = row
        if locked_until and datetime.fromisoformat(locked_until) > now:
            raise AuthError(INVALID_LOGIN)
        if valid:
            connection.execute(
                "UPDATE users SET failed_attempts = 0, locked_until = '' WHERE id = ?",
                (user_id,),
            )
            return name
        failed += 1
        lock = (now + LOCKOUT).isoformat() if failed >= MAX_FAILED_ATTEMPTS else ""
        connection.execute(
            "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
            (0 if lock else failed, lock, user_id),
        )
    raise AuthError(INVALID_LOGIN)


def change_password(
    database: Path,
    username: str,
    current_password: str,
    new_password: str,
) -> None:
    """Replace a password after verifying the current one."""
    authenticate(database, username, current_password)
    validate_password(new_password, username)
    with closing(_connect(database)) as connection, connection:
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (hash_password(new_password), username),
        )


def oidc_identity_allowed(
    email: str,
    allowed_domains: str = "",
    allowed_emails: str = "",
) -> bool:
    """Check an identity-provider email against optional comma-separated lists."""
    email = email.strip().casefold()
    domains = {item.strip().casefold() for item in allowed_domains.split(",") if item}
    emails = {item.strip().casefold() for item in allowed_emails.split(",") if item}
    if not email:
        return False
    if not domains and not emails:
        return True
    return email in emails or email.rpartition("@")[2] in domains
