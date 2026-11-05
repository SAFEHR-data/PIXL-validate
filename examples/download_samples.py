# Copyright (c) 2026 SAFEHR Data
"""Populate the dashboard with a small selection of pydicom sample files."""

import argparse
import sys
from pathlib import Path
from shutil import copyfile

from pydicom import data, dcmread

from dicom.extract_data import build_series_preview

SAMPLES = (
    "CT_small.dcm",
    "MR_small.dcm",
    "emri_small.dcm",
    "MR-SIEMENS-DICOM-WithOverlays.dcm",
    "SC_rgb.dcm",
)


def main() -> None:
    """Fetch samples through pydicom, check decoding, and copy them into outputs."""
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
        # Fail visibly if a sample cannot be decoded by the dashboard.
        dataset = dcmread(path)
        build_series_preview([dataset], order_key=None)
        group = "example-mri" if dataset.Modality == "MR" else "example-mixed"
        destination = args.output / group / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        copyfile(path, destination)
        sys.stdout.write(f"Ready: {destination}\n")


if __name__ == "__main__":
    main()
