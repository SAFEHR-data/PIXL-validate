# Copyright (c) 2026 SAFEHR Data
"""Exercise interactive administrator provisioning of local accounts."""

import getpass
import runpy
import sqlite3
import sys
from contextlib import closing
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from pixl_validate import auth, create_user
from tests.test_support import APP, PASSWORD


@pytest.fixture(autouse=True)
def terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide an interactive terminal and no command-line arguments."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys, "argv", ["create_user"])


def provide_details(
    monkeypatch: pytest.MonkeyPatch,
    *,
    username: str = "reviewer",
    email: str = "reviewer@example.org",
    password: str = PASSWORD,
    confirmation: str = PASSWORD,
) -> None:
    """Supply terminal responses without displaying passwords."""
    monkeypatch.setattr("builtins.input", Mock(side_effect=[username, email]))
    monkeypatch.setattr(getpass, "getpass", Mock(side_effect=[password, confirmation]))


def test_provisioned_account_can_log_in(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A manually provisioned user can log in without enabling signup."""
    monkeypatch.delenv("SIGNUP_INVITE_CODE")
    provide_details(monkeypatch)
    assert create_user.main() == 0
    assert PASSWORD not in capsys.readouterr().out
    with closing(sqlite3.connect(auth.auth_database())) as connection:
        stored = connection.execute("SELECT password_hash FROM users").fetchone()[0]
    assert stored.startswith("scrypt$")
    assert PASSWORD not in stored

    app = AppTest.from_file(str(APP), default_timeout=5).run()
    app.text_input[0].input("reviewer")
    app.text_input[1].input(PASSWORD)
    app.button[0].click().run()
    assert app.session_state["validator"] == "reviewer"
    assert not app.exception


@pytest.mark.parametrize(
    ("details", "message"),
    [
        ({"confirmation": "different"}, "Passwords do not match"),
        ({"username": "bad name"}, "Username"),
        ({"password": "short", "confirmation": "short"}, "at least"),
    ],
)
def test_invalid_details(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    details: dict[str, str],
    message: str,
) -> None:
    """Mismatched or invalid details fail without creating an account."""
    provide_details(monkeypatch, **details)
    assert create_user.main() == 1
    assert message in capsys.readouterr().err
    assert not auth.auth_database().exists()


def test_duplicate_user(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Duplicate users are reported instead of silently overwritten."""
    auth.provision_user(
        auth.auth_database(),
        username="reviewer",
        email="reviewer@example.org",
        password=PASSWORD,
    )
    provide_details(monkeypatch)
    assert create_user.main() == 1
    assert "already registered" in capsys.readouterr().err


def test_noninteractive_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Do not prompt for passwords when input could be echoed."""
    monkeypatch.setattr(sys, "argv", ["create_user"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert create_user.main() == 1
    assert "interactive terminal" in capsys.readouterr().err


@pytest.mark.parametrize("error", [EOFError(), KeyboardInterrupt()])
def test_cancelled_prompt(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: BaseException,
) -> None:
    """Interrupted prompts fail without creating an account."""
    monkeypatch.setattr("builtins.input", Mock(side_effect=error))
    assert create_user.main() == 1
    assert "cancelled" in capsys.readouterr().err


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database unavailable"),
        OSError("filesystem unavailable"),
    ],
)
def test_database_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    """Database and filesystem errors produce a nonzero result."""
    provide_details(monkeypatch)
    monkeypatch.setattr(auth, "provision_user", Mock(side_effect=error))
    assert create_user.main() == 1
    assert str(error) in capsys.readouterr().err


def test_password_echo_unavailable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Do not fall back to reading an echoed password."""
    monkeypatch.setattr(
        "builtins.input", Mock(side_effect=["reviewer", "reviewer@example.org"])
    )
    monkeypatch.setattr(
        getpass, "getpass", Mock(side_effect=getpass.GetPassWarning("no echo control"))
    )
    assert create_user.main() == 1
    assert "no echo control" in capsys.readouterr().err


def test_module_entrypoint_rejects_noninteractive_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The module returns a failing exit status without a terminal."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(create_user.__file__, run_name="__main__")
    assert exc.value.code == 1
