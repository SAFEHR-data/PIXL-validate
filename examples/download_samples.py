# Copyright (c) 2026 SAFEHR Data
"""Populate the dashboard with demonstration studies and multi-instance series."""

import argparse
import sys
from copy import deepcopy
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydicom import Dataset, data, dcmread
from pydicom.uid import UID

from dicom.extract_data import build_series_preview

SAMPLES = {
    "ultrasound": ("examples_rgb_color.dcm", "examples_jpeg2k.dcm"),
    "nuclear-medicine": ("JPEG2000.dcm", "JPGExtended.dcm"),
}
STUDIES_PER_PATIENT = (4, 3, 3)
SERIES_PER_STUDY = 6
INSTANCES_PER_SERIES = (5, 4, 4, 4, 4, 4)
MIN_SERIES_PER_STUDY = 2


def main() -> None:
    """Create composite demonstration studies from multi-instance samples."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("outputs"),
        help="Destination root (default: outputs)",
    )
    parser.add_argument(
        "--samples",
        nargs="+",
        choices=tuple(SAMPLES),
        default=tuple(SAMPLES),
        help="Example series to fetch (default: all series)",
    )
    args = parser.parse_args()

    if len(set(args.samples)) < MIN_SERIES_PER_STUDY:
        parser.error("Select at least two different series for each study.")
    if len(set(args.samples)) != len(args.samples):
        parser.error("Each example series may only be selected once.")

    samples = {name: _load_samples(parser, name) for name in args.samples}
    for patient_number, study_count in enumerate(STUDIES_PER_PATIENT, start=1):
        patient_name = f"patient_{patient_number:03}"
        for study_number in range(1, study_count + 1):
            study_name = f"study_{study_number:03}"
            for series_index in range(SERIES_PER_STUDY):
                source_name = args.samples[series_index % len(args.samples)]
                series_name = f"{source_name.replace('-', '_')}_{series_index + 1:02}"
                _write_series(
                    args.output,
                    patient_name=patient_name,
                    study_name=study_name,
                    series_name=series_name,
                    series_number=series_index + 1,
                    samples=samples[source_name],
                    instance_count=INSTANCES_PER_SERIES[series_index],
                )


def _load_samples(parser: argparse.ArgumentParser, series_name: str) -> list[Dataset]:
    """Load and validate the original single-frame instances of a sample series."""
    datasets = []
    source_series_uids = set()
    source_sop_uids = set()
    for name in SAMPLES[series_name]:
        path = data.get_testdata_file(name, download=True)
        if not isinstance(path, str):
            parser.exit(
                1, f"Could not obtain {name}. Check network access and retry.\n"
            )
        dataset = dcmread(path)
        frame_count = int(dataset.get("NumberOfFrames", 1))
        if frame_count != 1:
            parser.error(
                f"{name} contains {frame_count} frames; examples must contain "
                "one slice per DICOM file."
            )
        try:
            instance_number = int(dataset.InstanceNumber)
        except AttributeError, TypeError, ValueError:
            parser.error(f"{name} must have a valid InstanceNumber.")
        if instance_number < 0:
            parser.error(f"{name} must have a non-negative InstanceNumber.")

        study_uid = str(dataset.get("StudyInstanceUID", "")).strip()
        series_uid = str(dataset.get("SeriesInstanceUID", "")).strip()
        sop_uid = str(dataset.get("SOPInstanceUID", "")).strip()
        if not study_uid or not series_uid or not sop_uid:
            parser.error(f"{name} is missing a required DICOM instance UID.")
        source_series_uids.add((study_uid, series_uid))
        source_sop_uids.add(sop_uid)
        datasets.append(dataset)

    if len(source_series_uids) != 1 or len(source_sop_uids) != len(datasets):
        parser.error(f"{series_name} samples must be distinct instances of one series.")
    instance_numbers = [int(dataset.InstanceNumber) for dataset in datasets]
    if len(set(instance_numbers)) != len(instance_numbers):
        parser.error(f"{series_name} samples have duplicate InstanceNumbers.")
    build_series_preview(datasets)
    return datasets


def _write_series(  # noqa: PLR0913
    output: Path,
    *,
    patient_name: str,
    study_name: str,
    series_name: str,
    series_number: int,
    samples: list[Dataset],
    instance_count: int,
) -> None:
    """Repeat sample images with distinct demo identifiers, not invented geometry."""
    directory = (
        output
        / "examples"
        / "patient-studies-250"
        / patient_name
        / study_name
        / series_name
    )
    directory.mkdir(parents=True, exist_ok=True)
    study_key = f"{patient_name}/{study_name}"
    for index in range(instance_count):
        source = (
            samples[-1]
            if index == instance_count - 1
            else samples[index % len(samples)]
        )
        dataset = deepcopy(source)
        dataset.PatientName = f"Demo^{patient_name}"
        dataset.PatientID = patient_name
        dataset.StudyID = study_name
        dataset.StudyDescription = f"Demonstration {study_name} for {patient_name}"
        dataset.StudyInstanceUID = _example_uid(study_key, "study")
        dataset.SeriesInstanceUID = _example_uid(study_key, series_name)
        dataset.SeriesNumber = series_number
        dataset.SeriesDescription = f"Demonstration {series_name}"
        dataset.SOPInstanceUID = _example_uid(study_key, f"{series_name}-{index + 1}")
        dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
        dataset.InstanceNumber = index + 1
        destination = directory / f"image{index + 1:03}.dcm"
        dataset.save_as(destination, enforce_file_format=True)
        sys.stdout.write(f"Ready: {destination}\n")


def _example_uid(name: str, component: str) -> UID:
    """Create a stable unique 2.25 UID for each sample and DICOM level."""
    identifier = uuid5(NAMESPACE_URL, f"pixl-validate:{name}:{component}")
    return UID(f"2.25.{identifier.int}")


if __name__ == "__main__":
    main()
