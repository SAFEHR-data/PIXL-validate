# Copyright (c) 2026 SAFEHR Data
"""Exercise mounted source configuration on the Setup page."""

import os
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from pydicom import data, dcmread
from streamlit.testing.v1 import AppTest

from pixl_validate.data_source import example_folder
from pixl_validate.folders import folder_use_case
from pixl_validate.reviews import reviewed_files
from tests.test_support import authenticated_app

APP = Path(__file__).resolve().parents[1] / "app.py"


def dicom_bytes(
    sample: str,
    *,
    study_uid: str,
    series_uid: str,
    instance: int,
    description: str,
) -> bytes:
    """Create a named study/series/instance from pydicom's bundled sample."""
    dataset = dcmread(sample)
    dataset.StudyInstanceUID = study_uid
    dataset.SeriesInstanceUID = series_uid
    dataset.StudyDescription = description
    dataset.SeriesDescription = description
    dataset.SeriesNumber = 1
    dataset.InstanceNumber = instance
    dataset.SOPInstanceUID = f"{series_uid}.{instance}"
    dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
    output = BytesIO()
    dataset.save_as(output, enforce_file_format=True)
    return output.getvalue()


def click_review_button(app: AppTest, label: str) -> None:
    """Submit a review decision without depending on Zoom button positions."""
    next(item for item in app.button if item.label == label).click().run()


def test_mount_selection_discovers_nested_dicoms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Offer readable mounts, recurse for files, and report unavailable paths."""
    first = tmp_path / "site-a"
    second = tmp_path / "site-b"
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    path = first / "study" / "series" / "scan001.dcm"
    path.parent.mkdir(parents=True)
    path.write_bytes(
        dicom_bytes(
            sample,
            study_uid="1.2.3.1",
            series_uid="1.2.3.2",
            instance=1,
            description="Mounted scan",
        )
    )
    second.mkdir()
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
    assert len(app.selectbox[0].options) == 1
    assert "Mounted scan" in app.selectbox[0].options[0]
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


def test_generated_example_root_ignores_legacy_example_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Select the canonical generated root instead of older flat sample folders."""
    root = tmp_path / "outputs"
    examples = root / "examples" / "patient-studies-250"
    study = examples / "study-mr" / "series-mr"
    study.mkdir(parents=True)
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    (study / "MR001.dcm").write_bytes(Path(sample).read_bytes())
    legacy = root / "example-mri"
    legacy.mkdir(parents=True)
    (legacy / "MR_small.dcm").write_bytes(Path(sample).read_bytes())
    old_examples = root / "examples" / "multiple-instances" / "old-study"
    old_examples.mkdir(parents=True)
    (old_examples / "MR001.dcm").write_bytes(Path(sample).read_bytes())
    old_patients = root / "examples" / "patient-studies" / "old-study"
    old_patients.mkdir(parents=True)
    (old_patients / "MR001.dcm").write_bytes(Path(sample).read_bytes())
    monkeypatch.setenv("DICOM_DIR", str(root))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))

    app = authenticated_app()

    assert app.selectbox[0].options == ["patient-studies-250"]
    assert not app.exception


@pytest.mark.parametrize(
    "folder", ["patient-studies", "multi-series-studies", "multiple-instances", ""]
)
def test_legacy_generated_example_roots_are_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    """Keep earlier generated example roots usable when newer roots are absent."""
    root = tmp_path / "outputs"
    examples = root / "examples" / folder
    examples.mkdir(parents=True)
    (examples / "image001.dcm").write_bytes(b"example")
    monkeypatch.setenv("DICOM_DIR", str(root))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    with patch(
        "pixl_validate.data_source.st.selectbox", return_value=examples.resolve()
    ):
        assert example_folder() == examples.resolve()


def test_jpeg_ls_dicom_in_zip_can_be_reviewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decode a JPEG-LS DICOM member through the mounted ZIP review flow."""
    mount = tmp_path / "mount"
    mount.mkdir()
    sample = data.get_testdata_file("MR_small_jpeg_ls_lossless.dcm", download=False)
    assert isinstance(sample, str)
    with zipfile.ZipFile(mount / "study.zip", "w") as archive:
        archive.writestr(
            "patient/study/series/MR001.dcm",
            dicom_bytes(
                sample,
                study_uid="1.2.3.1",
                series_uid="1.2.3.2",
                instance=1,
                description="Compressed MR",
            ),
        )
    monkeypatch.setenv("DICOM_MOUNTS", str(mount))
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))

    app = authenticated_app(15)
    app.radio[0].set_value("Mounted folders").run()
    app.text_input[0].input("Research")
    app.button[0].click().run()

    assert len(app.selectbox[0].options) == 1
    assert "Compressed MR" in app.selectbox[0].options[0]
    assert len(app.get("image")) == 1
    assert not app.error
    assert not app.exception


def test_study_scope_selects_one_study_inside_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Select a virtual study within a ZIP without reviewing its siblings."""
    mount = tmp_path / "mount"
    mount.mkdir()
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    with zipfile.ZipFile(mount / "studies.zip", "w") as archive:
        for number in (1, 2):
            archive.writestr(
                f"patient/study{number}/series/image001.dcm",
                dicom_bytes(
                    sample,
                    study_uid=f"1.2.{number}",
                    series_uid=f"1.2.{number}.1",
                    instance=1,
                    description=f"Study {number}",
                ),
            )
    monkeypatch.setenv("DICOM_MOUNTS", str(mount))
    monkeypatch.setenv("DICOM_DIR", str(tmp_path / "examples"))
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))

    app = authenticated_app(15)
    app.radio[0].set_value("Mounted folders").run()
    app.radio[1].set_value("One study").run()
    study = next(option for option in app.selectbox[1].options if "study2" in option)
    app.selectbox[1].select(study).run()
    app.text_input[0].input("Research")
    app.button[0].click().run()

    assert len(app.selectbox[0].options) == 1
    assert "Study 2" in app.selectbox[0].options[0]
    click_review_button(app, "Valid: no PID found")
    assert any("No unreviewed DICOM series" in item.value for item in app.info)
    assert not app.exception


def test_directory_of_zips_is_reviewed_as_studies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Queue one decision per series across ZIP members and allow more studies."""
    mount = tmp_path / "ftps"
    mount.mkdir()
    sample = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(sample, str)
    extract = mount / "test-extract"
    (extract / "site").mkdir(parents=True)
    first = extract / "study-1.zip"
    with zipfile.ZipFile(first, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr(
            "patient/study/series/MR001.dcm",
            dicom_bytes(
                sample,
                study_uid="1.2.3.1",
                series_uid="1.2.3.2",
                instance=1,
                description="Study one",
            ),
        )
        zipped.writestr(
            "patient/study/series/MR002.dcm",
            dicom_bytes(
                sample,
                study_uid="1.2.3.1",
                series_uid="1.2.3.2",
                instance=2,
                description="Study one",
            ),
        )
    with zipfile.ZipFile(extract / "site" / "study-2.zip", "w") as zipped:
        zipped.writestr(
            "patient/other-study/series/CT001.dcm",
            dicom_bytes(
                sample,
                study_uid="1.2.9.1",
                series_uid="1.2.9.2",
                instance=1,
                description="Study two",
            ),
        )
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
    assert {
        description
        for description in ("Study one", "Study two")
        if any(description in option for option in app.selectbox[0].options)
    } == {"Study one", "Study two"}
    study_one = next(
        option for option in app.selectbox[0].options if "Study one" in option
    )
    assert "(2 instances)" in study_one
    assert "uploading.zip" in app.warning[0].value
    assert len(app.get("image")) == 2  # noqa: PLR2004
    app.selectbox[0].select(study_one).run()
    click_review_button(app, "Invalid: PID found")
    assert any(
        "Study study rejected because of series: series" in item.value
        for item in app.info
    )
    assert len(app.selectbox[0].options) == 1
    assert "Study two" in app.selectbox[0].options[0]
    click_review_button(app, "Valid: no PID found")
    assert any("No unreviewed DICOM series" in item.value for item in app.info)
    assert reviewed_files(database, "Research") == {
        str(first.resolve() / "patient" / "study" / "series" / "MR001.dcm"),
        str(
            (extract / "site" / "study-2.zip").resolve()
            / "patient"
            / "other-study"
            / "series"
            / "CT001.dcm"
        ),
    }
    assert not app.exception
