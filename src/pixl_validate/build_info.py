"""Identify the PIXL Validate code that recorded a review."""

import os
import shutil
import subprocess


def app_version() -> str:
    """Return the commit hash 'unknown'."""
    if commit := os.environ.get("PIXL_VALIDATE_COMMIT"):  # set when built with Docker
        return commit
    git = shutil.which("git")  # when local
    if git is None:
        return "unknown"
    try:
        result = subprocess.run(  # noqa: S603 - fixed git command, no user input.
            [git, "describe", "--tags", "--always"],
            capture_output=True,
            text=True,
            check=True,
        )
    except OSError, subprocess.CalledProcessError:
        return "unknown"
    return result.stdout.strip()
