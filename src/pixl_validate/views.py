# Copyright (c) 2026 SAFEHR Data
"""Project-level pages."""

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


@login_required
def home(request: HttpRequest) -> HttpResponse:
    """Landing page after sign-in; review pages arrive in a later step."""
    return render(request, "home.html")
