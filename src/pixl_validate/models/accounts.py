# Copyright (c) 2026 SAFEHR Data
"""A user model with case-insensitive usernames and required unique emails."""

from typing import ClassVar

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower

username_validator = RegexValidator(
    r"^[A-Za-z0-9_.-]{3,64}\Z",
    "Username must be 3-64 letters, digits, '.', '_' or '-'.",
)


class CaseInsensitiveUserManager(UserManager):
    """Look users up by username regardless of case, as the old app did."""

    def get_by_natural_key(self, username: str | None) -> User:
        """Return the user whose username matches ignoring case."""
        return self.get(username__iexact=username)


class User(AbstractUser):
    """A reviewer; administrators are superusers with access to the admin site."""

    username = models.CharField(
        "username",
        max_length=64,
        unique=True,
        validators=[username_validator],
        help_text="3-64 letters, digits, '.', '_' or '-'.",
        error_messages={"unique": "That username is already registered."},
    )
    email = models.EmailField("email address", unique=True)

    objects: ClassVar[CaseInsensitiveUserManager] = CaseInsensitiveUserManager()

    class Meta:
        """Enforce uniqueness ignoring case."""

        constraints: ClassVar = [
            models.UniqueConstraint(
                Lower("username"),
                name="user_username_ci_unique",
                violation_error_message="That username is already registered.",
            ),
            models.UniqueConstraint(
                Lower("email"),
                name="user_email_ci_unique",
                violation_error_message="That email is already registered.",
            ),
        ]

    def __str__(self) -> str:
        """Show the username."""
        return self.username
