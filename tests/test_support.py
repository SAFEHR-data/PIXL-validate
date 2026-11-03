# Copyright (c) 2026 SAFEHR Data
"""Shared helpers for authenticated Streamlit tests."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def authenticated_app(timeout: int = 3) -> AppTest:
    """Sign in using one of the supported demo accounts."""
    app = AppTest.from_file(str(APP), default_timeout=timeout).run()
    app.text_input[0].input("dummy_user1")
    app.text_input[1].input("any password")
    app.button[0].click().run()
    return app


def start_review(app: AppTest, use_case: str = "Research") -> AppTest:
    """Choose the default example folder and start its review queue."""
    if app.text_input:
        app.text_input[0].input(use_case)
        app.button[0].click().run()
    return app
