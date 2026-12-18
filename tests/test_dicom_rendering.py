# Copyright (c) 2026 SAFEHR Data
"""Encode decoded frames as PNGs and format metadata for display."""

from io import BytesIO

import numpy as np
from PIL import Image
from pydicom.dataset import Dataset

from dicom.extract_data import DicomImage, image_to_png, metadata_rows


def image(pixels: np.ndarray, photometric: str = "MONOCHROME2") -> DicomImage:
    """Wrap pixels as a decoded frame."""
    dataset = Dataset()
    dataset.PhotometricInterpretation = photometric
    return DicomImage(dataset=dataset, frame_index=0, pixels=pixels)


def decoded(png: bytes) -> np.ndarray:
    """Decode a PNG back to its pixel array."""
    return np.asarray(Image.open(BytesIO(png)))


def test_grayscale_is_scaled_to_its_range() -> None:
    """Grayscale spans 0-255; MONOCHROME1 is inverted; flat frames are black."""
    grey = np.array([[0, 512], [1024, 2048]], dtype=np.uint16)
    assert decoded(image_to_png(image(grey))).tolist() == [[0, 64], [128, 255]]
    inverted = decoded(image_to_png(image(grey, "MONOCHROME1")))
    assert inverted.tolist() == [[255, 191], [128, 0]]
    flat = np.full((2, 2), 7, dtype=np.uint8)
    assert decoded(image_to_png(image(flat))).tolist() == [[0, 0], [0, 0]]


def test_rgb_keeps_its_colours() -> None:
    """8-bit RGB is encoded unchanged."""
    rgb = np.array([[[10, 20, 30]]], dtype=np.uint8)
    assert decoded(image_to_png(image(rgb, "RGB"))).tolist() == [[[10, 20, 30]]]


def test_full_resolution_png_preserves_frame_dimensions() -> None:
    """The PNG has one pixel per frame pixel."""
    pixels = np.zeros((3, 5), dtype=np.uint16)
    with Image.open(BytesIO(image_to_png(image(pixels)))) as rendered:
        assert rendered.size == (5, 3)


def test_metadata_rows_hide_binary_and_summarise_sequences() -> None:
    """Private tags keep their values; binary data and sequences are summarised."""
    dataset = Dataset()
    dataset.PatientID = "first"
    dataset.add_new((0x0011, 0x1010), "LO", "private one")
    dataset.ReferencedImageSequence = [Dataset(), Dataset()]
    dataset.PixelData = b"\x00\x00"
    rows = {row["Tag"]: row for row in metadata_rows(dataset)}
    assert rows["(0011,1010)"]["Value"] == "private one"
    assert rows["(0008,1140)"]["Value"] == "2 sequence item(s)"
    assert rows["(7FE0,0010)"]["Value"] == "<binary data>"
    assert rows["(0010,0020)"]["Name"] == "Patient ID"
