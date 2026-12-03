# Copyright (c) 2026 SAFEHR Data
"""Behavioral tests for series previews and metadata presentation."""

from collections.abc import Callable
from unittest.mock import patch

import numpy as np
import pytest
from pydicom import data, dcmread
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.pixels import get_decoder
from pydicom.pixels.utils import pixel_array
from pydicom.uid import (
    HTJ2K,
    UID,
    ExplicitVRLittleEndian,
    HTJ2KLossless,
    HTJ2KLosslessRPCL,
)

from dicom.extract_data import (
    DicomPreviewError,
    build_series_preview,
    metadata_rows,
)


def make_image(instance: int, values: tuple[int, ...] = (7,)) -> Dataset:
    """Create a small, uncompressed dataset with one pixel per frame."""
    dataset = Dataset()
    dataset.SeriesInstanceUID = "1.2.3"
    dataset.SOPInstanceUID = f"1.2.3.{instance}"
    dataset.InstanceNumber = instance
    dataset.file_meta = FileMetaDataset()
    dataset.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    dataset.Rows = 1
    dataset.Columns = 1
    dataset.SamplesPerPixel = 1
    dataset.PhotometricInterpretation = "MONOCHROME2"
    dataset.BitsAllocated = 8
    dataset.BitsStored = 8
    dataset.HighBit = 7
    dataset.PixelRepresentation = 0
    if len(values) > 1:
        dataset.NumberOfFrames = len(values)
    dataset.PixelData = bytes(values)
    return dataset


def test_sorted_endpoints_preserve_source_order() -> None:
    """Sort image endpoints while preserving all original metadata datasets."""
    first = make_image(1, (10, 11))
    last = make_image(2, (20, 21))
    metadata = Dataset()
    metadata.SeriesInstanceUID = first.SeriesInstanceUID
    source = [last, metadata, first]

    preview = build_series_preview(source)

    assert all(a is b for a, b in zip(preview.datasets, source, strict=True))
    assert preview.first_image is not None
    assert preview.last_image is not None
    assert preview.first_image.dataset is first
    assert preview.last_image.dataset is last
    assert preview.first_image.frame_index == 0
    assert preview.last_image.frame_index == 1
    np.testing.assert_array_equal(preview.first_image.pixels, [[10]])
    np.testing.assert_array_equal(preview.last_image.pixels, [[21]])


@pytest.mark.parametrize(
    "order_key", [None, lambda dataset: -int(dataset.InstanceNumber)]
)
def test_explicit_ordering(order_key: Callable[[Dataset], float] | None) -> None:
    """Honor input order and a custom key instead of the default ordering."""
    source = [make_image(2), make_image(1)]
    preview = build_series_preview(source, order_key=order_key)
    assert preview.first_image is not None
    assert preview.last_image is not None
    assert preview.first_image.dataset is source[0]
    assert preview.last_image.dataset is source[-1]


def test_single_frame_is_decoded_once() -> None:
    """Share a single decoded image between both endpoints."""
    with patch(
        "dicom.extract_data.pixel_array", return_value=np.array([[7]])
    ) as decode:
        preview = build_series_preview([make_image(1)])

    decode.assert_called_once()
    assert preview.first_image is preview.last_image


def test_multiframe_endpoints_only() -> None:
    """Decode just the endpoint frames of a multi-frame dataset."""
    dataset = make_image(1, (10, 11, 12))
    with patch("dicom.extract_data.pixel_array", wraps=pixel_array) as decode:
        preview = build_series_preview([dataset])

    assert [call.kwargs["index"] for call in decode.call_args_list] == [0, 2]
    assert preview.last_image is not None
    np.testing.assert_array_equal(preview.last_image.pixels, [[12]])


def test_jpeg_ls_pixels_match_uncompressed_sample() -> None:
    """Decode the lossless JPEG-LS sample without changing its pixel values."""
    compressed = data.get_testdata_file("MR_small_jpeg_ls_lossless.dcm", download=False)
    original = data.get_testdata_file("MR_small.dcm", download=False)
    assert isinstance(compressed, str)
    assert isinstance(original, str)
    preview = build_series_preview([dcmread(compressed)])
    assert preview.first_image is not None
    np.testing.assert_array_equal(preview.first_image.pixels, pixel_array(original))


@pytest.mark.parametrize(
    "filename",
    [
        "MR_small_RLE.dcm",
        "MR_small_jp2klossless.dcm",
        "SC_rgb_jpeg.dcm",
        "SC_rgb_jpeg_gdcm.dcm",
    ],
)
def test_common_compressed_transfer_syntaxes_decode(filename: str) -> None:
    """Decode RLE, JPEG, and JPEG 2000 samples in a series preview."""
    path = data.get_testdata_file(filename, download=False)
    assert isinstance(path, str)
    preview = build_series_preview([dcmread(path)])
    assert preview.first_image is not None
    assert preview.first_image.pixels.size


@pytest.mark.parametrize(
    "filename",
    ["MR_small_jp2klossless.dcm", "SC_rgb_jpeg.dcm", "SC_rgb_jpeg_gdcm.dcm"],
)
def test_pylibjpeg_plugin_decodes_samples(filename: str) -> None:
    """Exercise the bundled JPEG and JPEG 2000 pylibjpeg plugins directly."""
    path = data.get_testdata_file(filename, download=False)
    assert isinstance(path, str)
    assert pixel_array(dcmread(path), decoding_plugin="pylibjpeg").size


@pytest.mark.parametrize("uid", [HTJ2KLossless, HTJ2KLosslessRPCL, HTJ2K])
def test_htj2k_decoder_is_available(uid: UID) -> None:
    """Register a decoder for each DICOM HTJ2K transfer syntax."""
    assert get_decoder(uid).is_available


def test_empty_and_metadata_only_series() -> None:
    """Return metadata without attempting to decode absent pixel data."""
    metadata = Dataset()
    metadata.SeriesInstanceUID = "1.2.3"
    for source in ([], [metadata]):
        with patch("dicom.extract_data.pixel_array") as decode:
            preview = build_series_preview(source)
        decode.assert_not_called()
        assert preview.datasets == tuple(source)
        assert preview.first_image is None
        assert preview.last_image is None


@pytest.mark.parametrize("uid", [None, "", "1.2.4"])
def test_invalid_series(uid: str | None) -> None:
    """Reject missing or mixed series identifiers, even on metadata datasets."""
    metadata = Dataset()
    if uid is not None:
        metadata.SeriesInstanceUID = uid
    with pytest.raises(ValueError, match=r"SeriesInstanceUID|same DICOM series"):
        build_series_preview([make_image(1), metadata])


def test_ambiguous_and_missing_ordering() -> None:
    """Reject duplicate and missing keys unless input order is requested."""
    source = [make_image(1), make_image(1)]
    with pytest.raises(ValueError, match="duplicate ordering keys"):
        build_series_preview(source)
    del source[0].InstanceNumber
    with pytest.raises(ValueError, match="missing InstanceNumber"):
        build_series_preview(source)
    assert build_series_preview(source, order_key=None).first_image is not None


def test_invalid_interior_frame_count_prevents_decoding() -> None:
    """Validate interior images even though only endpoint pixels are decoded."""
    source = [make_image(1), make_image(2), make_image(3)]
    source[1].NumberOfFrames = 0
    with (
        patch("dicom.extract_data.pixel_array") as decode,
        pytest.raises(ValueError, match="Invalid NumberOfFrames"),
    ):
        build_series_preview(source)
    decode.assert_not_called()


def test_decode_failure_preserves_cause() -> None:
    """Attach instance and frame context without losing the decoder failure."""
    cause = RuntimeError("decoder unavailable")
    with (
        patch("dicom.extract_data.pixel_array", side_effect=cause),
        pytest.raises(
            DicomPreviewError, match=r"frame 0 of instance 1\.2\.3\.1"
        ) as error,
    ):
        build_series_preview([make_image(1)])
    assert error.value.__cause__ is cause


def test_metadata_values() -> None:
    """Keep private fields, summarize sequences, and hide binary payloads."""
    dataset = make_image(1)
    dataset.PatientName = "Doe^Jane"
    dataset.ReferencedImageSequence = [Dataset()]
    dataset.add_new((0x0011, 0x1010), "LO", "private")
    rows = metadata_rows(dataset)
    by_keyword = {row["Keyword"]: row for row in rows}
    assert by_keyword["PatientName"] == {
        "Tag": "(0010,0010)",
        "Name": "Patient's Name",
        "Keyword": "PatientName",
        "VR": "PN",
        "Value": "Doe^Jane",
    }
    assert by_keyword["PixelData"]["Value"] == "<binary data>"
    assert by_keyword["ReferencedImageSequence"]["Value"] == "1 sequence item(s)"
    assert any(row["Value"] == "private" for row in rows)
    assert len(rows) == len(dataset)
