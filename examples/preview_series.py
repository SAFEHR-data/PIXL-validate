# Copyright (c) 2026 SAFEHR Data
"""Save endpoint PNGs and metadata JSON for files from a single DICOM series."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING

from pydicom import data, dcmread

from dicom.extract_data import build_series_preview, render_series_preview

if TYPE_CHECKING:
    from dicom.extract_data import DicomSeriesDisplay


def save_display(display: DicomSeriesDisplay, output: Path) -> None:
    """Overwrite generated outputs and remove endpoint images no longer present."""
    output.mkdir(parents=True, exist_ok=True)
    image_names = ("first.png", "last.png")
    for name, figure in zip(image_names, display.images, strict=False):
        figure.savefig(output / name, bbox_inches="tight", pad_inches=0)
        figure.clear()
    (output / "metadata.json").write_text(
        json.dumps(display.metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    for name in image_names[len(display.images) :]:
        (output / name).unlink(missing_ok=True)


def main() -> None:
    """Load one series and demonstrate the combined display container."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="Files from one series (default: multi-frame emri_small.dcm)",
    )
    parser.add_argument(
        "--output",
        default=Path("outputs/series"),
        type=Path,
        help="Output directory; files are overwritten (default: outputs/series)",
    )
    parser.add_argument(
        "--input-order",
        action="store_true",
        help="Use argument order instead of sorting by InstanceNumber",
    )
    args = parser.parse_args()

    if args.files:
        datasets = [dcmread(path) for path in args.files]
    else:
        sample_path = data.get_testdata_file("emri_small.dcm", download=True)
        if sample_path is None:
            parser.error(
                "The pydicom sample emri_small.dcm is unavailable. "
                "Check network access on first use."
            )
        datasets = [dcmread(sample_path)]  # pyright: ignore[reportArgumentType]

    # Use the stored frame order for the single-dataset default sample.
    if args.input_order or not args.files:
        preview = build_series_preview(datasets, order_key=None)
    else:
        preview = build_series_preview(datasets)
    display = render_series_preview(preview)
    save_display(display, args.output)


if __name__ == "__main__":
    main()
