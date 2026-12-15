# Copyright (c) 2026 SAFEHR Data
"""Configure a source and reviewer before entering the review page."""

import os
import sqlite3
from pathlib import Path

import streamlit as st

from pixl_validate.data_source import review_sources, select_source
from pixl_validate.folders import folder_use_case, save_folder_use_case
from pixl_validate.session import set_flash, show_flash

if not st.session_state.get("authenticated"):
    set_flash("Please sign in to continue.", level="info")
    st.switch_page("pages/login.py")

st.title("PIXL Validate setup")
show_flash()
directory = select_source()
if directory is None:
    st.stop()

scope = st.radio(
    "Review scope",
    ("Entire folder", "One study"),
    help="Choose whether this review includes every study or one selected study.",
    horizontal=True,
    key=f"review_scope:{directory}",
)
selected_study = None
if scope == "One study":
    try:
        scan = review_sources(directory)
    except (OSError, ValueError) as exc:
        st.error(f"Could not discover studies: {exc}")
        st.stop()
    if scan.unreadable_archives:
        st.warning(
            "Some ZIP files could not be read: "
            + ", ".join(map(str, scan.unreadable_archives))
        )
    if scan.errors:
        for error in scan.errors:
            st.error(error)
        st.info("Fix unreadable DICOM files before reviewing this source.")
        st.stop()
    studies = sorted({(series.study_path, series.study_uid) for series in scan.series})
    if not studies:
        st.info("No DICOM studies found in this folder.")
        st.stop()
    selected_study = st.selectbox(
        "Study",
        studies,
        format_func=lambda study, source=directory: (
            f"{Path(study[0]).relative_to(source).as_posix()}"
            f" — {study[1] or 'Study UID unavailable'}"
        ),
        key=f"study:{directory}",
    )

database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
try:
    existing_use_case = folder_use_case(database, directory)
except (sqlite3.Error, OSError) as exc:
    st.error(f"Could not load folder settings: {exc}")
    st.stop()

edit_use_case = False
if existing_use_case:
    edit_use_case = st.checkbox("Edit use case", key=f"edit:{directory}")
else:
    st.info("No use case is defined for this folder. Enter one below.")

with st.form(f"reviewer:{directory}"):
    validator = st.session_state.get("validator", "")
    use_case = st.text_input(
        "Use case",
        value=existing_use_case or "",
        disabled=bool(existing_use_case) and not edit_use_case,
        key=f"use_case:{directory}:{edit_use_case}",
    ).strip()
    submitted = st.form_submit_button("Start reviewing")

if submitted:
    if use_case:
        try:
            save_folder_use_case(database, directory, use_case)
        except (sqlite3.Error, OSError) as exc:
            st.error(f"Could not save folder settings: {exc}")
        else:
            st.session_state["use_case"] = use_case
            st.session_state["directory"] = str(directory)
            st.session_state["review_study"] = selected_study
            set_flash(f"Review started for {use_case}.")
            st.switch_page("pages/review.py")
    else:
        st.error("A use case is required to start reviewing.")
