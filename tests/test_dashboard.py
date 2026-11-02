# Copyright (c) 2026 SAFEHR Data
"""Exercise file review and durable decisions through the Streamlit UI."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from pydicom import data, dcmread
from streamlit.testing.v1 import AppTest

from pixl_validate.reviews import save_review

if TYPE_CHECKING:
    from collections.abc import Iterator

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def review_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create single- and multi-frame files from pydicom's bundled MR sample."""
    folder = tmp_path / "dicoms"
    folder.mkdir()
    path = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(path, str)
    dataset = dcmread(path)
    dataset.save_as(folder / "b-single.dcm", enforce_file_format=True)
    dataset.NumberOfFrames = 2
    dataset.PixelData *= 2
    dataset.save_as(folder / "a-multiframe.dcm", enforce_file_format=True)
    monkeypatch.setenv("DICOM_DIR", str(folder))
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))
    return folder


@pytest.fixture
def dashboard(review_files: Path) -> Iterator[AppTest]:
    """Start an app against temporary files and a temporary SQLite database."""
    assert review_files.is_dir()
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    yield app
    assert not app.exception


def test_accept_and_reject(dashboard: AppTest, review_files: Path) -> None:
    """Persist both decisions with the right file, name, notes, and timestamp."""
    database = review_files.parent / "reviews.sqlite3"
    assert not dashboard.selectbox
    assert not database.exists()
    dashboard.text_input[0].input("  ").run()
    assert not dashboard.selectbox
    dashboard.text_input[0].input("  Ada  ").run()
    assert len(dashboard.get("image")) == 2  # noqa: PLR2004
    assert len(dashboard.dataframe) == 1
    assert "PatientName" in dashboard.dataframe[0].value["Keyword"].to_list()
    notes = "O'Brien's review\nNo identifying text found."
    dashboard.text_area[0].input(notes)
    dashboard.button[0].click().run()
    assert dashboard.success
    dashboard.run()  # An ordinary rerun must not save a second decision.

    dashboard.selectbox[0].select("b-single.dcm").run()
    assert len(dashboard.get("image")) == 1
    assert dashboard.text_area[0].value == ""
    dashboard.button[1].click().run()
    assert dashboard.success

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT filename, dicom_data, validator, accepted, notes, reviewed_at "
            "FROM reviews ORDER BY id",
        ).fetchall()
    assert [row[:5] for row in rows] == [
        (
            "a-multiframe.dcm",
            (review_files / "a-multiframe.dcm").read_bytes(),
            "Ada",
            1,
            notes,
        ),
        (
            "b-single.dcm",
            (review_files / "b-single.dcm").read_bytes(),
            "Ada",
            0,
            "",
        ),
    ]
    assert all(row[5] for row in rows)


def test_empty_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty directory shows guidance instead of an unusable review form."""
    monkeypatch.setenv("DICOM_DIR", str(tmp_path))
    app = AppTest.from_file(str(APP)).run()
    app.text_input[0].input("Ada").run()
    assert not app.exception
    assert "No DICOM files" in app.info[0].value
    assert not app.button


def test_invalid_file(dashboard: AppTest, review_files: Path) -> None:
    """An unreadable dataset cannot receive an accidental approval."""
    (review_files / "a-multiframe.dcm").write_bytes(b"not a DICOM file")
    dashboard.text_input[0].input("Ada").run()
    assert dashboard.error
    assert not dashboard.button
    assert not (review_files.parent / "reviews.sqlite3").exists()


def test_metadata_only_file(dashboard: AppTest, review_files: Path) -> None:
    """Allow metadata inspection when no image frames are present."""
    path = review_files / "a-multiframe.dcm"
    dataset = dcmread(path)
    del dataset.PixelData
    dataset.save_as(path, enforce_file_format=True)
    dashboard.text_input[0].input("Ada").run()
    assert not dashboard.get("image")
    assert len(dashboard.dataframe) == 1
    assert "metadata only" in dashboard.info[0].value


def test_database_failure(
    dashboard: AppTest,
    review_files: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Do not announce success when the database cannot be opened."""
    monkeypatch.setenv("REVIEW_DB", str(review_files))  # A directory is not a DB.
    dashboard.text_input[0].input("Ada").run()
    dashboard.button[0].click().run()
    assert "Could not save" in dashboard.error[0].value
    assert not dashboard.success


def test_storage_requires_name(tmp_path: Path) -> None:
    """Enforce validator attribution even outside the Streamlit interface."""
    database = tmp_path / "reviews.sqlite3"
    with pytest.raises(ValueError, match="validator name"):
        save_review(
            database,
            filename="test.dcm",
            dicom_data=b"data",
            validator=" ",
            accepted=True,
        )
    assert not database.exists()
