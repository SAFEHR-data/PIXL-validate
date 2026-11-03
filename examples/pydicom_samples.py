# Copyright (c) 2026 SAFEHR Data
"""Render a pydicom sample and print its metadata dictionary as JSON."""

import argparse
import json
import sys
from pathlib import Path
from shutil import copyfile

from pydicom import data, dcmread

from dicom.extract_data import build_series_preview, render_series_preview
from examples.preview_series import save_display


def main() -> None:
    """Export previews and metadata, downloading and caching the sample if needed."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample",
        choices=("emri_small.dcm", "CT_small.dcm", "MR_small.dcm", "rtdose.dcm"),
        default="emri_small.dcm",
        help="Pydicom sample (default: emri_small.dcm, containing 10 MR frames)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output directory; files are overwritten (default: outputs/<sample stem>)",
    )
    args = parser.parse_args()
    output = args.output or Path("outputs") / Path(args.sample).stem

    path = data.get_testdata_file(args.sample, download=True)
    if path is None:
        parser.error(f"The pydicom sample {args.sample} is unavailable.")
    dataset = dcmread(path)  # pyright: ignore[reportArgumentType]
    # Each sample is a separate series. RT Dose has no InstanceNumber, so use
    # stored frame order within this single dataset explicitly.
    preview = build_series_preview([dataset], order_key=None)
    display = render_series_preview(preview)
    save_display(display, output)
    copyfile(path, output / args.sample)  # pyright: ignore[reportArgumentType]
    json.dump(display.metadata[0], sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
