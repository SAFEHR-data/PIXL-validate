# Copyright (c) 2026 SAFEHR Data
"""Review local DICOM files and record decisions."""

import os
import sqlite3
from io import BytesIO
from pathlib import Path

import streamlit as st
from pydicom import dcmread
from pydicom.errors import InvalidDicomError

from dicom.extract_data import (
    DicomPreviewError,
    build_series_preview,
    render_series_preview,
)
from pixl_validate.reviews import save_review

IMAGE_PANEL_HEIGHT = 400
# Streamlit's default small vertical gap is 1rem (16px).
METADATA_PANEL_HEIGHT = 2 * IMAGE_PANEL_HEIGHT + 16


def main() -> None:
    """Select a file, show its endpoints and metadata, and record a decision."""
    validator = st.session_state.get("validator", "")
    if not validator:
        st.switch_page("pages/reviewer.py")
        return

    st.title("Review DICOM files")
    st.caption(f"Validator: {validator}")

    directory = Path(os.environ.get("DICOM_DIR", "outputs"))
    database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    files = sorted(
        str(path.relative_to(directory))
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() == ".dcm"
    )
    if not files:
        st.info(f"No DICOM files found in {directory}.")
        return

    filename = st.selectbox("DICOM file", files)
    if filename is None:
        return

    try:
        dicom_data = (directory / filename).read_bytes()
        dataset = dcmread(BytesIO(dicom_data))
        preview = build_series_preview([dataset], order_key=None)
        display = render_series_preview(preview)
    except (OSError, ValueError, InvalidDicomError, DicomPreviewError) as exc:
        st.error(f"Could not display this DICOM file: {exc}")
        return

    for label, keyword in (
        ("Series number", "SeriesNumber"),
        ("Series description", "SeriesDescription"),
    ):
        value = dataset.get(keyword)
        text = (str(value).strip() if value is not None else "") or "Not available"
        st.subheader(f"{label}: {text}")

    images_column, metadata_column = st.columns(2)
    with images_column:
        for index, caption in enumerate(("First image", "Last image")):
            with st.container(border=True, height=IMAGE_PANEL_HEIGHT):
                st.subheader(caption)
                with st.container(
                    height="stretch",
                    horizontal_alignment="center",
                    vertical_alignment="center",
                ):
                    if index < len(display.images):
                        st.pyplot(display.images[index], clear_figure=True, width=360)
                    else:
                        st.markdown("# :material/image_not_supported:")
                        st.markdown("Image not found")
    with metadata_column, st.container(border=True, height=METADATA_PANEL_HEIGHT):
        st.subheader("DICOM metadata")
        st.dataframe(
            list(display.metadata[0].values()),
            hide_index=True,
            width="stretch",
            height="stretch",
        )

    st.caption("Accept if the file appears de-identified; otherwise reject.")
    with st.form(f"review:{validator}:{filename}", enter_to_submit=False):
        notes = st.text_area("Notes (optional)")
        accept_column, reject_column = st.columns(2)
        accepted = accept_column.form_submit_button("Accept", type="primary")
        rejected = reject_column.form_submit_button("Reject")

    if accepted or rejected:
        try:
            save_review(
                database,
                filename=filename,
                dicom_data=dicom_data,
                validator=validator,
                accepted=accepted,
                notes=notes,
            )
        except (sqlite3.Error, OSError) as exc:
            st.error(f"Could not save your review: {exc}")
        else:
            decision = "accepted" if accepted else "rejected"
            st.success(f"Review saved: {filename} — {decision}.")


if __name__ == "__main__":
    main()
