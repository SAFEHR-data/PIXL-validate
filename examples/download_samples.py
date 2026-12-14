# Copyright (c) 2026 SAFEHR Data
"""Populate the dashboard with multi-instance DICOM series in study folders."""

import argparse
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydicom import data, dcmread
from pydicom.uid import UID

from dicom.extract_data import build_series_preview

SAMPLES = {
    "ultrasound": ("examples_rgb_color.dcm", "examples_jpeg2k.dcm"),
    "nuclear-medicine": ("JPEG2000.dcm", "JPGExtended.dcm"),
}


def main() -> None:
    """Fetch multi-instance samples and save canonical study/series examples."""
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

    for series_name in args.samples:
        datasets = []
        destinations = []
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
            dataset.StudyInstanceUID = _example_uid(series_name, "study")
            dataset.SeriesInstanceUID = _example_uid(series_name, "series")
            dataset.SOPInstanceUID = _example_uid(
                series_name, f"instance-{instance_number}"
            )
            dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
            dataset.InstanceNumber = instance_number
            datasets.append(dataset)
            filename = f"{dataset.Modality}{instance_number:03}.dcm"
            destinations.append(
                args.output
                / "examples"
                / "multiple-instances"
                / f"study-{series_name}"
                / f"series-{series_name}"
                / filename
            )

        if len(source_series_uids) != 1 or len(source_sop_uids) != len(datasets):
            parser.error(
                f"{series_name} samples must be distinct instances of one series."
            )
        instance_numbers = [int(dataset.InstanceNumber) for dataset in datasets]
        if len(set(instance_numbers)) != len(instance_numbers):
            parser.error(f"{series_name} samples have duplicate InstanceNumbers.")
        build_series_preview(datasets)
        for dataset, destination in zip(datasets, destinations, strict=True):
            destination.parent.mkdir(parents=True, exist_ok=True)
            dataset.save_as(destination, enforce_file_format=True)
            sys.stdout.write(f"Ready: {destination}\n")


def _example_uid(name: str, component: str) -> UID:
    """Create a stable unique 2.25 UID for each sample and DICOM level."""
    identifier = uuid5(NAMESPACE_URL, f"pixl-validate:{name}:{component}")
    return UID(f"2.25.{identifier.int}")


if __name__ == "__main__":
    main()
