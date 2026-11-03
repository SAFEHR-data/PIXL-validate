# Copyright (c) 2026 SAFEHR Data
"""Shared Streamlit test helpers."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def authenticated_app(timeout: int = 3) -> AppTest:
    """Sign in using a supported demo account and open Setup."""
    app = AppTest.from_file(str(APP), default_timeout=timeout).run()
    app.text_input[0].input("dummy_user1")
    app.text_input[1].input("any password")
    app.button[0].click().run()
    return app
