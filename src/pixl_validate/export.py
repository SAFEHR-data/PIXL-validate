# Copyright (c) 2026 SAFEHR Data
"""Export review data as Parquet, CSV, or a copy of the SQLite database."""

import csv
import os
import sqlite3
import sys
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from pixl_validate.reviews import create_reviews_table, review_history

EXPORT_LOCK = Lock()


def reviews_parquet(records: list[dict[str, str]]) -> bytes:
    """Store review metadata as Parquet, without the DICOM data."""
    output = BytesIO()
    pq.write_table(pa.Table.from_pylist(records), output)
    return output.getvalue()


def reviews_csv(records: list[dict[str, str]]) -> bytes:
    """Store review metadata as CSV, without the DICOM data."""
    output = StringIO(newline="")
    if records:
        writer = csv.DictWriter(output, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return output.getvalue().encode("utf-8")


def database_snapshot(database: Path) -> bytes:
    """
    Make a copy of the database.

    SQLite locks the database while copying.
    """
    with (
        closing(sqlite3.connect(database)) as source,
        closing(sqlite3.connect(":memory:")) as snapshot,
    ):
        source.backup(snapshot)  # locks reading and writing
        return snapshot.serialize()


def get_deployment_id(database: Path) -> str:
    """
    Return this deployment's ID, and create it the first time.

    The ID is saved in the database, so later exports add to the same file.
    """
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS deployment "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), deployment_id TEXT NOT NULL)"
        )
        # Does nothing if an ID is already saved.
        connection.execute(
            "INSERT OR IGNORE INTO deployment VALUES (1, ?)", (uuid4().hex,)
        )
        return connection.execute("SELECT deployment_id FROM deployment").fetchone()[0]


def export_file(folder: Path, deployment_id: str) -> Path:
    """Return the path of this deployment's own export file."""
    return folder / f"reviews-{deployment_id}.parquet"


def exported_reviews(output: Path) -> list[dict[str, str]]:
    """Read the reviews already in an export file."""
    return pq.read_table(output).to_pylist() if output.exists() else []


def count_unexported(
    database: Path, records: list[dict[str, str]], folder: Path
) -> int:
    """Count the reviews that are not in this deployment's export file."""
    exported = exported_reviews(export_file(folder, get_deployment_id(database)))
    seen = {record["Review UUID"] for record in exported}
    return sum(record["Review UUID"] not in seen for record in records)


def export_reviews(database: Path, folder: Path) -> tuple[int, int]:
    """
    Add new reviews to this deployment's file in the export folder.

    Each deployment writes only its own file, reviews-<deployment_id>.parquet,
    so deployments that share a folder never overwrite each other's reviews.
    Reviews already in the file are recognised by their UUID and not added again.
    No file is written when there are no reviews.

    Returns:
        The number of reviews added and the total in the file.

    """
    if database.exists():
        with closing(sqlite3.connect(database)) as connection, connection:
            create_reviews_table(connection)
    history = review_history(database)
    if not history:  # An empty file would break reading the folder.
        return 0, 0
    deployment_id = get_deployment_id(database)
    output = export_file(folder, deployment_id)
    exported = exported_reviews(output)
    seen = {record["Review UUID"] for record in exported}
    added = [
        {**record, "Deployment": deployment_id}
        for record in history
        if record["Review UUID"] not in seen
    ]
    records = added + exported
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f".{output.stem}.tmp"  # Pyarrow skips dot files.
    temporary.write_bytes(reviews_parquet(records))
    temporary.replace(output)
    return len(added), len(records)


def export_if_configured(database: Path) -> None:
    """
    Export the reviews if EXPORT_DIR is set.

    Exports run one at a time, because they share a temporary file. Two people
    saving a review at once could otherwise break each other's export.
    """
    if folder := os.environ.get("EXPORT_DIR"):
        with EXPORT_LOCK:
            export_reviews(database, Path(folder))


# Run with `python -m pixl_validate.export`. Set EXPORT_DIR.
if __name__ == "__main__":
    added, total = export_reviews(
        Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3")),
        Path(os.environ.get("EXPORT_DIR", "outputs/export")),
    )
    sys.stdout.write(f"Reviews added: {added}. Total: {total}.\n")
