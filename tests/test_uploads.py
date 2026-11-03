# Copyright (c) 2026 SAFEHR Data
"""Verify native folder-upload wiring, persistence, and safe upload paths."""

import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydicom import data
from streamlit.testing.v1 import AppTest

from pixl_validate.uploads import save_uploads

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_upload_batch_identity(tmp_path: Path) -> None:
    """Identical folders resume; changed files create a separate review batch."""
    files = [("folder/a.dcm", b"first"), ("folder/nested/a.dcm", b"second")]
    directory = save_uploads(tmp_path, files)
    assert (directory / "folder/a.dcm").read_bytes() == b"first"
    assert (directory / "folder/nested/a.dcm").read_bytes() == b"second"
    assert save_uploads(tmp_path, list(reversed(files))) == directory
    assert save_uploads(tmp_path, [("folder/a.dcm", b"changed")]) != directory
    assert (directory / "folder/a.dcm").read_bytes() == b"first"


@pytest.mark.parametrize(
    "name",
    [
        "../escape.dcm",
        "/absolute.dcm",
        "C:/scan.dcm",
        "x/../scan.dcm",
        "x\\scan.dcm",
        "notes.txt",
        "x//scan.dcm",
    ],
)
def test_invalid_upload_paths(tmp_path: Path, name: str) -> None:
    """Reject unsafe or unsupported filenames before creating any files."""
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        save_uploads(tmp_path, [(name, b"data")])
    assert not list(tmp_path.iterdir())


def test_duplicate_and_empty_uploads(tmp_path: Path) -> None:
    """Do not silently overwrite duplicate names or create an empty batch."""
    with pytest.raises(ValueError, match="duplicate"):
        save_uploads(tmp_path, [("a.dcm", b"one"), ("a.dcm", b"two")])
    with pytest.raises(ValueError, match="Select a folder"):
        save_uploads(tmp_path, [])
    assert not list(tmp_path.iterdir())


def test_upload_review_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upload through the page, save a decision, and resume the same batch later."""
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    content = Path(sample).read_bytes()
    examples = tmp_path / "examples"
    examples.mkdir()
    (examples / "example.dcm").write_bytes(content)
    monkeypatch.setenv("DICOM_DIR", str(examples))
    monkeypatch.setenv("UPLOAD_DIR", str(examples / "uploads"))
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("REVIEW_DB", str(database))
    uploaded = SimpleNamespace(name="local-folder/scan.dcm", getvalue=lambda: content)
    # AppTest cannot drive the OS dialog; inject the file it returns.
    with patch("streamlit.file_uploader", return_value=[uploaded]) as uploader:
        app = AppTest.from_file(str(APP), default_timeout=15).run()
        app.radio[0].set_value("Upload a folder").run()
        assert uploader.call_args.kwargs["accept_multiple_files"] == "directory"
        app.text_input[0].input("Ada")
        app.text_input[1].input("Research")
        app.button[0].click().run()
        assert app.selectbox[0].options == ["local-folder/scan.dcm"]
        assert app.get("image")
        app.button[0].click().run()
        assert app.success
        assert "No unreviewed" in app.info[0].value
        assert not app.exception

        app = AppTest.from_file(str(APP), default_timeout=15).run()
        assert app.selectbox[0].options == ["examples"]
        app.radio[0].set_value("Upload a folder").run()
        assert app.text_input[1].value == "Research"
        assert app.text_input[1].disabled
        app.text_input[0].input("Grace")
        app.button[0].click().run()
        assert "No unreviewed" in app.info[0].value
        assert not app.exception
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute(
            "SELECT filename, dicom_data, validator, use_case FROM reviews",
        ).fetchall() == [("local-folder/scan.dcm", content, "Ada", "Research")]


def test_empty_upload_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the reviewer form until an uploaded folder is available."""
    monkeypatch.setenv("DICOM_DIR", str(tmp_path))
    app = AppTest.from_file(str(APP)).run()
    app.radio[0].set_value("Upload a folder").run()
    assert app.get("file_uploader")
    assert not app.text_input
    assert "Choose a folder" in app.info[0].value
    assert not app.exception
