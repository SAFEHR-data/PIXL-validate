# Copyright (c) 2026 SAFEHR Data
"""Export review data as Parquet, CSV, or a copy of the SQLite database."""

import csv
import os
import sqlite3
import sys
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from pixl_validate.reviews import review_history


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


def export_reviews(database: Path, folder: Path, deployment_id: str) -> tuple[int, int]:
    """
    Add new reviews to reviews.parquet in the export folder.

    Reviews already in the file are recognised by their UUID and not added again.

    Returns:
        The number of reviews added and the total in the file.

    """
    output = folder / "reviews.parquet"
    exported = pq.read_table(output).to_pylist() if output.exists() else []
    seen = {record["Review UUID"] for record in exported}
    added = [
        {**record, "Deployment": deployment_id}
        for record in review_history(database)
        # Reviews saved before UUIDs existed get one at the app's next save.
        if record["Review UUID"] and record["Review UUID"] not in seen
    ]
    records = added + exported  # Newest first, like the review history.
    folder.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_bytes(reviews_parquet(records))
    temporary.replace(output)  # A crash never leaves a half-written file.
    return len(added), len(records)


# Run with `python -m pixl_validate.export`. Set EXPORT_DIR and DEPLOYMENT_ID.
if __name__ == "__main__":
    added, total = export_reviews(
        Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3")),
        Path(os.environ.get("EXPORT_DIR", "outputs/export")),
        os.environ.get("DEPLOYMENT_ID", ""),
    )
    sys.stdout.write(f"Reviews added: {added}. Total: {total}.\n")
