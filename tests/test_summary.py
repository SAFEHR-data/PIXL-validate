# Copyright (c) 2026 SAFEHR Data
"""Verify summary counts, filtering, and compatibility with existing databases."""

import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from streamlit.testing.v1 import AppTest

from pages.summary import reviews_parquet
from pixl_validate.reviews import (
    CurrentSeriesReview,
    rejected_series,
    rejected_studies,
    review_history,
    reviewed_series,
    save_review,
)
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


def test_series_decisions_complete_study_and_replace_older_decisions(
    tmp_path: Path,
) -> None:
    """Track one decision per series and use the latest series decision."""
    database = tmp_path / "reviews.sqlite3"
    study_path = "/dicoms/study"
    current = [
        CurrentSeriesReview(
            "series-a",
            study_path,
            f"{study_path}/series-a",
            ("/dicoms/study/series-a/MR001.dcm",),
        ),
        CurrentSeriesReview(
            "series-b",
            study_path,
            f"{study_path}/series-b",
            ("/dicoms/study/series-b/MR001.dcm",),
        ),
    ]
    for key, path, accepted in (
        ("series-a", current[0].series_path, False),
        ("series-b", current[1].series_path, True),
    ):
        save_review(
            database,
            filename=Path(path).name,
            dicom_data=b"representative DICOM",
            validator="Ada",
            accepted=accepted,
            use_case="Research",
            source_path=f"{path}/MR001.dcm",
            study_path=study_path,
            series_path=path,
            study_uid="1.2.3",
            series_uid=key,
            series_key=key,
        )

    assert reviewed_series(database, "Research") == {"series-a", "series-b"}
    assert rejected_series(database, "Research", current) == {
        study_path: ["series-a"],
    }
    history = review_history(database)
    assert history[0]["Study path"] == study_path
    assert history[0]["Series path"] == current[1].series_path

    save_review(
        database,
        filename="MR001.dcm",
        dicom_data=b"representative DICOM",
        validator="Grace",
        accepted=True,
        use_case="Research",
        source_path="/dicoms/study/series-a/MR001.dcm",
        study_path=study_path,
        series_path=current[0].series_path,
        study_uid="1.2.3",
        series_uid="series-a",
        series_key="series-a",
    )
    assert rejected_series(database, "Research", current) == {}


def test_series_status_uses_complete_legacy_file_history(tmp_path: Path) -> None:
    """Treat a legacy series as complete only after every current file is reviewed."""
    database = tmp_path / "reviews.sqlite3"
    current = CurrentSeriesReview(
        key="series-a",
        study_path="/dicoms/study",
        series_path="/dicoms/study/series-a",
        source_paths=(
            "/dicoms/study/series-a/MR001.dcm",
            "/dicoms/study/series-a/MR002.dcm",
        ),
    )
    for path, accepted in ((current.source_paths[0], True),):
        save_review(
            database,
            filename=Path(path).name,
            dicom_data=b"legacy file",
            validator="Ada",
            accepted=accepted,
            use_case="Research",
            source_path=path,
        )
    assert rejected_series(database, "Research", [current]) == {}

    save_review(
        database,
        filename=Path(current.source_paths[1]).name,
        dicom_data=b"legacy file",
        validator="Ada",
        accepted=False,
        use_case="Research",
        source_path=current.source_paths[1],
    )
    assert rejected_series(database, "Research", [current]) == {
        current.study_path: ["series-a"],
    }
    assert rejected_studies(database, "Research", []) == {}


def test_series_status_supports_legacy_schema_and_external_series_path(
    tmp_path: Path,
) -> None:
    """Read legacy file decisions and safely label a series outside the study."""
    database = tmp_path / "reviews.sqlite3"
    current = CurrentSeriesReview(
        "series-a", "/study", "/other/series-a", ("/study/image001.dcm",)
    )
    assert reviewed_series(database, "Research") == set()
    assert rejected_series(database, "Research", [current]) == {}
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE reviews (filename TEXT)")
    assert reviewed_series(database, "Research") == set()
    assert rejected_series(database, "Research", [current]) == {}
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("DROP TABLE reviews")
        connection.execute(
            "CREATE TABLE reviews (use_case TEXT, source_path TEXT, accepted INTEGER)"
        )
        connection.execute(
            "INSERT INTO reviews VALUES (?, ?, ?)",
            ("Research", current.source_paths[0], 0),
        )
    assert reviewed_series(database, "Research") == set()
    assert rejected_series(database, "Research", [current]) == {"/study": ["series-a"]}
