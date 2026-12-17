# Copyright (c) 2026 SAFEHR Data
"""Review local DICOM files and record decisions."""

import base64
import os
import sqlite3
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from pydicom import Dataset
from pydicom.errors import InvalidDicomError

from dicom.extract_data import (
    DicomPreviewError,
    DicomSeriesDisplay,
    image_to_png,
)
from dicom.series import (
    DicomSeriesRecord,
    DicomSeriesScan,
    render_dicom_series,
)
from pixl_validate.data_source import review_sources
from pixl_validate.reviews import (
    CurrentSeriesReview,
    rejected_series,
    reviewed_files,
    reviewed_series,
    save_review,
)
from pixl_validate.session import set_flash, show_flash
from pixl_validate.sources import read_dicom

IMAGE_PANEL_HEIGHT = 400
# Streamlit's default small vertical gap is 1rem (16px).
METADATA_PANEL_HEIGHT = 2 * IMAGE_PANEL_HEIGHT + 16


@dataclass(frozen=True)
class ReviewContext:
    """Values shared by the selected-series display and save flow."""

    directory: Path
    database: Path
    validator: str
    use_case: str


def main() -> None:
    """Select a series, show its endpoints and metadata, and record a decision."""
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

    use_case = st.session_state["use_case"]
    directory = Path(st.session_state["directory"])
    database = Path(os.environ.get("REVIEW_DB", "outputs/reviews.sqlite3"))
    context = ReviewContext(
        directory=directory,
        database=database,
        validator=validator,
        use_case=use_case,
    )
    _show_page_header(validator, use_case, directory)
    study = st.session_state.get("review_study")
    if study is not None:
        st.caption(f"Reviewing study: {study[0]}")
    show_review_message()
    try:
        scan, reviewed, series_reviewed, rejected = _load_review_queue(
            database, use_case, directory, study
        )
    except (sqlite3.Error, OSError, ValueError) as exc:
        st.error(f"Could not load reviews: {exc}")
        return

    show_scan_issues(scan)
    if scan.errors:
        st.info("Fix unreadable DICOM files before reviewing this source.")
        return

    if study is not None and not scan.series:
        st.error("The selected study is no longer available. Choose a study in Setup.")
        return
    series_to_review = _unreviewed_series(scan, reviewed, series_reviewed)
    show_rejected_studies(rejected, directory)
    if not series_to_review:
        st.info(f"No unreviewed DICOM series in {directory} for this use case.")
        return

    selection = select_series(series_to_review)
    if selection is None:
        return
    selected_label, series = selection
    review_series(context, selected_label, series)


def _show_page_header(validator: str, use_case: str, directory: Path) -> None:
    """Display page title and review-scope context."""
    st.title("DICOM PID Review")
    st.markdown(
        "Review the first and last DICOM image and metadata of each series "
        "to validate that they contain no Personal Identifiable Data (PID)."
    )
    show_flash()
    st.caption(f"Validator: {validator}")
    st.caption(
        f"Use case: {use_case} · Folder: {directory}\n\n"
        "Study rejection is shown after all series in the folder are reviewed."
    )


def _load_review_queue(
    database: Path,
    use_case: str,
    directory: Path,
    study: tuple[str, str] | None = None,
) -> tuple[DicomSeriesScan, set[str], set[str], dict[str, list[str]]]:
    """Load prior decisions, discover current series, and find rejected studies."""
    reviewed = reviewed_files(database, use_case)
    series_reviewed = reviewed_series(database, use_case)
    scan = review_sources(directory)
    if study is not None:
        scan = replace(
            scan,
            series=tuple(
                series
                for series in scan.series
                if (series.study_path, series.study_uid) == study
            ),
        )
    current_series = [
        CurrentSeriesReview(
            key=series.key,
            study_path=series.study_path,
            series_path=series.series_path,
            source_paths=tuple(instance.source_path for instance in series.instances),
        )
        for series in scan.series
    ]
    rejected = rejected_series(database, use_case, current_series)
    return scan, reviewed, series_reviewed, rejected


def _unreviewed_series(
    scan: DicomSeriesScan, reviewed: set[str], series_reviewed: set[str]
) -> list[DicomSeriesRecord]:
    """Exclude series decided at series or legacy file level."""
    return [
        series
        for series in scan.series
        if series.key not in series_reviewed
        and not all(instance.source_path in reviewed for instance in series.instances)
    ]


def select_series(
    series_to_review: list[DicomSeriesRecord],
) -> tuple[str, DicomSeriesRecord] | None:
    """Prompt the reviewer to select an unreviewed series."""
    labels = series_option_labels(series_to_review)
    selected_label = st.selectbox("DICOM series", list(labels))
    if selected_label is None:
        return None
    return selected_label, labels[selected_label]


def review_series(
    context: ReviewContext,
    selected_label: str,
    series: DicomSeriesRecord,
) -> None:
    """Render the selected series and capture a review decision."""
    try:
        display = render_dicom_series(context.directory, series)
    except (OSError, ValueError, InvalidDicomError, DicomPreviewError) as exc:
        st.error(f"Could not display this DICOM series: {exc}")
        return

    if series.ordering_error:
        st.error(series.ordering_error)
    show_preview(series.instances[0].dataset, display, series.key)
    if series.ordering_error:
        st.info("Correct the series ordering before recording a review.")
        return
    st.caption(
        "Mark as valid if no Personal Identifiable Data (PID) is found; "
        "otherwise, mark as invalid."
    )
    with st.form(
        f"review:{context.validator}:{context.use_case}:{series.key}",
        enter_to_submit=False,
    ):
        notes = st.text_area("Notes (optional)")
        accept_column, reject_column = st.columns(2)
        accepted = accept_column.form_submit_button(
            "Valid: no PID found", type="primary"
        )
        rejected = reject_column.form_submit_button("Invalid: PID found")

    if accepted or rejected:
        save_series_review(
            context,
            selected_label,
            series,
            accepted=accepted,
            notes=notes,
        )


def save_series_review(
    context: ReviewContext,
    selected_label: str,
    series: DicomSeriesRecord,
    *,
    accepted: bool,
    notes: str,
) -> None:
    """Persist one decision for a series and rerun after success."""
    try:
        first_instance = series.instances[0]
        save_review(
            context.database,
            filename=first_instance.name,
            dicom_data=read_dicom(context.directory, first_instance.name),
            validator=context.validator,
            accepted=accepted,
            notes=notes,
            use_case=context.use_case,
            source_path=first_instance.source_path,
            study_path=series.study_path,
            series_path=series.series_path,
            study_uid=series.study_uid,
            series_uid=series.series_uid,
            series_key=series.key,
        )
    except (sqlite3.Error, OSError, ValueError) as exc:
        st.error(f"Could not save your review: {exc}")
        return
    decision = "Valid: No PID found" if accepted else "Invalid: PID found"
    st.session_state["review_message"] = (
        f"Review saved: {selected_label} — {decision}.",
        accepted,
    )
    st.rerun()


def show_review_message() -> None:
    """Display and clear the latest saved review decision."""
    if review_message := st.session_state.pop("review_message", None):
        message, accepted = review_message
        if accepted:
            st.success(message)
        else:
            st.error(message)


def show_scan_issues(scan: DicomSeriesScan) -> None:
    """Surface archive, metadata, and folder-structure issues to the reviewer."""
    if scan.unreadable_archives:
        st.warning(
            "Some zip files were unreadable (possibly incomplete, encrypted, "
            "or using unsupported compression): "
            + ", ".join(map(str, scan.unreadable_archives))
        )
    if scan.warnings:
        st.warning(
            "DICOM structure or metadata warnings:\n\n- " + "\n- ".join(scan.warnings)
        )
    for error in scan.errors:
        st.error(error)


def series_option_labels(
    series: list[DicomSeriesRecord],
) -> dict[str, DicomSeriesRecord]:
    """Make readable and unique selection labels for the review queue."""
    options: dict[str, DicomSeriesRecord] = {}
    for item in series:
        label = f"{item.label} — {item.series_uid or item.series_path}"
        if label in options:
            label = f"{label} — {item.study_path}"
        if label in options:
            label = f"{label} — {item.key}"
        options[label] = item
    return options


def show_rejected_studies(rejected: dict[str, list[str]], directory: Path) -> None:
    """Explain which series caused each study in this folder to be rejected."""
    for study, series in sorted(rejected.items()):
        if Path(study).is_relative_to(directory.resolve()):
            st.info(
                f"Study {Path(study).name or study} rejected because of series: "
                + ", ".join(series)
            )


def show_preview(
    dataset: Dataset, display: DicomSeriesDisplay, series_key: str
) -> None:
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
        if index < len(display.decoded_images) and column.button(
            "Zoom",
            key=f"zoom:{series_key}:{index}",
        ):
            show_zoom_viewer(
                image_to_png(display.decoded_images[index]),
                caption,
            )

    with st.container(border=True, height=METADATA_PANEL_HEIGHT):
        st.subheader("DICOM metadata")
        st.dataframe(
            list(display.metadata[0].values()),
            hide_index=True,
            width="stretch",
            height="stretch",
        )


@st.dialog("Full-resolution image", width="large")
def show_zoom_viewer(image_png: bytes, caption: str) -> None:
    """Open a browser-based zoom and pan view of the original-resolution PNG."""
    st.caption(f"{caption}: scroll to zoom, drag to pan.")
    components.html(
        zoom_viewer_html(image_png, caption),
        height=650,
        scrolling=False,
    )


def zoom_viewer_html(image_png: bytes, caption: str) -> str:
    """Build a self-contained, local image viewer with wheel zoom and drag pan."""
    image = base64.b64encode(image_png).decode("ascii")
    alt_text = escape(caption, quote=True)
    return (
        """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
html, body { margin: 0; width: 100%; height: 100%; overflow: hidden; }
body { background: #111; color: #eee; font: 14px sans-serif; }
#toolbar { height: 34px; display: flex; align-items: center; gap: 12px; }
#viewport { height: calc(100% - 34px); overflow: hidden; background: #000;
  cursor: grab; touch-action: none; position: relative; }
#viewport.dragging { cursor: grabbing; }
#image { position: absolute; top: 0; left: 0; max-width: none; max-height: none;
  transform-origin: top left; user-select: none; -webkit-user-drag: none; }
button { cursor: pointer; }
</style>
</head>
<body>
<div id="toolbar"><button id="reset" type="button">Fit image</button>
<span>Scroll to zoom · drag to pan</span></div>
<div id="viewport"><img id="image" alt=\""""
        + alt_text
        + """\" src="data:image/png;base64,"""
        + image
        + """"></div>
<script>
const viewport = document.getElementById("viewport");
const image = document.getElementById("image");
let scale = 1;
let x = 0;
let y = 0;
let dragX = 0;
let dragY = 0;

function render() {
  image.style.transform = "translate(" + x + "px, " + y + "px) scale(" + scale + ")";
}

function fitImage() {
  if (!image.naturalWidth || !image.naturalHeight) return;
  scale = Math.min(
    viewport.clientWidth / image.naturalWidth,
    viewport.clientHeight / image.naturalHeight,
    1
  );
  x = (viewport.clientWidth - image.naturalWidth * scale) / 2;
  y = (viewport.clientHeight - image.naturalHeight * scale) / 2;
  render();
}

image.addEventListener("load", fitImage);
if (image.complete) fitImage();
window.addEventListener("resize", fitImage);
document.getElementById("reset").addEventListener("click", fitImage);
viewport.addEventListener("wheel", (event) => {
  event.preventDefault();
  const rectangle = viewport.getBoundingClientRect();
  const anchorX = event.clientX - rectangle.left;
  const anchorY = event.clientY - rectangle.top;
  const previousScale = scale;
  scale = Math.max(0.1, Math.min(8, scale * Math.exp(-event.deltaY * 0.001)));
  x = anchorX - (anchorX - x) * scale / previousScale;
  y = anchorY - (anchorY - y) * scale / previousScale;
  render();
}, { passive: false });
viewport.addEventListener("pointerdown", (event) => {
  if (event.button !== 0) return;
  dragX = event.clientX - x;
  dragY = event.clientY - y;
  viewport.setPointerCapture(event.pointerId);
  viewport.classList.add("dragging");
});
viewport.addEventListener("pointermove", (event) => {
  if (!viewport.hasPointerCapture(event.pointerId)) return;
  x = event.clientX - dragX;
  y = event.clientY - dragY;
  render();
});
viewport.addEventListener("pointerup", (event) => {
  if (viewport.hasPointerCapture(event.pointerId)) {
    viewport.releasePointerCapture(event.pointerId);
  }
  viewport.classList.remove("dragging");
});
</script>
</body>
</html>"""
    )


if __name__ == "__main__":
    main()
