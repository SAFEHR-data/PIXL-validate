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
    app.text_input[1].input("Research")
    yield app
    assert not app.exception


def test_accept_and_reject(dashboard: AppTest, review_files: Path) -> None:
    """Persist both decisions with the right file, name, notes, and timestamp."""
    database = review_files.parent / "reviews.sqlite3"
    assert not any(box.label == "DICOM file" for box in dashboard.selectbox)
    assert not database.exists()
    dashboard.text_input[0].input("  ")
    dashboard.button[0].click().run()
    assert not any(box.label == "DICOM file" for box in dashboard.selectbox)
    dashboard.text_input[0].input("  Ada  ")
    dashboard.button[0].click().run()
    assert not dashboard.text_input
    assert len(dashboard.get("image")) == 2  # noqa: PLR2004
    assert len(dashboard.dataframe) == 1
    left, right = dashboard.get("column")[:2]
    assert len(left.get("image")) == 2  # noqa: PLR2004
    assert not left.get("dataframe")
    assert len(right.get("dataframe")) == 1
    assert not right.get("image")
    assert "PatientName" in dashboard.dataframe[0].value["Keyword"].to_list()
    notes = "O'Brien's review\nNo identifying text found."
    dashboard.text_area[0].input(notes)
    dashboard.button[0].click().run()
    assert dashboard.success
    dashboard.run()  # An ordinary rerun must not save a second decision.

    dashboard.selectbox[0].select("b-single.dcm").run()
    assert len(dashboard.get("image")) == 1
    assert [item.value for item in dashboard.markdown].count("Image not found") == 1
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
    app.text_input[1].input("Research")
    app.text_input[0].input("Ada")
    app.button[0].click().run()
    assert not app.exception
    assert "No unreviewed DICOM files" in app.info[0].value
    assert not app.button


def test_invalid_file(dashboard: AppTest, review_files: Path) -> None:
    """An unreadable dataset cannot receive an accidental approval."""
    (review_files / "a-multiframe.dcm").write_bytes(b"not a DICOM file")
    dashboard.text_input[0].input("Ada")
    dashboard.button[0].click().run()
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
    dashboard.text_input[0].input("Ada")
    dashboard.button[0].click().run()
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
    dashboard.text_input[0].input("Ada")
    dashboard.button[0].click().run()
    assert "Could not load folder settings" in dashboard.error[0].value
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


def test_review_requires_name(dashboard: AppTest) -> None:
    """Opening the review page directly still requires reviewer details."""
    dashboard.switch_page("pages/review.py").run()
    assert dashboard.text_input
    assert not any(box.label == "DICOM file" for box in dashboard.selectbox)


def test_change_reviewer(dashboard: AppTest, review_files: Path) -> None:
    """Returning to reviewer details updates attribution for later decisions."""
    dashboard.text_input[0].input("Ada")
    dashboard.button[0].click().run()
    dashboard.switch_page("pages/reviewer.py").run()
    assert dashboard.text_input[0].value == "Ada"
    assert not any(box.label == "DICOM file" for box in dashboard.selectbox)
    dashboard.text_input[0].input("Grace")
    dashboard.button[0].click().run()
    assert dashboard.caption[0].value == "Validator: Grace"
    # AppTest retains an explicitly selected page across programmatic redirects.
    dashboard.switch_page("pages/review.py").run()
    dashboard.button[0].click().run()
    with closing(
        sqlite3.connect(review_files.parent / "reviews.sqlite3")
    ) as connection:
        assert connection.execute("SELECT validator FROM reviews").fetchall() == [
            ("Grace",),
        ]


def test_use_case_required(dashboard: AppTest) -> None:
    """Require a nonblank use case before starting a review."""
    dashboard.text_input[0].input("Ada")
    dashboard.text_input[1].input(" ")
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
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    app.selectbox[0].select(nested).run()
    app.text_input[0].input("Ada")
    app.text_input[1].input("Research")
    app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm"]
    app.button[1].click().run()
    assert app.success
    assert not app.selectbox
    assert "No unreviewed" in app.info[0].value
    assert not app.exception

    app = AppTest.from_file(str(APP), default_timeout=15).run()
    app.text_input[0].input("Grace")
    assert app.text_input[1].value == "Research"
    app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm", "b-single.dcm"]
    app.switch_page("pages/reviewer.py").run()
    app.selectbox[0].select(nested).run()
    app.checkbox[0].check().run()
    app.text_input[1].input("Another use case")
    app.button[0].click().run()
    assert app.selectbox[0].options == ["a-multiframe.dcm"]
    assert not app.exception


def test_legacy_database_migration(tmp_path: Path) -> None:
    """Preserve existing decisions while adding queue context to new records."""
    from pixl_validate.reviews import reviewed_files  # noqa: PLC0415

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
            "SELECT filename, use_case FROM reviews ORDER BY rowid",
        ).fetchall() == [("old.dcm", ""), ("new.dcm", "Research")]


def test_folder_settings_persist_before_decisions(review_files: Path) -> None:
    """A saved folder use case is prefilled and can be explicitly edited."""
    from pixl_validate.folders import folder_use_case  # noqa: PLC0415

    app = AppTest.from_file(str(APP), default_timeout=15).run()
    app.text_input[0].input("Ada")
    app.text_input[1].input("Research")
    app.button[0].click().run()
    database = review_files.parent / "reviews.sqlite3"
    assert folder_use_case(database, review_files) == "Research"

    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.text_input[1].value == "Research"
    assert app.text_input[1].disabled
    app.checkbox[0].check().run()
    assert not app.text_input[1].disabled
    app.text_input[0].input("Grace")
    app.text_input[1].input("Validation")
    app.button[0].click().run()
    assert folder_use_case(database, review_files) == "Validation"
    assert not app.exception


def test_folder_use_case_from_existing_reviews(review_files: Path) -> None:
    """Recover an unambiguous previous use case without choosing among conflicts."""
    from pixl_validate.folders import folder_use_case  # noqa: PLC0415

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
