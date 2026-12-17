# Copyright (c) 2026 SAFEHR Data
"""Django settings for the test suite: production settings with test defaults."""

import os

os.environ.setdefault("SECRET_KEY", "test-only-secret-key")
os.environ.setdefault(
    "DATABASE_URL", "postgres://pixl:pixl@localhost:5433/pixl_validate"
)

from pixl_validate.settings import *  # noqa: F403

# Hashing with the production hasher makes every login test slow.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Run tasks in-process so tests need no worker.
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend"}}
