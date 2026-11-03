# Copyright (c) 2026 SAFEHR Data
"""Persist the current use case for each review folder."""

import sqlite3
from contextlib import closing
from pathlib import Path


def folder_use_case(database: Path, directory: Path) -> str | None:
    """Load folder settings, or infer an unambiguous use case from past reviews."""
    if not database.exists():
        return None
    directory = directory.resolve()
    with closing(sqlite3.connect(database)) as connection:
        if connection.execute("PRAGMA table_info(review_folders)").fetchall():
            row = connection.execute(
                "SELECT use_case FROM review_folders WHERE directory = ?",
                (str(directory),),
            ).fetchone()
            if row:
                return row[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(reviews)")}
        if not {"use_case", "source_path"} <= columns:
            return None
        use_cases = {
            use_case
            for use_case, source_path in connection.execute(
                "SELECT DISTINCT use_case, source_path FROM reviews",
            )
            if use_case and source_path and Path(source_path).is_relative_to(directory)
        }
        return use_cases.pop() if len(use_cases) == 1 else None


def save_folder_use_case(database: Path, directory: Path, use_case: str) -> None:
    """Set a folder's use case without modifying historical review decisions."""
    use_case = use_case.strip()
    if not use_case:
        msg = "A use case is required."
        raise ValueError(msg)
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS review_folders "
            "(directory TEXT PRIMARY KEY, use_case TEXT NOT NULL)",
        )
        connection.execute(
            "INSERT INTO review_folders (directory, use_case) VALUES (?, ?) "
            "ON CONFLICT(directory) DO UPDATE SET use_case = excluded.use_case",
            (str(directory.resolve()), use_case),
        )
