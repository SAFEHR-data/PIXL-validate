# Copyright (c) 2026 SAFEHR Data
"""Select uploaded folders or server-provided example DICOM files."""

import os
from pathlib import Path

import streamlit as st

from pixl_validate.uploads import save_uploads


def select_source() -> Path | None:
    """Offer a native folder upload dialog alongside the included examples."""
    source = st.radio(
        "DICOM source",
        ("Included examples", "Upload a folder"),
        horizontal=True,
        key="dicom_source",
    )
    upload_root = Path(os.environ.get("UPLOAD_DIR", "outputs/uploads")).resolve()
    if source == "Upload a folder":
        files = st.file_uploader(
            "Choose a DICOM folder",
            type=["dcm"],
            accept_multiple_files="directory",
            help=(
                "Select a folder on your computer. "
                "Its .dcm files and subfolders will be uploaded."
            ),
        )
        if not files:
            st.info("Choose a folder containing .dcm files to begin.")
            return None
        try:
            directory = save_uploads(
                upload_root, [(file.name, file.getvalue()) for file in files]
            )
        except (OSError, ValueError) as exc:
            st.error(f"Could not save uploaded files: {exc}")
            return None
        st.caption(f"Uploaded {len(files)} DICOM files.")
        return directory

    root = Path(os.environ.get("DICOM_DIR", "outputs")).resolve()
    try:
        folders = sorted(
            {
                path.parent
                for path in root.rglob("*")
                if path.is_file()
                and path.suffix.lower() == ".dcm"
                and not path.resolve().is_relative_to(upload_root)
            }
        )
    except OSError as exc:
        st.error(f"Could not load examples: {exc}")
        return None
    if not folders:
        st.info(
            "No example DICOM files found. "
            "Run `make download-samples`, or upload a folder."
        )
        return None
    selected = Path(st.session_state.get("directory", root))
    return st.selectbox(
        "Example folder",
        folders,
        index=folders.index(selected) if selected in folders else 0,
        format_func=lambda path: (
            str(path.relative_to(root)) if path != root else root.name
        ),
    )
