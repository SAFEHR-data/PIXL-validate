# Copyright (c) 2026 SAFEHR Data
"""Shared helpers for authenticated Streamlit tests."""

import contextlib
from pathlib import Path

from streamlit.testing.v1 import AppTest

from pixl_validate import auth

APP = Path(__file__).resolve().parents[1] / "app.py"
PASSWORD = "correct horse 42"  # noqa: S105 - Test credential.


def authenticated_app(timeout: int = 3) -> AppTest:
    """Create a local account, sign in with it, and open Setup."""
    database = auth.auth_database()
    with contextlib.suppress(auth.AuthError):  # Already created earlier in this test.
        auth.create_user(
            database,
            username="dummy_user1",
            email="user1@example.org",
            password=PASSWORD,
            invite_code="test-invite",
            expected_invite_code="test-invite",
        )
    app = AppTest.from_file(str(APP), default_timeout=timeout).run()
    app.text_input[0].input("dummy_user1")
    app.text_input[1].input(PASSWORD)
    app.button[0].click().run()
    return app


def start_review(app: AppTest, use_case: str = "Research") -> AppTest:
    """Choose the default example folder and start its review queue."""
    if app.text_input:
        app.text_input[0].input(use_case)
        app.button[0].click().run()
    return app
