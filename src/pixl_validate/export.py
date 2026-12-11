# Copyright (c) 2026 SAFEHR Data
"""Export review data as Parquet, CSV, or a copy of the SQLite database."""

import csv
import sqlite3
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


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
