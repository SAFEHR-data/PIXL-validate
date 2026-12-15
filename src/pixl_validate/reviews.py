# Copyright (c) 2026 SAFEHR Data
"""Store file review decisions independently of the user interface."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from io import BytesIO
from pathlib import Path
from uuid import uuid4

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


def create_reviews_table(connection: sqlite3.Connection) -> None:
    """
    Create the reviews table, or bring a table from an older version up to date.

    Older tables get the columns added since, and their reviews get a UUID.
    The export needs this too, so an old database can be exported before
    anyone saves a new review in it.
    """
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
        *DICOM_TAGS,
        "app_version",
        "review_uuid",
    ):
        if column not in columns:
            connection.execute(
                f"ALTER TABLE reviews ADD COLUMN {column} TEXT NOT NULL DEFAULT ''",
            )
    if "review_uuid" not in columns:  # Give existing reviews an ID.
        connection.executemany(
            "UPDATE reviews SET review_uuid = ? WHERE rowid = ?",
            [
                (str(uuid4()), rowid)
                for (rowid,) in connection.execute("SELECT rowid FROM reviews")
            ],
        )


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
) -> None:
    """Append a decision, a copy of the reviewed file, and its DICOM metadata."""
    validator = validator.strip()
    if not validator:
        msg = "A validator name is required."
        raise ValueError(msg)

    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        create_reviews_table(connection)
        connection.execute(
            """
            INSERT INTO reviews
                (filename, dicom_data, validator, accepted, notes,
                 use_case, source_path, manufacturer, study_instance_uid,
                 modality, series_number, series_description, app_version,
                 review_uuid)
            VALUES
                (:filename, :dicom_data, :validator, :accepted, :notes,
                 :use_case, :source_path, :manufacturer, :study_instance_uid,
                 :modality, :series_number, :series_description, :app_version,
                 :review_uuid)
            """,
            {
                "filename": filename,
                "dicom_data": dicom_data,
                "validator": validator,
                "accepted": accepted,
                "notes": notes,
                "use_case": use_case,
                "source_path": source_path,
                **dicom_metadata(dicom_data),
                "app_version": app_version(),
                "review_uuid": str(uuid4()),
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
            ("manufacturer", "Manufacturer"),
            ("study_instance_uid", "Study UID"),
            ("modality", "Modality"),
            ("series_number", "Series number"),
            ("series_description", "Series description"),
            ("reviewed_at", "Reviewed at (UTC)"),
            ("app_version", "App version"),
            ("review_uuid", "Review UUID"),
        ):
            expression = column if column in columns else "''"
            fields.append(f'{expression} AS "{label}"')
        query = "SELECT " + ", ".join(fields) + " FROM reviews ORDER BY rowid DESC"  # noqa: S608 - Fixed column names only.
        records = [
            {key: str(value) for key, value in dict(row).items()}
            for row in connection.execute(query)
        ]
    for record in records:
        record["Study"] = Path(record["Source path"]).parent.name
    return records
