# Copyright (c) 2026 SAFEHR Data
"""Store file review decisions independently of the user interface."""

import sqlite3
from contextlib import closing
from pathlib import Path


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
    """Append a decision and a copy of the reviewed file to a SQLite database."""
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
        for column in ("use_case", "source_path"):
            if column not in columns:
                connection.execute(
                    f"ALTER TABLE reviews ADD COLUMN {column} TEXT NOT NULL DEFAULT ''",
                )
        connection.execute(
            """
            INSERT INTO reviews
                (filename, dicom_data, validator, accepted, notes,
                 use_case, source_path)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (filename, dicom_data, validator, accepted, notes, use_case, source_path),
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


def rejected_studies(database: Path, use_case: str) -> dict[str, list[str]]:
    """
    Map each rejected study folder to the series files that caused the rejection.

    A study is a folder and a series is a DICOM file: one rejected series rejects
    the whole study.
    """
    if not database.exists():
        return {}
    with closing(sqlite3.connect(database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "source_path"} <= columns:
            return {}
        rows = connection.execute(
            "SELECT source_path FROM reviews "
            "WHERE use_case = ? AND accepted = 0 AND source_path != '' "
            "ORDER BY rowid",
            (use_case,),
        )
        studies: dict[str, list[str]] = {}
        for (source_path,) in rows:
            path = Path(source_path)
            series = studies.setdefault(str(path.parent), [])
            if path.name not in series:
                series.append(path.name)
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
            "filename AS File",
            "validator AS Reviewer",
            "CASE accepted WHEN 1 THEN 'Accepted' ELSE 'Rejected' END AS Decision",
            "notes AS Notes",
        ]
        for column, label in (
            ("use_case", "Use case"),
            ("source_path", "Source path"),
            ("reviewed_at", "Reviewed at (UTC)"),
        ):
            expression = column if column in columns else "''"
            fields.append(f'{expression} AS "{label}"')
        query = "SELECT " + ", ".join(fields) + " FROM reviews ORDER BY rowid DESC"  # noqa: S608 - Fixed column names only.
        return [
            {key: str(row[key]) for key in row.keys()}  # noqa: SIM118 - sqlite3.Row iterates over values.
            for row in connection.execute(query)
        ]
