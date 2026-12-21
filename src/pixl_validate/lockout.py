# Copyright (c) 2026 SAFEHR Data
"""Answer a locked-out login exactly like a failed one."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from pixl_validate.forms import INVALID_LOGIN, LoginForm


def lockout_username(request: HttpRequest, credentials: dict | None) -> str | None:
    """Count case variants of a username as the same account."""
    data = credentials if credentials is not None else request.POST
    username = data.get("username")
    return username.strip().casefold() if isinstance(username, str) else None


def lockout_response(request: HttpRequest, credentials: dict | None) -> HttpResponse:
    """Re-render the login form so a lockout cannot be told apart from a typo."""
    username = (credentials or {}).get("username", "")
    form = LoginForm(request, initial={"username": username})
    context = {"form": form, "login_error": INVALID_LOGIN}
    return render(request, "registration/login.html", context)
