# Copyright (c) 2026 SAFEHR Data
"""Verify summary counts, filtering, and compatibility with existing databases."""

import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from streamlit.testing.v1 import AppTest

from pixl_validate.export import export_if_configured, reviews_parquet
from pixl_validate.reviews import rejected_studies, review_history, save_review
from tests.test_support import authenticated_app

APP = Path(__file__).resolve().parents[1] / "app.py"


def open_summary() -> AppTest:
    """Navigate to the summary without entering reviewer details."""
    app = authenticated_app()
    return app.switch_page("pages/summary.py").run()


def test_summary_filters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Count decisions rather than unique files, and filter every displayed table."""
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("REVIEW_DB", str(database))
    for use_case, reviewer, accepted, path in (
        ("Research", "Ada", True, "/dicoms/a/scan.dcm"),
        ("Research", "Ada", False, "/dicoms/a/scan.dcm"),
        ("Validation", "Grace", True, "/dicoms/b/scan.dcm"),
    ):
        save_review(
            database,
            filename="scan.dcm",
            dicom_data=b"not loaded by summary",
            validator=reviewer,
            accepted=accepted,
            notes="Checked",
            use_case=use_case,
            source_path=path,
        )
    app = open_summary()
    assert [metric.value for metric in app.metric] == ["3", "2", "1", "66.7%"]
    assert len(app.dataframe[1].value) == 3  # noqa: PLR2004
    assert "dicom_data" not in app.dataframe[1].value.columns
    assert {
        "Manufacturer",
        "Study UID",
        "Modality",
        "Series number",
        "Series description",
        "App version",
        "Review UUID",
    } <= set(app.dataframe[1].value.columns)
    assert app.dataframe[1].value["Notes"].to_list() == ["Checked"] * 3
    assert app.dataframe[1].value["Study"].to_list() == ["b", "a", "a"]
    app.multiselect[0].select("Research").run()
    assert [metric.value for metric in app.metric] == ["2", "1", "1", "50.0%"]
    assert app.dataframe[0].value["Use case"].to_list() == ["Research"]
    app.multiselect[3].select("Rejected").run()
    assert [metric.value for metric in app.metric] == ["1", "0", "1", "0.0%"]
    app.multiselect[1].select("/dicoms/b").run()
    assert [metric.value for metric in app.metric] == ["0", "0", "0", "—"]
    assert not app.dataframe
    assert "No reviews match" in app.info[0].value
    app.multiselect[0].unselect("Research")
    app.multiselect[3].unselect("Rejected")
    app.multiselect[2].select("Grace").run()
    assert [metric.value for metric in app.metric] == ["1", "1", "0", "100.0%"]
    assert not app.exception


def test_parquet_download() -> None:
    """The Parquet download reads back as the same review rows."""
    rows = [{"Study": "a", "Notes": "Checked"}]
    assert pq.read_table(BytesIO(reviews_parquet(rows))).to_pylist() == rows


def test_empty_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty history needs no reviewer identity and creates no database."""
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("REVIEW_DB", str(database))
    app = open_summary()
    assert "No reviews" in app.info[0].value
    assert not database.exists()
    assert not app.exception


def test_legacy_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Old reviews remain visible without schema migration or missing-field errors."""
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("REVIEW_DB", str(database))
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE reviews (filename TEXT, validator TEXT, accepted INTEGER, "
            "notes TEXT, dicom_data BLOB)",
        )
        connection.execute(
            "INSERT INTO reviews VALUES ('old.dcm', 'Ada', 1, '', X'00')"
        )
    app = open_summary()
    assert app.metric[0].value == "1"
    assert app.dataframe[0].value["Use case"].to_list() == ["Not recorded"]
    assert review_history(database)[0]["Source path"] == ""
    with closing(sqlite3.connect(database)) as connection:
        assert "use_case" not in {
            row[1] for row in connection.execute("PRAGMA table_info(reviews)")
        }
    assert not app.exception


def test_summary_database_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report an unreadable database without displaying misleading zero counts."""
    monkeypatch.setenv("REVIEW_DB", str(tmp_path))
    app = open_summary()
    assert "Could not prepare downloads" in app.error[0].value
    assert not app.metric
    assert not app.exception


def test_rejected_studies_require_complete_latest_decisions(tmp_path: Path) -> None:
    """Only completed studies with a latest rejected decision are rejected."""
    database = tmp_path / "reviews.sqlite3"
    paths = [f"/dicoms/study1/{name}" for name in ("a.dcm", "b.dcm", "c.dcm")]
    for name, accepted in (
        ("a.dcm", True),
        ("b.dcm", False),
    ):
        save_review(
            database,
            filename=name,
            dicom_data=b"x",
            validator="Ada",
            accepted=accepted,
            use_case="Research",
            source_path=f"/dicoms/study1/{name}",
        )
    assert rejected_studies(database, "Research", paths) == {}
    save_review(
        database,
        filename="c.dcm",
        dicom_data=b"x",
        validator="Ada",
        accepted=True,
        use_case="Research",
        source_path=paths[2],
    )
    assert rejected_studies(database, "Research", paths) == {
        str(Path("/dicoms/study1")): ["b.dcm"],
    }
    assert rejected_studies(database, "Other", paths) == {}
    save_review(
        database,
        filename="b.dcm",
        dicom_data=b"x",
        validator="Grace",
        accepted=True,
        use_case="Research",
        source_path=paths[1],
    )
    assert rejected_studies(database, "Research", paths) == {}
    assert len(review_history(database)) == 4  # noqa: PLR2004
    save_review(
        database,
        filename="c.dcm",
        dicom_data=b"x",
        validator="Grace",
        accepted=False,
        use_case="Research",
        source_path=paths[2],
    )
    assert rejected_studies(database, "Research", paths) == {
        str(Path("/dicoms/study1")): ["c.dcm"],
    }
    assert (
        rejected_studies(database, "Research", [*paths, "/dicoms/study1/new.dcm"]) == {}
    )
    assert rejected_studies(database, "Research", paths[:2]) == {
        str(Path("/dicoms/study1")): ["c.dcm"],
    }
    assert rejected_studies(database, "Research", []) == {}


@pytest.mark.parametrize(
    ("export_dir", "new_reviews", "expected"),
    [
        pytest.param("export", ["b.dcm"], ["Export now"], id="1 exported, 1 not"),
        pytest.param("export", [], [], id="all exported"),
        pytest.param("", ["b.dcm"], [], id="export not set up"),
    ],
)
def test_export_button_only_when_needed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    export_dir: str,
    new_reviews: list[str],
    expected: list[str],
) -> None:
    """
    Check the export button only shows when there is something to export.

    It should be hidden when every review is exported, and when no export
    folder is set up, because clicking it would then do nothing.
    """
    database = tmp_path / "reviews.sqlite3"
    monkeypatch.setenv("EXPORT_DIR", export_dir and str(tmp_path / export_dir))
    monkeypatch.setenv("DEPLOYMENT_ID", "gae-1")
    for filename in ["a.dcm", *new_reviews]:
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )
        if filename == "a.dcm":
            export_if_configured(database)  # Does nothing if not set up.

    app = open_summary()
    shown = [button.label for button in app.button if button.label == "Export now"]
    assert shown == expected, f"Expected export buttons {expected}, got {shown}"
    assert not app.exception, "The summary page should load without errors"


def test_export_button_exports_reviews(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Check that clicking the export button exports the missing reviews.

    The page should then say so and hide the button, so the user knows
    there is nothing left to export.
    """
    database, folder = tmp_path / "reviews.sqlite3", tmp_path / "export"
    monkeypatch.setenv("EXPORT_DIR", str(folder))
    monkeypatch.setenv("DEPLOYMENT_ID", "gae-1")
    for filename in ("a.dcm", "b.dcm"):
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )

    app = open_summary()
    next(button for button in app.button if button.label == "Export now").click().run()

    files = sorted(pq.read_table(folder).column("File").to_pylist())
    assert files == ["a.dcm", "b.dcm"], f"Expected both reviews exported, got {files}"
    messages = [message.value for message in app.success]
    assert messages == ["All 2 reviews have been exported."], (
        f"The page should say all reviews are exported, got {messages}"
    )
    assert "Export now" not in [button.label for button in app.button], (
        "The button should be hidden after exporting"
    )
    assert not app.exception, "The summary page should load without errors"
