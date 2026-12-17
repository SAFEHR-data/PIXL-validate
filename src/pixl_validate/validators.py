# Copyright (c) 2026 SAFEHR Data
"""Password rules carried over from the Streamlit app."""

from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import ValidationError

# Passwords the old app rejected that Django's common-password list may not contain.
EXTRA_COMMON_PASSWORDS = frozenset(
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


class PasswordCompositionValidator:
    """Require a letter and a non-letter, and forbid the username inside it."""

    def validate(self, password: str, user: AbstractBaseUser | None = None) -> None:
        """Raise a ValidationError describing the first rule the password breaks."""
        if not (
            any(char.isalpha() for char in password)
            and any(not char.isalpha() for char in password)
        ):
            msg = "Password must include letters and at least one digit or symbol."
            raise ValidationError(msg, code="password_composition")
        if password.casefold() in EXTRA_COMMON_PASSWORDS:
            msg = "Password is too common."
            raise ValidationError(msg, code="password_too_common")
        username = user.get_username() if user is not None else ""
        if username and username.casefold() in password.casefold():
            msg = "Password must not contain the username."
            raise ValidationError(msg, code="password_contains_username")

    def get_help_text(self) -> str:
        """Describe the rule on password forms."""
        return (
            "Your password must include letters and at least one digit or symbol, "
            "and must not contain your username."
        )
