# Copyright (c) 2026 SAFEHR Data
"""Populate the dashboard with single-frame DICOM examples in study folders."""

import argparse
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydicom import data, dcmread
from pydicom.uid import UID

from dicom.extract_data import build_series_preview

SAMPLES = (
    "CT_small.dcm",
    "MR_small.dcm",
    "MR-SIEMENS-DICOM-WithOverlays.dcm",
    "SC_rgb.dcm",
    "MR_small_jpeg_ls_lossless.dcm",
)


def main() -> None:
    """Fetch samples, check decoding, and save canonical study/series examples."""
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
        choices=SAMPLES,
        default=SAMPLES,
        help="Sample filenames to fetch (default: all five)",
    )
    args = parser.parse_args()

    for name in args.samples:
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
        dataset.StudyInstanceUID = _example_uid(name, "study")
        dataset.SeriesInstanceUID = _example_uid(name, "series")
        dataset.SOPInstanceUID = _example_uid(name, "instance")
        dataset.file_meta.MediaStorageSOPInstanceUID = dataset.SOPInstanceUID
        dataset.InstanceNumber = 1
        build_series_preview([dataset], order_key=None)
        sample_name = Path(name).stem.lower().replace("_", "-")
        destination = (
            args.output
            / "examples"
            / f"study-{sample_name}"
            / f"series-{sample_name}"
            / f"{dataset.Modality}001.dcm"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        dataset.save_as(destination, enforce_file_format=True)
        sys.stdout.write(f"Ready: {destination}\n")


def _example_uid(name: str, component: str) -> UID:
    """Create a stable unique 2.25 UID for each sample and DICOM level."""
    identifier = uuid5(NAMESPACE_URL, f"pixl-validate:{name}:{component}")
    return UID(f"2.25.{identifier.int}")


if __name__ == "__main__":
    main()
