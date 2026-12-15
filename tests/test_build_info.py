# Copyright (c) 2026 SAFEHR Data
"""Verify where the recorded app version comes from."""

import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pixl_validate.build_info import app_version


def test_version_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Docker images use the commit set at build time."""
    monkeypatch.setenv("PIXL_VALIDATE_COMMIT", "abc123")
    assert app_version() == "abc123"


def test_version_from_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """Local runs ask git for the current commit."""
    monkeypatch.delenv("PIXL_VALIDATE_COMMIT", raising=False)
    git_output = SimpleNamespace(stdout="def456\n")
    with (
        patch("shutil.which", return_value="git"),
        patch.object(subprocess, "run", return_value=git_output),
    ):
        assert app_version() == "def456"


def test_version_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the setting or git, the version is recorded as unknown."""
    monkeypatch.delenv("PIXL_VALIDATE_COMMIT", raising=False)
    with patch("shutil.which", return_value=None):
        assert app_version() == "unknown"


@pytest.mark.parametrize(
    "error", [OSError("git unavailable"), subprocess.CalledProcessError(1, "git")]
)
def test_git_failure_returns_unknown(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """Git failures do not prevent saving a review."""
    monkeypatch.delenv("PIXL_VALIDATE_COMMIT", raising=False)
    with (
        patch("shutil.which", return_value="git"),
        patch.object(subprocess, "run", side_effect=error),
    ):
        assert app_version() == "unknown"
