# Copyright (c) 2026 SAFEHR Data
"""Discover DICOM series, validate their source layout, and render endpoints."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath

import numpy as np
from pydicom import Dataset, dcmread

from dicom.extract_data import (
    PIXEL_DATA_TAGS,
    DicomImage,
    DicomSeriesDisplay,
    DicomSeriesPreview,
    build_series_preview,
    render_series_preview,
)
from pixl_validate.sources import (
    list_dicoms,
    read_dicom,
    read_dicom_headers,
    source_path,
)

# A canonical path has study/series directories; the patient directory is optional.
STUDY_SERIES_DIRECTORY_COUNT = 2
PATIENT_STUDY_SERIES_DIRECTORY_COUNT = 3


@dataclass(frozen=True)
class DicomInstanceRecord:
    """Metadata and source location for one DICOM instance."""

    name: str
    source_path: str
    study_path: str
    series_path: str
    dataset: Dataset
    file_number: int | None
    instance_number: int | None
    frame_count: int | None


@dataclass(frozen=True)
class DicomSeriesRecord:
    """One DICOM series and its ordered instances."""

    key: str
    study_uid: str
    series_uid: str
    study_path: str
    series_path: str
    instances: tuple[DicomInstanceRecord, ...]
    ordering_error: str | None = None

    @property
    def label(self) -> str:
        """Return a human-readable selection label."""
        first = self.instances[0].dataset
        study = _display_value(first, "StudyDescription", self.study_uid)
        series_number = _display_value(first, "SeriesNumber", "")
        series_description = _display_value(
            first, "SeriesDescription", Path(self.series_path).name
        )
        series = " ".join(
            value for value in (series_number, series_description) if value
        )
        return f"{study} / {series} ({len(self.instances)} instances)"


@dataclass(frozen=True)
class DicomSeriesScan:
    """Discovered series and actionable problems found while scanning a source."""

    series: tuple[DicomSeriesRecord, ...]
    warnings: tuple[str, ...]
    errors: tuple[str, ...]
    unreadable_archives: tuple[Path, ...]


def scan_dicom_series(
    source: Path, *, exclude_paths: tuple[Path, ...] = ()
) -> DicomSeriesScan:
    """Read DICOM headers, group instances, and report layout/metadata issues."""
    listing = list_dicoms(source)
    exclusions = tuple(path.resolve() for path in exclude_paths)
    listing.names = [
        name
        for name in listing.names
        if not _is_excluded(source_path(source, name), exclusions)
    ]
    listing.unreadable = [
        path
        for path in listing.unreadable
        if not _is_excluded(str(path.resolve()), exclusions)
    ]
    records, warnings, errors = _read_instances(source, listing.names)
    warnings.extend(_layout_warnings(records))
    series, ordering_warnings = _group_instances(records)
    warnings.extend(ordering_warnings)
    return DicomSeriesScan(
        series=tuple(series),
        warnings=tuple(dict.fromkeys(warnings)),
        errors=tuple(errors),
        unreadable_archives=tuple(listing.unreadable),
    )


def _read_instances(
    source: Path, names: list[str]
) -> tuple[list[DicomInstanceRecord], list[str], list[str]]:
    """Read each DICOM header and collect per-file warnings and errors."""
    headers = dict(read_dicom_headers(source, names))
    records = []
    warnings = []
    errors = []
    for name in names:
        record, file_warnings, error = _read_instance(source, name, headers[name])
        warnings.extend(file_warnings)
        if error:
            errors.append(error)
        elif record is not None:
            records.append(record)
    return records, warnings, errors


def _read_instance(
    source: Path, name: str, header: Dataset | Exception
) -> tuple[DicomInstanceRecord | None, list[str], str | None]:
    """Validate one DICOM header read by ``read_dicom_headers``."""
    study_path, series_path, path_warning = _hierarchy_paths(source, name)
    warnings = [path_warning] if path_warning else []
    if isinstance(header, Exception):
        return None, warnings, f"{name}: could not read DICOM metadata: {header}"
    dataset = header

    warnings.extend(_instance_warnings(dataset, name))
    record = DicomInstanceRecord(
        name=name,
        source_path=source_path(source, name),
        study_path=study_path,
        series_path=series_path,
        dataset=dataset,
        file_number=_filename_number(name),
        instance_number=_integer_value(dataset.get("InstanceNumber")),
        frame_count=_frame_count(dataset, name, warnings),
    )
    return record, warnings, None


def _instance_warnings(dataset: Dataset, name: str) -> list[str]:
    """Validate instance number fields and DICOM study/series identities."""
    warnings = []
    if not _uid(dataset, "StudyInstanceUID"):
        warnings.append(f"{name}: missing StudyInstanceUID.")
    if not _uid(dataset, "SeriesInstanceUID"):
        warnings.append(f"{name}: missing SeriesInstanceUID.")

    file_number = _filename_number(name)
    instance_number = _integer_value(dataset.get("InstanceNumber"))
    if file_number is None:
        warnings.append(f"{name}: filename must contain an instance number.")
    if instance_number is None:
        warnings.append(f"{name}: missing or invalid InstanceNumber.")
    elif file_number is not None and file_number != instance_number:
        warnings.append(
            f"{name}: filename number {file_number} does not match "
            f"InstanceNumber {instance_number}."
        )
    return warnings


def _layout_warnings(records: list[DicomInstanceRecord]) -> list[str]:
    """Report directories with mixed identities and UIDs split across folders."""
    study_uids_by_path: dict[str, set[str]] = defaultdict(set)
    series_uids_by_path: dict[str, set[str]] = defaultdict(set)
    study_paths_by_uid: dict[str, set[str]] = defaultdict(set)
    series_paths_by_uid: dict[tuple[str, str], set[str]] = defaultdict(set)
    for record in records:
        study_uid = _uid(record.dataset, "StudyInstanceUID")
        series_uid = _uid(record.dataset, "SeriesInstanceUID")
        if study_uid:
            study_uids_by_path[record.study_path].add(study_uid)
            study_paths_by_uid[study_uid].add(record.study_path)
        if series_uid:
            series_uids_by_path[record.series_path].add(series_uid)
            if study_uid:
                series_paths_by_uid[(study_uid, series_uid)].add(record.series_path)

    warnings = []
    for directory, uids in sorted(study_uids_by_path.items()):
        if len(uids) > 1:
            warnings.append(
                f"{directory}: study directory contains multiple StudyInstanceUIDs."
            )
    for directory, uids in sorted(series_uids_by_path.items()):
        if len(uids) > 1:
            warnings.append(
                f"{directory}: series directory contains multiple SeriesInstanceUIDs."
            )
    for uid, directories in sorted(study_paths_by_uid.items()):
        if len(directories) > 1:
            warnings.append(
                f"StudyInstanceUID {uid} appears in multiple study directories."
            )
    for (study_uid, series_uid), directories in sorted(series_paths_by_uid.items()):
        if len(directories) > 1:
            warnings.append(
                f"SeriesInstanceUID {series_uid} in study {study_uid} appears "
                "in multiple series directories."
            )
    return warnings


def _group_instances(
    records: list[DicomInstanceRecord],
) -> tuple[list[DicomSeriesRecord], list[str]]:
    """Group records by identity and build stable, membership-sensitive keys."""
    groups: dict[tuple[str, str, str], list[DicomInstanceRecord]] = defaultdict(list)
    for record in records:
        study_uid = _uid(record.dataset, "StudyInstanceUID")
        series_uid = _uid(record.dataset, "SeriesInstanceUID")
        group_key = (
            study_uid or f"path:{record.study_path}",
            series_uid or f"path:{record.series_path}",
            record.study_path,
        )
        groups[group_key].append(record)

    result = []
    warnings = []
    for _, instances in sorted(groups.items()):
        ordered, ordering_error, ordering_warning = _order_instances(instances)
        study_path, series_path = ordered[0].study_path, ordered[0].series_path
        if ordering_warning:
            warnings.append(f"{series_path}: {ordering_warning}")
        if ordering_error:
            warnings.append(f"{series_path}: {ordering_error}")
        study_uid = _uid(ordered[0].dataset, "StudyInstanceUID")
        series_uid = _uid(ordered[0].dataset, "SeriesInstanceUID")
        key_data = json.dumps(
            [
                study_path,
                study_uid or study_path,
                series_path,
                series_uid or series_path,
                [
                    [instance.source_path, _uid(instance.dataset, "SOPInstanceUID")]
                    for instance in ordered
                ],
            ],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        result.append(
            DicomSeriesRecord(
                key=hashlib.sha256(key_data.encode("utf-8")).hexdigest(),
                study_uid=study_uid,
                series_uid=series_uid,
                study_path=study_path,
                series_path=series_path,
                instances=tuple(ordered),
                ordering_error=ordering_error,
            )
        )
    return result, warnings


def render_dicom_series(source: Path, series: DicomSeriesRecord) -> DicomSeriesDisplay:
    """Decode and render the first and last image instances in a series."""
    metadata = series.instances[0].dataset
    if series.ordering_error:
        return render_series_preview(DicomSeriesPreview(datasets=(metadata,)))

    if len(series.instances) == 1:
        dataset = dcmread(BytesIO(read_dicom(source, series.instances[0].name)))
        endpoint = build_series_preview([dataset], order_key=None)
        first_image = endpoint.first_image
        last_image = endpoint.last_image
    else:
        first_image = _load_endpoint(source, series.instances, reverse=False)
        last_image = (
            _load_endpoint(source, series.instances, reverse=True)
            if first_image is not None
            else None
        )

    preview = DicomSeriesPreview(
        datasets=(metadata,),
        first_image=first_image,
        last_image=last_image,
    )
    return render_series_preview(preview)


def _load_endpoint(
    source: Path, instances: tuple[DicomInstanceRecord, ...], *, reverse: bool
) -> DicomImage | None:
    """Find and decode the first or last image-bearing instance."""
    ordered = reversed(instances) if reverse else iter(instances)
    for instance in ordered:
        dataset = dcmread(BytesIO(read_dicom(source, instance.name)))
        if any(tag in dataset for tag in PIXEL_DATA_TAGS):
            preview = build_series_preview([dataset], order_key=None)
            return preview.last_image if reverse else preview.first_image
    return None


def _order_instances(
    instances: list[DicomInstanceRecord],
) -> tuple[list[DicomInstanceRecord], str | None, str | None]:
    """Order slices by geometry, InstanceNumber, or validated filename numbers."""
    if len(instances) == 1:
        return instances, None, None

    positions = _spatial_positions(instances)
    if positions is not None:
        return (
            [item for _, item in sorted(zip(positions, instances, strict=True))],
            None,
            None,
        )

    instance_numbers = [item.instance_number for item in instances]
    if all(value is not None for value in instance_numbers) and len(
        set(instance_numbers)
    ) == len(instance_numbers):
        return (
            [item for _, item in sorted(zip(instance_numbers, instances, strict=True))],
            None,
            None,
        )

    file_numbers = [item.file_number for item in instances]
    if all(value is not None for value in file_numbers) and len(
        set(file_numbers)
    ) == len(file_numbers):
        return (
            [item for _, item in sorted(zip(file_numbers, instances, strict=True))],
            None,
            "InstanceNumber ordering unavailable; using unique filename numbers.",
        )

    message = (
        "Cannot determine slice order: provide unique InstanceNumber values "
        "or unique numeric filename parts."
    )
    return sorted(instances, key=lambda item: item.name), message, None


def _spatial_positions(
    instances: list[DicomInstanceRecord],
) -> list[float] | None:
    """Project positions onto a consistent slice normal when geometry is valid."""
    try:
        orientations = [
            np.asarray(item.dataset.ImageOrientationPatient, dtype=float)
            for item in instances
        ]
        positions = [
            np.asarray(item.dataset.ImagePositionPatient, dtype=float)
            for item in instances
        ]
    except AttributeError, TypeError, ValueError:
        return None

    if any(item.shape != (6,) for item in orientations) or any(
        item.shape != (3,) for item in positions
    ):
        return None
    if not all(
        np.allclose(orientation, orientations[0], rtol=0, atol=1e-5)
        for orientation in orientations[1:]
    ):
        return None
    normal = np.cross(orientations[0][:3], orientations[0][3:])
    length = np.linalg.norm(normal)
    if not np.isfinite(length) or length == 0:
        return None
    normal /= length
    projected = [float(np.dot(position, normal)) for position in positions]
    if not all(np.isfinite(value) for value in projected) or len(
        {round(value, 6) for value in projected}
    ) != len(projected):
        return None
    return projected


def _hierarchy_paths(source: Path, name: str) -> tuple[str, str, str | None]:
    """Return virtual study/series directories and a hierarchy warning."""
    parts = PurePosixPath(name).parts
    container = source.resolve()
    member_parts = parts
    for index, part in enumerate(parts[:-1]):
        if part.lower().endswith(".zip"):
            archive = source.joinpath(*parts[: index + 1])
            if archive.is_file():
                container = archive.resolve()
                member_parts = parts[index + 1 :]
                break

    directories = member_parts[:-1]
    warning = None
    if len(directories) == STUDY_SERIES_DIRECTORY_COUNT:
        study_parts = directories[:1]
        series_parts = directories
    elif len(directories) == PATIENT_STUDY_SERIES_DIRECTORY_COUNT:
        study_parts = directories[:2]
        series_parts = directories
    else:
        warning = (
            f"{name}: expected [patient/]study/series/instance<number>.dcm "
            "with the patient directory optional."
        )
        if len(directories) >= STUDY_SERIES_DIRECTORY_COUNT:
            study_parts = directories[:-1]
            series_parts = directories
        else:
            study_parts = ()
            series_parts = directories

    study_path = container.joinpath(*study_parts).as_posix()
    series_path = container.joinpath(*series_parts).as_posix()
    return study_path, series_path, warning


def _is_excluded(path: str, excluded: tuple[Path, ...]) -> bool:
    """Check whether a DICOM or archive path lies below an excluded folder."""
    candidate = Path(path)
    return any(candidate.is_relative_to(root) for root in excluded)


def _filename_number(name: str) -> int | None:
    """Read a trailing numeric instance part from a DICOM filename."""
    match = re.search(r"(\d+)$", PurePosixPath(name).stem)
    return int(match.group(1)) if match else None


def _integer_value(value: object) -> int | None:
    """Convert an integer-like DICOM value without accepting fractions."""
    if not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    if not np.isfinite(number) or not number.is_integer():
        return None
    return int(number)


def _frame_count(dataset: Dataset, name: str, warnings: list[str]) -> int | None:
    """Validate NumberOfFrames and report multi-frame instances."""
    value = dataset.get("NumberOfFrames", 1)
    count = _integer_value(value)
    if count is None or count < 1:
        warnings.append(f"{name}: invalid NumberOfFrames {value!r}.")
        return None
    if count != 1:
        warnings.append(
            f"{name}: expected one slice per DICOM file, found {count} frames."
        )
    return count


def _uid(dataset: Dataset, keyword: str) -> str:
    """Return a normalized DICOM UID, or an empty string when absent."""
    value = dataset.get(keyword)
    return "" if value is None else str(value).strip()


def _display_value(dataset: Dataset, keyword: str, fallback: str) -> str:
    """Return non-empty display metadata or its fallback."""
    value = dataset.get(keyword)
    return str(value).strip() if value is not None and str(value).strip() else fallback
