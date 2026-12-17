# Copyright (c) 2026 SAFEHR Data
"""Exercise file review and durable decisions through the Streamlit UI."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydicom import data, dcmread
from streamlit.testing.v1 import AppTest

from pixl_validate.folders import folder_use_case
from pixl_validate.reviews import reviewed_files, reviewed_series, save_review
from tests.test_support import authenticated_app, start_review

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def review_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create two canonical single-slice series from pydicom's bundled MR sample."""
    folder = tmp_path / "dicoms"
    folder.mkdir()
    path = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(path, str)
    sample = dcmread(path)
    brain = folder / "study" / "series-mr"
    ct = folder / "study" / "series-ct"
    brain.mkdir(parents=True)
    ct.mkdir(parents=True)
    for instance, filename in ((1, "MR001.dcm"), (2, "MR002.dcm")):
        dataset = sample.copy()
        dataset.StudyInstanceUID = "1.2.3.1"
        dataset.StudyDescription = "Test study"
        dataset.SeriesInstanceUID = "1.2.3.2"
        dataset.SeriesNumber = 1
        dataset.SeriesDescription = "Brain MRI"
        dataset.InstanceNumber = instance
        dataset.SOPInstanceUID = f"1.2.3.2.{instance}"
        dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
        dataset.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        dataset.ImagePositionPatient = [0, 0, instance]
        if "NumberOfFrames" in dataset:
            del dataset.NumberOfFrames
        dataset.save_as(brain / filename, enforce_file_format=True)

    ct_dataset = sample.copy()
    ct_dataset.StudyInstanceUID = "1.2.3.1"
    ct_dataset.StudyDescription = "Test study"
    ct_dataset.SeriesInstanceUID = "1.2.3.3"
    ct_dataset.SeriesNumber = 2
    ct_dataset.SeriesDescription = "CT series"
    ct_dataset.InstanceNumber = 1
    ct_dataset.SOPInstanceUID = "1.2.3.3.1"
    ct_dataset.file_meta.MediaStorageSOPInstanceUID = ct_dataset.SOPInstanceUID
    ct_dataset.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    ct_dataset.ImagePositionPatient = [0, 0, 1]
    ct_dataset.save_as(ct / "CT001.dcm", enforce_file_format=True)
    monkeypatch.setenv("DICOM_DIR", str(folder))
    monkeypatch.setenv("REVIEW_DB", str(tmp_path / "reviews.sqlite3"))
    return folder


@pytest.fixture
def dashboard(review_files: Path) -> Iterator[AppTest]:
    """Start an app against temporary files and a temporary SQLite database."""
    assert review_files.is_dir()
    app = start_review(authenticated_app(15))
    yield app
    assert not app.exception


def click_review_button(app: AppTest, label: str) -> None:
    """Submit the requested review form action despite per-image Zoom buttons."""
    button = next(item for item in app.button if item.label == label)
    button.click().run()


def test_accept_and_reject(dashboard: AppTest, review_files: Path) -> None:
    """Persist one decision for each series with the correct representative file."""
    database = review_files.parent / "reviews.sqlite3"
    assert any(box.label == "DICOM series" for box in dashboard.selectbox)
    assert database.exists()
    brain_series = next(
        option for option in dashboard.selectbox[0].options if "Brain MRI" in option
    )
    dashboard.selectbox[0].select(brain_series).run()
    assert len(dashboard.get("image")) == 2  # noqa: PLR2004
    assert len(dashboard.dataframe) == 1
    first_image_column, last_image_column = dashboard.get("column")[:2]
    assert len(first_image_column.get("image")) == 1
    assert len(last_image_column.get("image")) == 1
    assert not first_image_column.get("dataframe")
    assert not last_image_column.get("dataframe")
    assert "PatientName" in dashboard.dataframe[0].value["Keyword"].to_list()
    notes = "O'Brien's review\nNo identifying text found."
    dashboard.text_area[0].input(notes)
    click_review_button(dashboard, "Valid: no PID found")
    assert "Brain MRI" in dashboard.success[0].value
    assert "Valid: No PID found" in dashboard.success[0].value
    assert not dashboard.error
    dashboard.run()  # An ordinary rerun must not save a second decision.
    assert not dashboard.success

    ct_series = next(
        option for option in dashboard.selectbox[0].options if "CT series" in option
    )
    dashboard.selectbox[0].select(ct_series).run()
    assert len(dashboard.get("image")) == 1
    assert [item.value for item in dashboard.markdown].count("Image not found") == 1
    assert dashboard.text_area[0].value == ""
    click_review_button(dashboard, "Invalid: PID found")
    assert "CT series" in dashboard.error[0].value
    assert not dashboard.success
    assert any("rejected because of series" in item.value for item in dashboard.info)
    assert any("No unreviewed DICOM series" in item.value for item in dashboard.info)
    assert not dashboard.warning

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT filename, dicom_data, validator, accepted, notes, reviewed_at, "
            "series_key "
            "FROM reviews ORDER BY id",
        ).fetchall()
    assert [row[:5] for row in rows] == [
        (
            "study/series-mr/MR001.dcm",
            (review_files / "study/series-mr/MR001.dcm").read_bytes(),
            "dummy_user1",
            1,
            notes,
        ),
        (
            "study/series-ct/CT001.dcm",
            (review_files / "study/series-ct/CT001.dcm").read_bytes(),
            "dummy_user1",
            0,
            "",
        ),
    ]
    assert all(row[5] for row in rows)
    assert all(row[6] for row in rows)
    assert reviewed_series(database, "Research") == {row[6] for row in rows}
    assert reviewed_files(database, "Research") == {
        str((review_files / "study/series-mr/MR001.dcm").resolve()),
        str((review_files / "study/series-ct/CT001.dcm").resolve()),
    }


def test_zoom_button_opens_full_resolution_view(dashboard: AppTest) -> None:
    """Expose the interactive full-resolution viewer from each image panel."""
    next(item for item in dashboard.button if item.label == "Zoom").click().run()

    assert any(
        "scroll to zoom, drag to pan" in item.value for item in dashboard.caption
    )
    assert not dashboard.exception


def test_study_scope_shares_decisions_with_folder_scope(review_files: Path) -> None:
    """Review one study, then resume the remaining work in folder mode."""
    other_series = review_files / "other-study" / "series-other"
    other_series.mkdir(parents=True)
    dataset = dcmread(review_files / "study" / "series-ct" / "CT001.dcm")
    dataset.StudyInstanceUID = "1.2.4"
    dataset.SeriesInstanceUID = "1.2.4.1"
    dataset.SeriesDescription = "Other study series"
    dataset.SOPInstanceUID = "1.2.4.1.1"
    dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
    dataset.save_as(other_series / "CT001.dcm", enforce_file_format=True)

    app = authenticated_app(15)
    app.radio[1].set_value("One study").run()
    study_option = next(
        option for option in app.selectbox[1].options if option.startswith("study —")
    )
    app.selectbox[1].select(study_option).run()
    app.text_input[0].input("Research")
    app.button[0].click().run()
    assert all(
        "Other study series" not in option for option in app.selectbox[0].options
    )
    assert len(app.selectbox[0].options) == 2  # noqa: PLR2004
    click_review_button(app, "Valid: no PID found")
    app.switch_page("pages/setup.py").run()
    app.radio[1].set_value("Entire folder").run()
    app.button[0].click().run()
    assert len(app.selectbox[0].options) == 2  # noqa: PLR2004
    assert any("Other study series" in option for option in app.selectbox[0].options)
    assert not app.exception


def test_missing_selected_study_cannot_fall_back_to_folder(review_files: Path) -> None:
    """Stop review if the selected study disappears after setup."""
    app = authenticated_app(15)
    app.radio[1].set_value("One study").run()
    app.text_input[0].input("Research")
    app.button[0].click().run()
    (review_files / "study").rename(review_files / "renamed-study")
    app.run()
    assert any(
        "selected study is no longer available" in item.value for item in app.error
    )
    assert not any(button.label == "Valid: no PID found" for button in app.button)
    assert not app.exception


def test_rejected_series_keeps_study_in_queue_and_survives_restart(
    review_files: Path,
) -> None:
    """Wait for all series in a study before showing its rejection."""
    other_series = review_files / "other-study" / "series-other"
    other_series.mkdir(parents=True)
    other_dataset = dcmread(review_files / "study" / "series-ct" / "CT001.dcm")
    other_dataset.StudyInstanceUID = "1.2.4"
    other_dataset.SeriesInstanceUID = "1.2.4.1"
    other_dataset.StudyDescription = "Other study"
    other_dataset.SeriesDescription = "Other series"
    other_dataset.InstanceNumber = 1
    other_dataset.SOPInstanceUID = "1.2.4.1.1"
    other_dataset.file_meta.MediaStorageSOPInstanceUID = other_dataset.SOPInstanceUID
    other_dataset.save_as(other_series / "CT001.dcm", enforce_file_format=True)
    app = start_review(authenticated_app(15))
    assert {
        description
        for description in ("Brain MRI", "CT series", "Other series")
        if any(description in option for option in app.selectbox[0].options)
    } == {"Brain MRI", "CT series", "Other series"}
    brain_series = next(
        option for option in app.selectbox[0].options if "Brain MRI" in option
    )
    app.selectbox[0].select(brain_series).run()
    app.text_area[0].input("Identifying information")
    click_review_button(app, "Invalid: PID found")
    assert {
        description
        for description in ("CT series", "Other series")
        if any(description in option for option in app.selectbox[0].options)
    } == {"CT series", "Other series"}
    assert not any("rejected because of series" in item.value for item in app.info)
    assert any("Invalid: PID found" in message.value for message in app.error)

    app = authenticated_app(15)
    app.selectbox[0].select(review_files).run()
    app.button[0].click().run()
    click_review_button(app, "Valid: no PID found")
    assert len(app.selectbox[0].options) == 1
    assert any(
        "Study study rejected because of series: series-mr" in item.value
        for item in app.info
    )
    click_review_button(app, "Valid: no PID found")
    assert any("No unreviewed DICOM series" in item.value for item in app.info)
    assert not app.error
    assert not app.exception
    with closing(sqlite3.connect(review_files.parent / "reviews.sqlite3")) as conn:
        assert conn.execute(
            "SELECT filename, accepted, notes FROM reviews ORDER BY id"
        ).fetchall() == [
            (
                "study/series-mr/MR001.dcm",
                0,
                "Identifying information",
            ),
            ("study/series-ct/CT001.dcm", 1, ""),
            ("other-study/series-other/CT001.dcm", 1, ""),
        ]


def test_empty_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty directory shows guidance instead of an unusable review form."""
    monkeypatch.setenv("DICOM_DIR", str(tmp_path))
    app = authenticated_app()
    assert not app.exception
    assert "No example DICOM files" in app.info[0].value
    assert not app.button


def test_invalid_file(dashboard: AppTest, review_files: Path) -> None:
    """An unreadable dataset cannot receive an accidental approval."""
    (review_files / "study" / "series-mr" / "MR001.dcm").write_bytes(
        b"not a DICOM file"
    )
    dashboard.run()
    assert dashboard.error
    assert not dashboard.button
    with closing(
        sqlite3.connect(review_files.parent / "reviews.sqlite3")
    ) as connection:
        assert not connection.execute("PRAGMA table_info(reviews)").fetchall()


def test_metadata_only_file(dashboard: AppTest, review_files: Path) -> None:
    """Allow metadata inspection when no image frames are present."""
    for path in (review_files / "study" / "series-mr").glob("*.dcm"):
        dataset = dcmread(path)
        del dataset.PixelData
        dataset.save_as(path, enforce_file_format=True)
    dashboard.run()
    brain_series = next(
        option for option in dashboard.selectbox[0].options if "Brain MRI" in option
    )
    dashboard.selectbox[0].select(brain_series).run()
    assert not dashboard.get("image")
    assert len(dashboard.dataframe) == 1
    placeholders = [
        item.value for item in dashboard.markdown if item.value == "Image not found"
    ]
    assert placeholders == ["Image not found", "Image not found"]


def test_database_failure(
    dashboard: AppTest,
    review_files: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Do not announce success when the database cannot be opened."""
    monkeypatch.setenv("REVIEW_DB", str(review_files))  # A directory is not a DB.
    click_review_button(dashboard, "Valid: no PID found")
    dashboard.run()
    assert "Could not load reviews" in dashboard.error[0].value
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


def test_logged_in_username_is_validator(dashboard: AppTest) -> None:
    """The login username is the validator shown on the review page."""
    assert dashboard.caption[0].value == "Validator: dummy_user1"


def test_change_reviewer(dashboard: AppTest, review_files: Path) -> None:
    """Returning to reviewer details updates attribution for later decisions."""
    dashboard.switch_page("pages/setup.py").run()
    assert dashboard.text_input[0].value == "Research"
    assert not any(box.label == "DICOM series" for box in dashboard.selectbox)
    dashboard.checkbox[0].check().run()
    dashboard.text_input[0].input("Validation")
    dashboard.button[0].click().run()
    assert dashboard.caption[0].value == "Validator: dummy_user1"
    # AppTest retains an explicitly selected page across programmatic redirects.
    dashboard.switch_page("pages/review.py").run()
    click_review_button(dashboard, "Valid: no PID found")
    with closing(
        sqlite3.connect(review_files.parent / "reviews.sqlite3")
    ) as connection:
        assert connection.execute("SELECT validator FROM reviews").fetchall() == [
            ("dummy_user1",),
        ]


def test_use_case_required(dashboard: AppTest) -> None:
    """Require a nonblank use case before starting a review."""
    dashboard.switch_page("pages/setup.py").run()
    dashboard.checkbox[0].check().run()
    dashboard.text_input[0].input(" ")
    dashboard.button[0].click().run()
    assert dashboard.error
    assert not dashboard.dataframe


def test_folder_and_use_case_queues(
    review_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Persist queues across sessions, without mixing folders or use cases."""
    nested = review_files / "nested"
    nested_series = nested / "study" / "series" / "MR001.dcm"
    nested_series.parent.mkdir(parents=True)
    nested_dataset = dcmread(review_files / "study" / "series-mr" / "MR001.dcm")
    nested_dataset.StudyInstanceUID = "1.2.3.8"
    nested_dataset.SeriesInstanceUID = "1.2.3.8.1"
    nested_dataset.StudyDescription = "Nested study"
    nested_dataset.SeriesDescription = "Nested series"
    nested_dataset.SOPInstanceUID = "1.2.3.8.1.1"
    nested_dataset.file_meta.MediaStorageSOPInstanceUID = nested_dataset.SOPInstanceUID
    nested_dataset.save_as(nested_series, enforce_file_format=True)
    monkeypatch.setenv("DICOM_DIR", str(nested))
    app = authenticated_app(15)
    app.text_input[0].input("Research")
    app.button[0].click().run()
    assert len(app.selectbox[0].options) == 1
    assert app.success[0].value == "Review started for Research."
    click_review_button(app, "Invalid: PID found")
    assert app.error
    assert not app.selectbox
    assert any("No unreviewed DICOM series" in item.value for item in app.info)
    assert not app.exception

    monkeypatch.setenv("DICOM_DIR", str(review_files))
    app = authenticated_app(15)
    if app.text_input[0].disabled:
        app.button[0].click().run()
    else:
        app.text_input[0].input("Research")
        app.button[0].click().run()
    assert {
        description
        for description in ("Brain MRI", "CT series")
        if any(description in option for option in app.selectbox[0].options)
    } == {"Brain MRI", "CT series"}
    app.switch_page("pages/setup.py").run()
    monkeypatch.setenv("DICOM_DIR", str(nested))
    app.run()
    app.checkbox[0].check().run()
    app.text_input[0].input("Another use case")
    app.button[0].click().run()
    assert len(app.selectbox[0].options) == 1
    assert not app.exception


def test_legacy_database_migration(tmp_path: Path) -> None:
    """Preserve existing decisions while adding queue context to new records."""
    database = tmp_path / "reviews.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE reviews (filename TEXT, dicom_data BLOB, validator TEXT, "
            "accepted INTEGER, notes TEXT)",
        )
        connection.execute(
            "INSERT INTO reviews VALUES ('old.dcm', X'00', 'Ada', 1, '')",
        )
    assert reviewed_files(database, "Research") == set()
    save_review(
        database,
        filename="new.dcm",
        dicom_data=b"new",
        validator="Grace",
        accepted=True,
        use_case="Research",
        source_path="/dicoms/new.dcm",
    )
    assert reviewed_files(database, "Research") == {"/dicoms/new.dcm"}
    assert reviewed_files(database, "Other") == set()
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute(
            "SELECT filename, use_case, manufacturer, study_instance_uid "
            "FROM reviews ORDER BY rowid",
        ).fetchall() == [("old.dcm", "", "", ""), ("new.dcm", "Research", "", "")]


def test_folder_settings_persist_before_decisions(review_files: Path) -> None:
    """A saved folder use case is prefilled and can be explicitly edited."""
    app = authenticated_app(15)
    app.text_input[0].input("Research")
    app.button[0].click().run()
    database = review_files.parent / "reviews.sqlite3"
    assert folder_use_case(database, review_files) == "Research"

    app = authenticated_app(15)
    assert app.text_input[0].value == "Research"
    assert app.text_input[0].disabled
    app.checkbox[0].check().run()
    assert not app.text_input[0].disabled
    app.text_input[0].input("Validation")
    app.button[0].click().run()
    assert folder_use_case(database, review_files) == "Validation"
    assert not app.exception


def test_folder_use_case_from_existing_reviews(review_files: Path) -> None:
    """Recover an unambiguous previous use case without choosing among conflicts."""
    database = review_files.parent / "reviews.sqlite3"
    for use_case in ("Research", "Validation"):
        save_review(
            database,
            filename="b-single.dcm",
            dicom_data=b"data",
            validator="Ada",
            accepted=True,
            use_case=use_case,
            source_path=str(review_files / "b-single.dcm"),
        )
        expected = "Research" if use_case == "Research" else None
        assert folder_use_case(database, review_files) == expected
    assert folder_use_case(database, review_files / "other") is None
