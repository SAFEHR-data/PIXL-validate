# Copyright (c) 2026 SAFEHR Data
"""Inspect recorded decisions and statistics across review sessions."""

import os
import sqlite3
from pathlib import Path

import streamlit as st

from pixl_validate.reviews import review_history


def main() -> None:
    """Filter review history and calculate statistics for the displayed decisions."""
    if not st.session_state.get("authenticated"):
        st.switch_page("pages/login.py")
        return
    st.title("Review summary")
    st.caption(
        "Statistics count saved decisions, including repeat reviews. "
        "All statistics and tables follow the filters below.",
    )
    st.button("Refresh")
    database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    try:
        records = review_history(database)
    except (sqlite3.Error, OSError) as exc:
        st.error(f"Could not load review history: {exc}")
        return
    if not records:
        st.info("No reviews have been recorded yet.")
        return

    for row in records:
        row["Folder"] = (
            str(Path(row["Source path"]).parent) if row["Source path"] else ""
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


if __name__ == "__main__":
    main()
