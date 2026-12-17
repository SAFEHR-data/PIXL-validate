# Copyright (c) 2026 SAFEHR Data
"""Test Matplotlib rendering and combined series display data."""

from io import BytesIO
from unittest.mock import patch

import numpy as np
import pytest
from matplotlib import pyplot as plt
from PIL import Image
from pydicom.dataset import Dataset

from dicom.extract_data import (
    DicomImage,
    DicomSeriesPreview,
    image_to_figure,
    image_to_png,
    metadata_rows,
    render_series_preview,
)


@pytest.mark.parametrize(
    ("photometric", "cmap"), [("MONOCHROME1", "gray_r"), ("MONOCHROME2", "gray")]
)
def test_grayscale_figure(photometric: str, cmap: str) -> None:
    """Render unchanged grayscale pixels with the appropriate display polarity."""
    dataset = Dataset()
    dataset.PhotometricInterpretation = photometric
    pixels = np.array([[0, 10], [20, 30]], dtype=np.uint16)
    image = DicomImage(dataset=dataset, frame_index=0, pixels=pixels)
    registered_figures = plt.get_fignums()

    figure = image_to_figure(image)

    axes = figure.axes[0]
    artist = axes.images[0]
    assert artist.get_cmap().name == cmap
    assert not axes.axison
    np.testing.assert_array_equal(artist.get_array(), pixels)
    np.testing.assert_array_equal(pixels, [[0, 10], [20, 30]])
    assert plt.get_fignums() == registered_figures
    output = BytesIO()
    figure.savefig(output, format="png")
    assert output.getvalue().startswith(b"\x89PNG\r\n\x1a\n")


def test_rgb_figure() -> None:
    """Keep RGB channel values when plotting color frames."""
    dataset = Dataset()
    dataset.PhotometricInterpretation = "RGB"
    pixels = np.array([[[255, 0, 0], [0, 255, 0]]], dtype=np.uint8)

    figure = image_to_figure(DicomImage(dataset=dataset, frame_index=0, pixels=pixels))

    np.testing.assert_array_equal(figure.axes[0].images[0].get_array(), pixels)


def test_full_resolution_png_preserves_frame_dimensions() -> None:
    """Keep the original pixel dimensions in the image used by the zoom view."""
    pixels = np.arange(600, dtype=np.uint16).reshape(20, 30)
    image = DicomImage(dataset=Dataset(), frame_index=0, pixels=pixels)

    with Image.open(BytesIO(image_to_png(image))) as rendered:
        assert rendered.size == (30, 20)


@pytest.mark.parametrize("frame_count", [0, 1, 2])
def test_display_endpoints_and_metadata(frame_count: int) -> None:
    """Render zero, one, or two endpoints and retain metadata in input order."""
    dataset = Dataset()
    dataset.PatientID = "first"
    dataset.add_new((0x0011, 0x1010), "LO", "private one")
    dataset.add_new((0x0011, 0x1020), "LO", "private two")
    dataset.PixelData = b"\x00\x00"
    metadata_only = Dataset()
    metadata_only.PatientID = "second"
    frames = [
        DicomImage(dataset=dataset, frame_index=i, pixels=np.array([[i]]))
        for i in range(frame_count)
    ]
    preview = DicomSeriesPreview(
        datasets=(metadata_only, dataset),
        first_image=frames[0] if frames else None,
        last_image=frames[-1] if frames else None,
    )

    with patch("dicom.extract_data.pixel_array") as decode:
        display = render_series_preview(preview)

    decode.assert_not_called()
    assert len(display.images) == frame_count
    for figure, frame in zip(display.images, frames, strict=True):
        np.testing.assert_array_equal(
            figure.axes[0].images[0].get_array(), frame.pixels
        )
    assert display.metadata == tuple(
        {row["Tag"]: row for row in metadata_rows(source)}
        for source in (metadata_only, dataset)
    )
    assert display.metadata[1]["(0011,1010)"]["Value"] == "private one"
    assert display.metadata[1]["(0011,1020)"]["Value"] == "private two"
    assert display.metadata[1]["(7FE0,0010)"]["Value"] == "<binary data>"


def test_empty_display() -> None:
    """An empty preview produces an empty display container."""
    display = render_series_preview(DicomSeriesPreview(datasets=()))
    assert display.images == ()
    assert display.metadata == ()
