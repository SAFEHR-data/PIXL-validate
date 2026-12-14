# Copyright (c) 2026 SAFEHR Data
"""Store file review decisions independently of the user interface."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pydicom import Dataset, dcmread
from pydicom.errors import InvalidDicomError

from pixl_validate.build_info import app_version
from pixl_validate.sources import study_of

# DICOM metadata stored with each review.
DICOM_TAGS = {
    "manufacturer": "Manufacturer",
    "study_instance_uid": "StudyInstanceUID",
    "modality": "Modality",
    "series_number": "SeriesNumber",
    "series_description": "SeriesDescription",
}


@dataclass(frozen=True)
class CurrentSeriesReview:
    """Current series paths used to calculate queue and study status."""

    key: str
    study_path: str
    series_path: str
    source_paths: tuple[str, ...]


def dicom_metadata(dicom_data: bytes) -> dict[str, str]:
    """Read the stored DICOM tags; any tag that cannot be read becomes ''."""
    try:
        dataset = dcmread(BytesIO(dicom_data), stop_before_pixels=True)
    except InvalidDicomError, OSError, ValueError:
        dataset = Dataset()
    metadata = {}
    for column, keyword in DICOM_TAGS.items():
        value = dataset.get(keyword)
        metadata[column] = "" if value is None else str(value)
    return metadata


def save_review(  # noqa: PLR0913 - Keep the stored fields explicit at the call site.
    database: Path,
    *,
    filename: str,
    dicom_data: bytes,
    validator: str,
    accepted: bool,
    notes: str = "",
    use_case: str = "",
    source_path: str = "",
    study_path: str = "",
    series_path: str = "",
    study_uid: str = "",
    series_uid: str = "",
    series_key: str = "",
) -> None:
    """Append a decision, a reviewed DICOM copy, and its metadata."""
    validator = validator.strip()
    if not validator:
        msg = "A validator name is required."
        raise ValueError(msg)

    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY,
                filename TEXT NOT NULL,
                dicom_data BLOB NOT NULL,
                validator TEXT NOT NULL,
                accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
                notes TEXT NOT NULL,
                reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        for column in (
            "use_case",
            "source_path",
            "study_path",
            "series_path",
            "study_uid",
            "series_uid",
            "series_key",
            *DICOM_TAGS,
            "app_version",
        ):
            if column not in columns:
                connection.execute(
                    f"ALTER TABLE reviews ADD COLUMN {column} TEXT NOT NULL DEFAULT ''",
                )
        connection.execute(
            """
            INSERT INTO reviews
                (filename, dicom_data, validator, accepted, notes,
                 use_case, source_path, study_path, series_path, study_uid,
                 series_uid, series_key, manufacturer, study_instance_uid,
                 modality, series_number, series_description, app_version)
            VALUES
                (:filename, :dicom_data, :validator, :accepted, :notes,
                 :use_case, :source_path, :study_path, :series_path, :study_uid,
                 :series_uid, :series_key, :manufacturer, :study_instance_uid,
                 :modality, :series_number, :series_description, :app_version)
            """,
            {
                "filename": filename,
                "dicom_data": dicom_data,
                "validator": validator,
                "accepted": accepted,
                "notes": notes,
                "use_case": use_case,
                "source_path": source_path,
                "study_path": study_path,
                "series_path": series_path,
                "study_uid": study_uid,
                "series_uid": series_uid,
                "series_key": series_key,
                **dicom_metadata(dicom_data),
                "app_version": app_version(),
            },
        )


def reviewed_files(database: Path, use_case: str) -> set[str]:
    """Return paths reviewed by anyone for this use case; leave old records intact."""
    if not database.exists():
        return set()
    with closing(sqlite3.connect(database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "source_path"} <= columns:
            return set()
        return {
            row[0]
            for row in connection.execute(
                "SELECT source_path FROM reviews "
                "WHERE use_case = ? AND source_path != ''",
                (use_case,),
            )
        }


def reviewed_series(database: Path, use_case: str) -> set[str]:
    """Return series decisions recorded for the requested use case."""
    if not database.exists():
        return set()
    with closing(sqlite3.connect(database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "series_key"} <= columns:
            return set()
        return {
            row[0]
            for row in connection.execute(
                "SELECT series_key FROM reviews "
                "WHERE use_case = ? AND series_key != ''",
                (use_case,),
            )
        }


def rejected_series(
    database: Path,
    use_case: str,
    current_series: Iterable[CurrentSeriesReview],
) -> dict[str, list[str]]:
    """Return completed rejected studies for series-level or legacy file reviews."""
    file_decisions, series_decisions = _review_decisions(database, use_case)
    grouped: dict[str, list[CurrentSeriesReview]] = {}
    for series in current_series:
        grouped.setdefault(series.study_path, []).append(series)

    completed = {
        study_path
        for study_path, series_items in grouped.items()
        if all(
            series.key in series_decisions
            or (
                bool(series.source_paths)
                and all(path in file_decisions for path in series.source_paths)
            )
            for series in series_items
        )
    }

    rejected: dict[str, list[str]] = {}
    for study_path in completed:
        for series in grouped[study_path]:
            accepted = (
                series_decisions[series.key]
                if series.key in series_decisions
                else all(file_decisions[path] for path in series.source_paths)
            )
            if accepted:
                continue
            try:
                relative_series = (
                    Path(series.series_path).relative_to(study_path).as_posix()
                )
            except ValueError:
                relative_series = Path(series.series_path).name
            rejected.setdefault(study_path, []).append(relative_series)
    return rejected


def _review_decisions(
    database: Path, use_case: str
) -> tuple[dict[str, bool], dict[str, bool]]:
    """Load current series and legacy file decisions from the review database."""
    if not database.exists():
        return {}, {}
    with closing(sqlite3.connect(database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "source_path"} <= columns:
            return {}, {}
        if "series_key" in columns:
            rows = connection.execute(
                "SELECT source_path, accepted, series_key FROM reviews "
                "WHERE use_case = ? AND source_path != '' ORDER BY rowid",
                (use_case,),
            )
        else:
            rows = connection.execute(
                "SELECT source_path, accepted, '' AS series_key FROM reviews "
                "WHERE use_case = ? AND source_path != '' ORDER BY rowid",
                (use_case,),
            )
        file_decisions: dict[str, bool] = {}
        series_decisions: dict[str, bool] = {}
        for source_path, accepted, series_key in rows:
            if series_key:
                series_decisions[series_key] = bool(accepted)
            else:
                file_decisions[source_path] = bool(accepted)
    return file_decisions, series_decisions


def rejected_studies(
    database: Path, use_case: str, series_paths: Iterable[str]
) -> dict[str, list[str]]:
    """
    Map completed rejected studies to the series that caused their rejection.

    Completion requires a decision for every current series path in the folder.
    The latest decision for each recorded path determines whether it is rejected.
    """
    if not database.exists():
        return {}
    with closing(sqlite3.connect(database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "source_path"} <= columns:
            return {}
        rows = connection.execute(
            "SELECT source_path, accepted FROM reviews "
            "WHERE use_case = ? AND source_path != '' "
            "ORDER BY rowid",
            (use_case,),
        )
        decisions = dict(rows)
        current_studies: dict[str, list[str]] = {}
        for source_path in series_paths:
            current_studies.setdefault(study_of(source_path), []).append(source_path)
        completed = {
            study
            for study, paths in current_studies.items()
            if all(path in decisions for path in paths)
        }
        studies: dict[str, list[str]] = {}
        for source_path, accepted in decisions.items():
            study = study_of(source_path)
            if not accepted and study in completed:
                studies.setdefault(study, []).append(
                    Path(source_path).relative_to(study).as_posix()
                )
        return studies


def review_history(database: Path) -> list[dict[str, str]]:
    """Read decision metadata without loading stored DICOM bytes or changing the DB."""
    if not database.exists():
        return []
    with closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not columns:
            return []
        fields = [
            "rowid AS 'Review ID'",
            "'' AS Study",  # placeholder
            "filename AS File",
            "validator AS Reviewer",
            "CASE accepted WHEN 1 THEN 'Accepted' ELSE 'Rejected' END AS Decision",
            "notes AS Notes",
        ]
        for column, label in (
            ("use_case", "Use case"),
            ("source_path", "Source path"),
            ("study_path", "Study path"),
            ("series_path", "Series path"),
            ("study_uid", "Grouped Study UID"),
            ("series_uid", "Series UID"),
            ("manufacturer", "Manufacturer"),
            ("study_instance_uid", "Study UID"),
            ("modality", "Modality"),
            ("series_number", "Series number"),
            ("series_description", "Series description"),
            ("reviewed_at", "Reviewed at (UTC)"),
            ("app_version", "App version"),
        ):
            expression = column if column in columns else "''"
            fields.append(f'{expression} AS "{label}"')
        query = "SELECT " + ", ".join(fields) + " FROM reviews ORDER BY rowid DESC"  # noqa: S608 - Fixed column names only.
        records = [
            {key: str(value) for key, value in dict(row).items()}
            for row in connection.execute(query)
        ]
    for record in records:
        record["Study"] = (
            Path(record["Study path"]).name
            if record["Study path"]
            else Path(record["Source path"]).parent.name
        )
    return records
