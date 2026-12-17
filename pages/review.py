# Copyright (c) 2026 SAFEHR Data
"""Review local DICOM files and record decisions."""

import os
import sqlite3
from io import BytesIO
from pathlib import Path

import streamlit as st
from pydicom import Dataset, dcmread
from pydicom.errors import InvalidDicomError

from dicom.extract_data import (
    DicomPreviewError,
    DicomSeriesDisplay,
    build_series_preview,
    render_series_preview,
)
from pixl_validate.export import export_if_configured
from pixl_validate.reviews import rejected_studies, reviewed_files, save_review
from pixl_validate.session import set_flash, show_flash
from pixl_validate.sources import list_dicoms, read_dicom, source_path

IMAGE_PANEL_HEIGHT = 400
# Streamlit's default small vertical gap is 1rem (16px).
METADATA_PANEL_HEIGHT = 2 * IMAGE_PANEL_HEIGHT + 16


def main() -> None:
    """Select a file, show its endpoints and metadata, and record a decision."""
    validator = st.session_state.get("validator", "")
    if (
        not st.session_state.get("authenticated")
        or not validator
        or not st.session_state.get("use_case")
        or not st.session_state.get("directory")
    ):
        message = (
            "Please sign in to continue."
            if not st.session_state.get("authenticated")
            else "Choose a folder and use case before reviewing."
        )
        set_flash(message, level="info")
        st.switch_page("pages/setup.py")
        return

    st.title("DICOM PID Review")
    st.markdown(
        "Review the first and last DICOM image and metadata of each series "
        "to validate that they contain no Personal Identifiable Data (PID)."
    )
    show_flash()
    st.caption(f"Validator: {validator}")

    use_case = st.session_state["use_case"]
    directory = Path(st.session_state["directory"])
    st.caption(
        f"Use case: {use_case} · Folder: {directory}\n\n"
        "Study rejection is shown after all series in the folder are reviewed."
    )
    show_review_message()
    database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    try:
        reviewed = reviewed_files(database, use_case)
        sources = review_sources(directory)
        rejected = rejected_studies(database, use_case, sources.values())
    except (sqlite3.Error, OSError, ValueError) as exc:
        st.error(f"Could not load reviews: {exc}")
        return
    files = [name for name, path in sources.items() if path not in reviewed]
    show_rejected_studies(rejected, directory)
    if not files:
        st.info(f"No unreviewed DICOM files in {directory} for this use case.")
        return

    filename = st.selectbox("DICOM file", files)
    if filename is None:
        return

    try:
        dicom_data = read_dicom(directory, filename)
        dataset = dcmread(BytesIO(dicom_data))
        preview = build_series_preview([dataset], order_key=None)
        display = render_series_preview(preview)
    except (OSError, ValueError, InvalidDicomError, DicomPreviewError) as exc:
        st.error(f"Could not display this DICOM file: {exc}")
        return

    show_preview(dataset, display)
    st.caption(
        "Mark as valid if no Personal Identifiable Data (PID) is found; "
        "otherwise, mark as invalid."
    )
    with st.form(
        f"review:{validator}:{use_case}:{directory}:{filename}", enter_to_submit=False
    ):
        notes = st.text_area("Notes (optional)")
        accept_column, reject_column = st.columns(2)
        accepted = accept_column.form_submit_button(
            "Valid: no PID found", type="primary"
        )
        rejected = reject_column.form_submit_button("Invalid: PID found")

    if accepted or rejected:
        try:
            save_review(
                database,
                filename=filename,
                dicom_data=dicom_data,
                validator=validator,
                accepted=accepted,
                notes=notes,
                use_case=use_case,
                source_path=sources[filename],
            )
        except (sqlite3.Error, OSError) as exc:
            st.error(f"Could not save your review: {exc}")
        else:
            decision = "Valid: No PID found" if accepted else "Invalid: PID found"
            st.session_state["review_message"] = (
                f"Review saved: {filename} — {decision}.",
                accepted,
                export_error(database),
            )
            st.rerun()


def show_review_message() -> None:
    """Display and clear the latest saved review decision."""
    if review_message := st.session_state.pop("review_message", None):
        message, accepted, error = review_message
        if accepted:
            st.success(message)
        else:
            st.error(message)
        if error:
            st.warning(
                f"Your review is saved, but could not be exported: {error} "
                "It will be included in the next export."
            )


def export_error(database: Path) -> str:
    """Export the saved review and return the error, or '' if it worked."""
    try:
        export_if_configured(database)
    except (sqlite3.Error, OSError, ValueError) as exc:
        return f"{str(exc).rstrip('.')}."
    return ""


def review_sources(directory: Path) -> dict[str, str]:
    """Map each DICOM name, including zip members, to its recorded source path."""
    listing = list_dicoms(directory)
    if listing.unreadable:
        st.warning(
            "Some zip files were unreadable (possibly incomplete, encrypted, "
            "or using unsupported compression): "
            + ", ".join(map(str, listing.unreadable))
        )
    return {name: source_path(directory, name) for name in listing.names}


def show_rejected_studies(rejected: dict[str, list[str]], directory: Path) -> None:
    """Explain which series caused each study in this folder to be rejected."""
    for study, series in sorted(rejected.items()):
        if Path(study).is_relative_to(directory.resolve()):
            st.info(
                f"Study {Path(study).name or study} rejected because of series: "
                + ", ".join(series)
            )


def show_preview(dataset: Dataset, display: DicomSeriesDisplay) -> None:
    """Show series details, fixed image panels, and metadata."""
    for label, keyword in (
        ("Series number", "SeriesNumber"),
        ("Series description", "SeriesDescription"),
    ):
        value = dataset.get(keyword)
        text = (str(value).strip() if value is not None else "") or "Not available"
        st.subheader(f"{label}: {text}")

    image_columns = st.columns(2)
    for index, (column, caption) in enumerate(
        zip(image_columns, ("First image", "Last image"), strict=True)
    ):
        with column, st.container(border=True, height=IMAGE_PANEL_HEIGHT):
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

    with st.container(border=True, height=METADATA_PANEL_HEIGHT):
        st.subheader("DICOM metadata")
        st.dataframe(
            list(display.metadata[0].values()),
            hide_index=True,
            width="stretch",
            height="stretch",
        )


if __name__ == "__main__":
    main()
