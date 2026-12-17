# Copyright (c) 2026 SAFEHR Data
"""Sign-in form with a single message for every kind of failure."""

from django.contrib.auth.forms import AuthenticationForm

INVALID_LOGIN = "Invalid username or password, or the account is temporarily locked."


class LoginForm(AuthenticationForm):
    """Do not reveal whether a username exists, is inactive or is locked."""

    error_messages = {  # noqa: RUF012 - Django reads this class attribute.
        "invalid_login": INVALID_LOGIN,
        "inactive": INVALID_LOGIN,
    }
