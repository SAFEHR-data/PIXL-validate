# Copyright (c) 2026 SAFEHR Data
"""Exercise mounted source configuration on the Setup page."""

import os
from pathlib import Path

import pytest

from pixl_validate.folders import folder_use_case
from tests.test_support import authenticated_app

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_mount_selection_discovers_nested_dicoms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Offer readable mounts, recurse for files, and report unavailable paths."""
    first = tmp_path / "site-a"
    second = tmp_path / "site-b"
    (first / "nested").mkdir(parents=True)
    second.mkdir()
    (first / "nested" / "scan.dcm").touch()
    missing = tmp_path / "missing"
    mounts = os.pathsep.join(map(str, (first, second, missing)))
    monkeypatch.setenv("DICOM_MOUNTS", mounts)
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    app = authenticated_app()
    assert "No example DICOM" in app.info[0].value
    app.radio[0].set_value("Mounted folders").run()
    assert app.selectbox[0].options == [str(first)]
    assert "missing" in app.warning[0].value
    app.text_input[0].input("Research")
    app.button[0].click().run()
    assert app.selectbox[0].options == ["nested/scan.dcm"]
    assert folder_use_case(tmp_path / "reviews.sqlite3", first) == "Research"
    assert not app.exception


def test_empty_mounts_are_available_as_an_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty configured mount reports guidance and keeps the app usable."""
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("DICOM_MOUNTS", str(empty))
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    app = authenticated_app()
    app.radio[0].set_value("Mounted folders").run()
    assert "No readable DICOM files" in app.info[0].value
    assert not app.text_input
    assert not app.exception
