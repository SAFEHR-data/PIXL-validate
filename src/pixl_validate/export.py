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


def export_file(folder: Path, deployment_id: str) -> Path:
    """Return the path of this deployment's own export file."""
    if not deployment_id:
        msg = "Set a deployment ID, so each deployment has its own export file."
        raise ValueError(msg)
    return folder / f"reviews-{deployment_id}.parquet"


def exported_reviews(output: Path) -> list[dict[str, str]]:
    """Read the reviews already in an export file."""
    return pq.read_table(output).to_pylist() if output.exists() else []


def count_unexported(
    records: list[dict[str, str]], folder: Path, deployment_id: str
) -> int:
    """Count the reviews that are not in this deployment's export file."""
    exported = exported_reviews(export_file(folder, deployment_id))
    seen = {record["Review UUID"] for record in exported}
    return sum(record["Review UUID"] not in seen for record in records)


def export_reviews(database: Path, folder: Path, deployment_id: str) -> tuple[int, int]:
    """
    Add new reviews to this deployment's file in the export folder.

    Each deployment writes only its own file, reviews-<deployment_id>.parquet,
    so deployments that share a folder never overwrite each other's reviews.
    Reviews already in the file are recognised by their UUID and not added again.
    No file is written when there are no reviews.

    Returns:
        The number of reviews added and the total in the file.

    Raises:
        ValueError: If deployment_id is empty, as deployments would then
            share one file.

    """
    output = export_file(folder, deployment_id)
    if database.exists():
        with closing(sqlite3.connect(database)) as connection, connection:
            create_reviews_table(connection)
    exported = exported_reviews(output)
    seen = {record["Review UUID"] for record in exported}
    added = [
        {**record, "Deployment": deployment_id}
        for record in review_history(database)
        if record["Review UUID"] not in seen
    ]
    records = added + exported
    if not records:  # An empty file would break reading the folder.
        return 0, 0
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
            export_reviews(database, Path(folder), os.environ.get("DEPLOYMENT_ID", ""))


# Run with `python -m pixl_validate.export`. Set EXPORT_DIR and DEPLOYMENT_ID.
if __name__ == "__main__":
    added, total = export_reviews(
        Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3")),
        Path(os.environ.get("EXPORT_DIR", "outputs/export")),
        os.environ.get("DEPLOYMENT_ID", ""),
    )
    sys.stdout.write(f"Reviews added: {added}. Total: {total}.\n")
