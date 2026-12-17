# Copyright (c) 2026 SAFEHR Data
"""Inspect recorded decisions and statistics across review sessions."""

import os
import sqlite3
from pathlib import Path

import streamlit as st

from pixl_validate.export import (
    count_unexported,
    database_snapshot,
    export_if_configured,
    reviews_csv,
    reviews_parquet,
)
from pixl_validate.reviews import review_history
from pixl_validate.session import set_flash, show_flash
from pixl_validate.sources import study_of


def main() -> None:
    """Filter review history and calculate statistics for the displayed decisions."""
    if not st.session_state.get("authenticated"):
        set_flash("Please sign in to continue.", level="info")
        st.switch_page("pages/login.py")
        return
    st.title("Review summary")
    show_flash()
    st.caption(
        "Statistics count saved decisions, including repeat reviews. "
        "All statistics and tables follow the filters below.",
    )
    st.button("Refresh")
    database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    show_downloads(database)
    st.divider()
    if st.button("Delete review database", type="secondary"):
        confirm_database_deletion(database)
    try:
        records = review_history(database)
    except (sqlite3.Error, OSError) as exc:
        st.error(f"Could not load review history: {exc}")
        return
    if not records:
        st.info("No reviews have been recorded yet.")
        return
    show_export_status(database, records)

    for row in records:
        row["Folder"] = (
            Path(study_of(row["Source path"])).as_posix() if row["Source path"] else ""
        )
    filters = {}
    for column, label in zip(
        st.columns(4),
        ("Use case", "Folder", "Reviewer", "Decision"),
        strict=True,
    ):
        filters[label] = column.multiselect(
            label,
            sorted({row[label] for row in records}),
            format_func=lambda value: value or "Not recorded",
        )
    records = [
        row
        for row in records
        if all(not values or row[label] in values for label, values in filters.items())
    ]
    total = len(records)
    accepted = sum(row["Decision"] == "Accepted" for row in records)
    total_column, accepted_column, rejected_column, rate_column = st.columns(4)
    total_column.metric("Reviews", total)
    accepted_column.metric("Accepted", accepted)
    rejected_column.metric("Rejected", total - accepted)
    rate_column.metric("Acceptance rate", f"{accepted / total:.1%}" if total else "—")
    if not records:
        st.info("No reviews match these filters.")
        return

    st.subheader("By use case")
    breakdown = []
    for use_case in sorted({row["Use case"] for row in records}):
        decisions = [row for row in records if row["Use case"] == use_case]
        count = sum(row["Decision"] == "Accepted" for row in decisions)
        breakdown.append(
            {
                "Use case": use_case or "Not recorded",
                "Reviews": len(decisions),
                "Accepted": count,
                "Rejected": len(decisions) - count,
                "Acceptance rate": f"{count / len(decisions):.1%}",
            }
        )
    st.dataframe(breakdown, hide_index=True, width="stretch")
    st.subheader("Review history")
    st.dataframe(records, hide_index=True, width="stretch")


def show_export_status(database: Path, records: list[dict[str, str]]) -> None:
    """Say whether every review is exported, and offer to export missing ones."""
    folder = os.environ.get("EXPORT_DIR")
    if not folder:
        st.warning(
            "No export location has been set up, so new reviews cannot be exported. "
            "Ask your administrator to set one up."
        )
        return
    total = len(records)
    try:
        missing = count_unexported(
            records, Path(folder), os.environ.get("DEPLOYMENT_ID", "")
        )
        if not missing:
            st.success(f"All {total} reviews have been exported.")
            return
        st.warning(f"{missing} of {total} reviews have not been exported yet.")
        if st.button("Export now"):
            export_if_configured(database)
            st.rerun()
    except (sqlite3.Error, OSError, ValueError) as exc:
        st.error(f"Could not check or update the export: {exc}")


def show_downloads(database: Path) -> None:
    """Offer full database and CSV downloads when a database exists."""
    if not database.exists():
        return
    try:
        records = review_history(database)
        database_bytes = database_snapshot(database)
    except (sqlite3.Error, OSError) as exc:
        st.error(f"Could not prepare downloads: {exc}")
        return
    csv_bytes = reviews_csv(records)
    parquet_bytes = reviews_parquet(records)
    database_column, csv_column, parquet_column = st.columns(3)
    database_column.download_button(
        "Download database (.db)",
        data=database_bytes,
        file_name="pixl-reviews.db",
        mime="application/vnd.sqlite3",
        width="stretch",
    )
    csv_column.download_button(
        "Download review data (.csv)",
        data=csv_bytes,
        file_name="pixl-reviews.csv",
        mime="text/csv",
        width="stretch",
    )
    parquet_column.download_button(
        "Download review data (.parquet)",
        data=parquet_bytes,
        file_name="pixl-reviews.parquet",
        mime="application/vnd.apache.parquet",
        width="stretch",
    )


@st.dialog("Delete review database?")
def confirm_database_deletion(database: Path) -> None:
    """Require explicit confirmation before removing review data permanently."""
    st.warning(
        "This permanently deletes all review decisions, notes, folder use cases, "
        "and the DICOM copies stored in the database."
    )
    st.code(str(database), language=None)
    confirmed = st.checkbox("I understand this cannot be undone.")
    if st.button("Permanently delete database", type="primary", disabled=not confirmed):
        try:
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(f"{database}{suffix}").unlink(missing_ok=True)
        except OSError as exc:
            st.error(f"Could not delete the review database: {exc}")
        else:
            st.success("Review database deleted.")
            st.rerun()


if __name__ == "__main__":
    main()
