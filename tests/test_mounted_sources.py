# Copyright (c) 2026 SAFEHR Data
"""Exercise mounted source configuration on the Setup page."""

import os
import zipfile
from pathlib import Path

import pytest
from pydicom import data

from pixl_validate.folders import folder_use_case
from pixl_validate.reviews import reviewed_files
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


def test_jpeg_ls_dicom_in_zip_can_be_reviewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decode a JPEG-LS DICOM member through the mounted ZIP review flow."""
    mount = tmp_path / "mount"
    mount.mkdir()
    sample = data.get_testdata_file("MR_small_jpeg_ls_lossless.dcm", download=False)
    assert isinstance(sample, str)
    with zipfile.ZipFile(mount / "study.zip", "w") as archive:
        archive.write(sample, "series/image.dcm")
    monkeypatch.setenv("DICOM_MOUNTS", str(mount))
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))

    app = authenticated_app(15)
    app.radio[0].set_value("Mounted folders").run()
    app.text_input[0].input("Research")
    app.button[0].click().run()

    assert app.selectbox[0].options == ["study.zip/series/image.dcm"]
    assert len(app.get("image")) == 1
    assert not app.error
    assert not app.exception


def test_directory_of_zips_is_reviewed_as_studies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Queue every zip in a mount, treat each zip as a study, and skip bad zips."""
    mount = tmp_path / "ftps"
    mount.mkdir()
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    extract = mount / "test-extract"
    (extract / "site").mkdir(parents=True)
    first = extract / "study-1.zip"
    with zipfile.ZipFile(first, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        zipped.write(sample, "series/a.dcm")
        zipped.write(sample, "series/b.dcm")
    with zipfile.ZipFile(extract / "site" / "study-2.zip", "w") as zipped:
        zipped.write(sample, "c.dcm")
    (extract / "uploading.zip").write_bytes(b"PK\x03\x04 partial")
    with zipfile.ZipFile(extract / "notes.zip", "w") as zipped:
        zipped.writestr("notes.txt", "no DICOMs here")
    other = mount / "other-extract"
    other.mkdir()
    with zipfile.ZipFile(other / "study-3.zip", "w") as zipped:
        zipped.write(sample, "d.dcm")
    monkeypatch.setenv("DICOM_MOUNTS", str(mount))
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("REVIEW_DB", str(database))
    app = authenticated_app(15)
    app.radio[0].set_value("Mounted folders").run()
    assert app.selectbox[0].options == [
        str(other),
        str(extract),
        str(extract / "site"),
    ]
    assert "uploading.zip" in app.warning[0].value
    app.selectbox[0].select(str(extract)).run()
    app.text_input[0].input("Research")
    app.button[0].click().run()
    assert app.selectbox[0].options == [
        "site/study-2.zip/c.dcm",
        "study-1.zip/series/a.dcm",
        "study-1.zip/series/b.dcm",
    ]
    assert "uploading.zip" in app.warning[0].value
    assert len(app.get("image")) == 1
    app.selectbox[0].select("study-1.zip/series/a.dcm").run()
    app.button[0].click().run()
    assert "series/a.dcm — Valid: No PID found" in app.success[0].value
    assert not any("rejected because" in item.value for item in app.info)
    app.selectbox[0].select("study-1.zip/series/b.dcm").run()
    app.button[1].click().run()
    assert any(
        "Study study-1.zip rejected because of series: series/b.dcm" in item.value
        for item in app.info
    )
    assert app.selectbox[0].options == ["site/study-2.zip/c.dcm"]
    assert reviewed_files(database, "Research") == {
        str(first.resolve() / "series" / "a.dcm"),
        str(first.resolve() / "series" / "b.dcm"),
    }
    assert not app.exception
