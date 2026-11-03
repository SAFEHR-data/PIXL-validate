# Copyright (c) 2026 SAFEHR Data
"""Print metadata as a dictionary, defaulting to pydicom's multi-frame MR sample."""

import argparse
import json
import sys
from pathlib import Path

from pydicom import data, dcmread

from dicom.extract_data import metadata_rows


def main() -> None:
    """Read a dataset and print metadata keyed by tag without decoding pixels."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file", nargs="?", type=Path, help="DICOM file (default: emri_small.dcm)"
    )
    args = parser.parse_args()

    path = args.file or data.get_testdata_file("emri_small.dcm", download=True)
    if path is None:
        parser.error(
            "The pydicom sample emri_small.dcm is unavailable. "
            "Check network access on first use."
        )
    dataset = dcmread(path)  # pyright: ignore[reportArgumentType]
    metadata = {row["Tag"]: row for row in metadata_rows(dataset)}
    json.dump(metadata, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
