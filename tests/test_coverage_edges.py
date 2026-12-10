# Copyright (c) 2026 SAFEHR Data
"""Exercise exceptional and empty-input branches in shared helpers."""

import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydicom.dataset import Dataset

from dicom.extract_data import _frame_count
from pixl_validate import example_function
from pixl_validate.data_source import example_folder, mounted_folder, uploaded_folder
from pixl_validate.folders import folder_use_case, save_folder_use_case
from pixl_validate.reviews import rejected_studies, review_history, reviewed_files
from pixl_validate.uploads import save_uploads


def test_example_function() -> None:
    """Cover the small public package example."""
    assert example_function("left", "right") == "leftright"


def test_invalid_number_of_frames() -> None:
    """Reject nonnumeric and nonpositive frame counts."""
    dataset = Dataset()
    with (
        patch.object(Dataset, "get", return_value="bad"),
        pytest.raises(ValueError, match="Invalid NumberOfFrames: 'bad'"),
    ):
        _frame_count(dataset)
    with (
        patch.object(Dataset, "get", return_value=0),
        pytest.raises(ValueError, match="Invalid NumberOfFrames: 0"),
    ):
        _frame_count(dataset)


def test_upload_destination_escape_and_modified_existing_file(tmp_path: Path) -> None:
    """Reject upload symlinks and changed contents in a stable batch."""
    root = tmp_path / "uploads"
    files = [("nested/scan.dcm", b"pixels")]
    batch = save_uploads(root, files)
    target = batch / "nested/scan.dcm"
    target.unlink()
    outside = tmp_path / "outside.dcm"
    outside.touch()
    target.symlink_to(outside)
    with pytest.raises(ValueError, match="outside"):
        save_uploads(root, files)
    target.unlink()
    save_uploads(root, files)
    target.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        save_uploads(root, files)


def test_upload_failure_and_example_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report invalid uploads and roots without example data."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    upload = SimpleNamespace(name="../unsafe.dcm", getvalue=lambda: b"data")
    with (
        patch("pixl_validate.data_source.st.file_uploader", return_value=[upload]),
        patch("pixl_validate.data_source.st.error") as error,
        patch("pixl_validate.data_source.st.caption"),
    ):
        assert uploaded_folder() is None
        error.assert_called_once()
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    with patch("pixl_validate.data_source.st.info") as info:
        assert example_folder() is None
        info.assert_called_once()


def test_unreadable_mount_and_example_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report filesystem errors while scanning mounted and example roots."""
    mount = tmp_path / "mount"
    mount.mkdir()
    monkeypatch.setenv("DICOM_MOUNTS", str(mount))
    with (
        patch.object(Path, "rglob", side_effect=OSError("permission denied")),
        patch("pixl_validate.data_source.st.warning") as warning,
        patch("pixl_validate.data_source.st.info") as info,
    ):
        assert mounted_folder() is None
        warning.assert_called_once()
        info.assert_called_once()
    root = tmp_path / "examples"
    root.mkdir()
    monkeypatch.setenv("DICOM_DIR", str(root))
    with (
        patch.object(Path, "rglob", side_effect=OSError("permission denied")),
        patch("pixl_validate.data_source.st.error") as error,
    ):
        assert example_folder() is None
        error.assert_called_once()


def test_legacy_review_schema_and_empty_history(tmp_path: Path) -> None:
    """Handle missing, empty, and legacy review schemas."""
    database = tmp_path / "reviews.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE reviews (filename TEXT, validator TEXT, "
            "accepted INTEGER, notes TEXT)"
        )
    assert folder_use_case(database, tmp_path) is None
    assert reviewed_files(database, "case") == set()
    assert rejected_studies(database, "case", []) == {}
    assert review_history(database) == []
    database.unlink()
    assert reviewed_files(database, "case") == set()
    assert rejected_studies(database, "case", []) == {}
    assert review_history(database) == []
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE other (value TEXT)")
    assert review_history(database) == []


def test_blank_folder_use_case(tmp_path: Path) -> None:
    """Reject an empty use case before persisting folder settings."""
    with pytest.raises(ValueError, match="use case is required"):
        save_folder_use_case(tmp_path / "reviews.sqlite3", tmp_path, " ")
