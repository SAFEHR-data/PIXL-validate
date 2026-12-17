# Copyright (c) 2026 SAFEHR Data
"""Save endpoint PNGs and metadata JSON for files from a single DICOM series."""

import argparse
import json
from pathlib import Path

from pydicom import data, dcmread

from dicom.extract_data import (
    DicomSeriesPreview,
    build_series_preview,
    image_to_png,
    metadata_rows,
)


def save_preview(
    preview: DicomSeriesPreview, output: Path
) -> list[dict[str, dict[str, str]]]:
    """
    Write first.png, last.png and metadata.json, as the review page shows them.

    Overwrites earlier outputs and removes endpoint images no longer present.
    Returns the metadata written, one tag-keyed dictionary per dataset.
    """
    output.mkdir(parents=True, exist_ok=True)
    images = {"first.png": preview.first_image, "last.png": preview.last_image}
    for name, image in images.items():
        if image is None:
            (output / name).unlink(missing_ok=True)
        else:
            (output / name).write_bytes(image_to_png(image))
    metadata = [
        {row["Tag"]: row for row in metadata_rows(dataset)}
        for dataset in preview.datasets
    ]
    (output / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return metadata


def main() -> None:
    """Load one series and save its endpoint previews and metadata."""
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
        if not isinstance(sample_path, str):
            parser.error(
                "The pydicom sample emri_small.dcm is unavailable. "
                "Check network access on first use."
            )
        datasets = [dcmread(sample_path)]
    # Use the stored frame order for the single-dataset default sample.
    if args.input_order or not args.files:
        preview = build_series_preview(datasets, order_key=None)
    else:
        preview = build_series_preview(datasets)
    save_preview(preview, args.output)


if __name__ == "__main__":
    main()
