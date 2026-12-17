# Copyright (c) 2026 SAFEHR Data
"""Select uploaded folders or server-provided example DICOM files."""

import os
from pathlib import Path

import streamlit as st

from dicom.series import DicomSeriesScan, scan_dicom_series
from pixl_validate.sources import list_dicoms, source_path
from pixl_validate.uploads import save_uploads

SourceFingerprint = tuple[tuple[str, int, int], ...]


def review_sources(directory: Path) -> DicomSeriesScan:
    """Scan source instances, excluding unrelated uploaded batches."""
    upload_root = Path(os.environ.get("UPLOAD_DIR", "outputs/uploads")).resolve()
    exclusions = (
        () if directory.resolve().is_relative_to(upload_root) else (upload_root,)
    )
    return _cached_scan(
        directory, exclusions, source_fingerprint(directory, exclusions)
    )


@st.cache_resource(max_entries=4, show_spinner="Reading DICOM headers…")
def _cached_scan(
    directory: Path,
    exclusions: tuple[Path, ...],
    fingerprint: SourceFingerprint,  # noqa: ARG001 - part of the cache key
) -> DicomSeriesScan:
    """
    Scan once per source state; ``fingerprint`` only keys the cache.

    Streamlit reruns the page on every interaction, and rescanning a large source
    means reading every DICOM header again. The scan is shared, not copied, so
    callers must treat it as read-only.
    """
    return scan_dicom_series(directory, exclude_paths=exclusions)


def source_fingerprint(
    directory: Path, exclusions: tuple[Path, ...] = ()
) -> SourceFingerprint:
    """Cheaply identify the current .dcm and .zip files by path, size and mtime."""
    entries = []
    for path in directory.resolve().rglob("*"):
        if path.suffix.lower() not in {".dcm", ".zip"}:
            continue
        if any(path.is_relative_to(root) for root in exclusions):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((path.as_posix(), stat.st_size, stat.st_mtime_ns))
    return tuple(sorted(entries))


def select_source() -> Path | None:
    """Offer examples, native folder uploads, and configured server mounts."""
    source = st.radio(
        "DICOM source",
        ("Included examples", "Upload a folder", "Mounted folders"),
        horizontal=True,
        key="dicom_source",
    )
    if source == "Upload a folder":
        return uploaded_folder()
    if source == "Mounted folders":
        return mounted_folder()
    return example_folder()


def uploaded_folder() -> Path | None:
    """Receive and persist the selected local DICOM folder."""
    files = st.file_uploader(
        "Choose a DICOM folder",
        type=["dcm"],
        accept_multiple_files="directory",
        help="Select a folder on your computer, including its subfolders.",
    )
    if not files:
        st.info("Choose a folder containing .dcm files to begin.")
        return None
    root = Path(os.environ.get("UPLOAD_DIR", "outputs/uploads")).resolve()
    try:
        directory = save_uploads(root, [(file.name, file.getvalue()) for file in files])
    except (OSError, ValueError) as exc:
        st.error(f"Could not save uploaded files: {exc}")
        return None
    st.caption(f"Uploaded {len(files)} DICOM files.")
    return directory


def mounted_folder() -> Path | None:
    """Offer mounts with loose DICOM files and each folder of zipped studies."""
    mounts = [
        Path(value).expanduser().resolve()
        for value in os.environ.get("DICOM_MOUNTS", "").split(os.pathsep)
        if value.strip()
    ]
    available = []
    unavailable = []
    unreadable_zips = []
    for mount in mounts:
        if not mount.is_dir():
            unavailable.append(mount)
            continue
        try:
            listing = list_dicoms(mount)
        except OSError:
            unavailable.append(mount)
            continue
        unreadable_zips.extend(listing.unreadable)
        if listing.loose:
            available.append(mount)
        # Each folder of zipped studies, such as one extract, is its own choice.
        available.extend(
            folder
            for folder in sorted({archive.parent for archive in listing.archives})
            if folder not in available
        )
    if unavailable:
        st.warning(
            "Some configured mount folders are missing or unreadable: "
            + ", ".join(map(str, unavailable))
        )
    if unreadable_zips:
        st.warning(
            "Some zip files were unreadable (possibly incomplete, encrypted, "
            "or using unsupported compression): " + ", ".join(map(str, unreadable_zips))
        )
    if not available:
        st.info("No readable DICOM files found in the configured mounts.")
        return None
    selected = Path(st.session_state.get("directory", available[0])).resolve()
    return st.selectbox(
        "Mounted folder",
        available,
        index=available.index(selected) if selected in available else 0,
        format_func=str,
    )


def example_folder() -> Path | None:
    """Offer generated examples as one clean root containing complete studies."""
    root = Path(os.environ.get("DICOM_DIR", "outputs")).resolve()
    examples_root = root / "examples"
    expanded_examples = examples_root / "patient-studies-250"
    patient_studies = examples_root / "patient-studies"
    multi_series_examples = examples_root / "multi-series-studies"
    previous_examples = examples_root / "multiple-instances"
    if expanded_examples.is_dir():
        root = expanded_examples
    elif patient_studies.is_dir():
        root = patient_studies
    elif multi_series_examples.is_dir():
        root = multi_series_examples
    elif previous_examples.is_dir():
        root = previous_examples
    elif examples_root.is_dir():
        root = examples_root
    upload_root = Path(os.environ.get("UPLOAD_DIR", "outputs/uploads")).resolve()
    try:
        listing = list_dicoms(root)
        examples = [
            name
            for name in listing.names
            if not Path(source_path(root, name)).is_relative_to(upload_root)
        ]
    except OSError as exc:
        st.error(f"Could not load examples: {exc}")
        return None
    if not examples:
        st.info(
            "No example DICOM files found. Run `make download-samples`, "
            "or upload a folder."
        )
        return None
    return st.selectbox(
        "Example folder",
        [root],
        format_func=lambda path: path.name,
    )
