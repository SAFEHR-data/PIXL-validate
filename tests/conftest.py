# Copyright (c) 2026 SAFEHR Data
"""Isolate database storage for every test."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_databases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep test databases separate and enable signup with a known code."""
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))
    monkeypatch.setenv("AUTH_DB", str(tmp_path / "accounts" / "users.sqlite3"))
    monkeypatch.setenv("ADMIN_DB", str(tmp_path / "accounts" / "admins.sqlite3"))
    monkeypatch.setenv("SIGNUP_INVITE_CODE", "test-invite")
    monkeypatch.delenv("LOCAL_AUTH", raising=False)
    monkeypatch.delenv("ENABLE_SSO", raising=False)
