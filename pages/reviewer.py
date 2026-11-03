# Copyright (c) 2026 SAFEHR Data
"""Collect reviewer details before entering the review page."""

import os
import sqlite3
from pathlib import Path

import streamlit as st

from pixl_validate.folders import folder_use_case, save_folder_use_case

st.title("PIXL Validate")
root = Path(os.environ.get("DICOM_DIR", "outputs")).resolve()
folders = [
    root,
    *sorted(
        {
            path.parent
            for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() == ".dcm"
        }
        - {root}
    ),
]
selected = Path(st.session_state.get("directory", root))
directory = st.selectbox(
    "DICOM folder",
    folders,
    index=folders.index(selected) if selected in folders else 0,
    format_func=lambda path: (
        str(path.relative_to(root)) if path != root else f"All files ({root})"
    ),
    help="Folders on the app server, under DICOM_DIR. Includes subfolders.",
)
if directory is None:
    st.stop()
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
    validator = st.text_input(
        "Validator name",
        value=st.session_state.get("validator", ""),
    ).strip()
    use_case = st.text_input(
        "Use case",
        value=existing_use_case or "",
        disabled=bool(existing_use_case) and not edit_use_case,
        key=f"use_case:{directory}:{edit_use_case}",
    ).strip()
    submitted = st.form_submit_button("Start reviewing")

if submitted:
    if validator and use_case:
        try:
            save_folder_use_case(database, directory, use_case)
        except (sqlite3.Error, OSError) as exc:
            st.error(f"Could not save folder settings: {exc}")
        else:
            st.session_state["validator"] = validator
            st.session_state["use_case"] = use_case
            st.session_state["directory"] = str(directory)
            st.switch_page("pages/review.py")
    else:
        st.error("Enter your name and a use case to start reviewing.")
