# Copyright (c) 2026 SAFEHR Data
"""Store file review decisions independently of the user interface."""

import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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
