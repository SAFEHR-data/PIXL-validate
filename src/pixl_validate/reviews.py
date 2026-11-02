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
        connection.execute(
            """
            INSERT INTO reviews (filename, dicom_data, validator, accepted, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (filename, dicom_data, validator, accepted, notes),
        )
