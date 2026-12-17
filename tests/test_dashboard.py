# Copyright (c) 2026 SAFEHR Data
"""Exercise file review and durable decisions through the Streamlit UI."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest
from pydicom import data, dcmread
from streamlit.testing.v1 import AppTest

from pixl_validate.folders import folder_use_case
from pixl_validate.reviews import reviewed_files, save_review
from tests.test_support import authenticated_app, start_review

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
    app = start_review(authenticated_app(15))
    yield app
    assert not app.exception


def test_accept_and_reject(dashboard: AppTest, review_files: Path) -> None:
    """Persist both decisions with the right file, name, notes, and timestamp."""
    database = review_files.parent / "reviews.sqlite3"
    assert any(box.label == "DICOM file" for box in dashboard.selectbox)
    assert database.exists()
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
    dashboard.button[0].click().run()
    assert "a-multiframe.dcm — Valid: No PID found" in dashboard.success[0].value
    assert not dashboard.error
    dashboard.run()  # An ordinary rerun must not save a second decision.
    assert not dashboard.success

    dashboard.selectbox[0].select("b-single.dcm").run()
    assert len(dashboard.get("image")) == 1
    assert [item.value for item in dashboard.markdown].count("Image not found") == 1
    assert dashboard.text_area[0].value == ""
    dashboard.button[1].click().run()
    assert "b-single.dcm — Invalid: PID found" in dashboard.error[0].value
    assert not dashboard.success
    assert any("rejected because of series" in item.value for item in dashboard.info)
    assert any("No unreviewed" in item.value for item in dashboard.info)
    assert not dashboard.warning

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT filename, dicom_data, validator, accepted, notes, reviewed_at, "
            "review_uuid FROM reviews ORDER BY id",
        ).fetchall()
    assert [row[:5] for row in rows] == [
        (
            "a-multiframe.dcm",
            (review_files / "a-multiframe.dcm").read_bytes(),
            "dummy_user1",
            1,
            notes,
        ),
        (
            "b-single.dcm",
            (review_files / "b-single.dcm").read_bytes(),
            "dummy_user1",
            0,
            "",
        ),
    ]
    assert all(row[5] for row in rows)
    assert len({UUID(row[6]) for row in rows}) == len(rows)


def test_rejected_series_keeps_study_in_queue_and_survives_restart(
    review_files: Path,
) -> None:
    """Review remaining series before displaying the study-level rejection."""
    other_study = review_files / "other-study"
    other_study.mkdir()
    (other_study / "scan.dcm").write_bytes(
        (review_files / "b-single.dcm").read_bytes(),
    )
    app = start_review(authenticated_app(15))
    assert app.selectbox[0].options == [
        "a-multiframe.dcm",
        "b-single.dcm",
        "other-study/scan.dcm",
    ]
    app.text_area[0].input("Identifying information")
    app.button[1].click().run()
    assert app.selectbox[0].options == ["b-single.dcm", "other-study/scan.dcm"]
    assert not any("rejected because of series" in item.value for item in app.info)
    assert any("Invalid: PID found" in message.value for message in app.error)

    app = authenticated_app(15)
    app.selectbox[0].select(review_files).run()
    app.button[0].click().run()
    assert app.selectbox[0].options == ["b-single.dcm", "other-study/scan.dcm"]
    assert not any("rejected because of series" in item.value for item in app.info)
    app.button[0].click().run()
    assert app.selectbox[0].options == ["other-study/scan.dcm"]
    assert any("a-multiframe.dcm" in item.value for item in app.info)
    assert not app.error
    assert not app.exception
    with closing(sqlite3.connect(review_files.parent / "reviews.sqlite3")) as conn:
        assert conn.execute(
            "SELECT filename, accepted, notes FROM reviews ORDER BY id"
        ).fetchall() == [
            ("a-multiframe.dcm", 0, "Identifying information"),
            ("b-single.dcm", 1, ""),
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
    (review_files / "a-multiframe.dcm").write_bytes(b"not a DICOM file")
    dashboard.run()
    assert dashboard.error
    assert not dashboard.button
    with closing(
        sqlite3.connect(review_files.parent / "reviews.sqlite3")
    ) as connection:
        assert not connection.execute("PRAGMA table_info(reviews)").fetchall()


def test_metadata_only_file(dashboard: AppTest, review_files: Path) -> None:
    """Allow metadata inspection when no image frames are present."""
    path = review_files / "a-multiframe.dcm"
    dataset = dcmread(path)
    del dataset.PixelData
    dataset.save_as(path, enforce_file_format=True)
    dashboard.run()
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
    dashboard.button[0].click().run()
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
    assert not any(box.label == "DICOM file" for box in dashboard.selectbox)
    dashboard.checkbox[0].check().run()
    dashboard.text_input[0].input("Validation")
    dashboard.button[0].click().run()
    assert dashboard.caption[0].value == "Validator: dummy_user1"
    # AppTest retains an explicitly selected page across programmatic redirects.
    dashboard.switch_page("pages/review.py").run()
    dashboard.button[0].click().run()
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


def test_folder_and_use_case_queues(review_files: Path) -> None:
    """Persist queues across sessions, without mixing folders or use cases."""
    nested = review_files / "nested"
    nested.mkdir()
    (nested / "a-multiframe.dcm").write_bytes(
        (review_files / "a-multiframe.dcm").read_bytes(),
    )
    app = authenticated_app(15)
    app.selectbox[0].select(nested).run()
    app.text_input[0].input("Research")
    app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm"]
    assert app.success[0].value == "Review started for Research."
    app.button[1].click().run()
    assert app.error
    assert not app.selectbox
    assert any("No unreviewed" in item.value for item in app.info)
    assert not app.exception

    app = authenticated_app(15)
    app.selectbox[0].select(review_files)
    if app.text_input[0].disabled:
        app.button[0].click().run()
    else:
        app.text_input[0].input("Research")
        app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm", "b-single.dcm"]
    app.switch_page("pages/setup.py").run()
    app.selectbox[0].select(nested).run()
    app.checkbox[0].check().run()
    app.text_input[0].input("Another use case")
    app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm"]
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
        uuids = [
            row[0] for row in connection.execute("SELECT review_uuid FROM reviews")
        ]
    assert len({UUID(value) for value in uuids}) == len(uuids)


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
