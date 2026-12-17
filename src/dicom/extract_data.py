# Copyright (c) 2026 SAFEHR Data
"""Build endpoint previews and table-ready metadata from loaded DICOM datasets."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BytesIO

import numpy as np
import numpy.typing as npt
from matplotlib.figure import Figure
from PIL import Image
from pydicom import Dataset
from pydicom.pixels.utils import pixel_array


@dataclass(kw_only=True, frozen=True)
class DicomImage:
    """A decoded frame and the dataset it came from."""

    dataset: Dataset
    frame_index: int
    pixels: npt.NDArray[np.generic]


@dataclass(kw_only=True, frozen=True)
class DicomSeriesPreview:
    """Datasets in input order and endpoint images in the chosen image order."""

    datasets: tuple[Dataset, ...]
    first_image: DicomImage | None = None
    last_image: DicomImage | None = None


@dataclass(kw_only=True, frozen=True)
class DicomSeriesDisplay:
    """
    Up to two endpoint frames, figures, and metadata dictionaries in input order.

    Each metadata dictionary maps a tag string to its metadata_rows entry.
    Tags preserve private fields whose keywords may be empty or duplicated.
    Figures, frames, and nested dictionaries remain mutable despite the frozen
    wrapper.
    """

    images: tuple[Figure, ...]
    decoded_images: tuple[DicomImage, ...]
    metadata: tuple[dict[str, dict[str, str]], ...]


class DicomPreviewError(RuntimeError):
    """An endpoint image could not be decoded."""


PIXEL_DATA_TAGS = (
    0x7FE00010,  # Pixel Data
    0x7FE00008,  # Float Pixel Data
    0x7FE00009,  # Double Float Pixel Data
)
BINARY_VALUE_REPRESENTATIONS = frozenset(
    {"OB", "OW", "OB or OW", "OF", "OD", "OL", "OV", "UN"},
)


def _instance_number(dataset: Dataset) -> float:
    """Return an instance number suitable for ordering."""
    value = dataset.get("InstanceNumber")

    if value is None or value == "":
        msg = (
            "An image is missing InstanceNumber. "
            "Provide an order_key or explicitly use input order."
        )
        raise ValueError(msg)

    return float(int(value))


def _frame_count(dataset: Dataset) -> int:
    """Return the frame count, validating it when present."""
    value = dataset.get("NumberOfFrames", 1)

    try:
        count = int(value)
    except (TypeError, ValueError) as exc:
        msg = f"Invalid NumberOfFrames: {value!r}"
        raise ValueError(msg) from exc

    if count < 1:
        msg = f"Invalid NumberOfFrames: {count}"
        raise ValueError(msg)

    return count


def _decode_image(dataset: Dataset, frame_index: int) -> DicomImage:
    """Decode one frame, preserving the original failure as its cause."""
    try:
        pixels = pixel_array(dataset, index=frame_index)
    except Exception as exc:
        # Decoder failures can originate from several optional backends.
        uid = dataset.get("SOPInstanceUID", "<unknown>")
        msg = f"Could not decode frame {frame_index} of instance {uid}."
        raise DicomPreviewError(msg) from exc

    return DicomImage(
        dataset=dataset,
        frame_index=frame_index,
        pixels=pixels,
    )


def _validate_series(datasets: Sequence[Dataset]) -> None:
    """Require a nonempty series UID shared by every supplied dataset."""
    series_uids = [
        str(dataset.get("SeriesInstanceUID", "")).strip() for dataset in datasets
    ]

    if any(not uid for uid in series_uids):
        msg = "Every dataset must have a SeriesInstanceUID."
        raise ValueError(msg)

    if len(set(series_uids)) != 1:
        msg = "Datasets must belong to the same DICOM series."
        raise ValueError(msg)


def _ordered_images(
    datasets: Sequence[Dataset],
    order_key: Callable[[Dataset], float] | None,
) -> list[Dataset]:
    """Select pixel-bearing datasets and require unambiguous image ordering."""
    images = [
        dataset
        for dataset in datasets
        if any(tag in dataset for tag in PIXEL_DATA_TAGS)
    ]

    if order_key is None:
        return images

    keys = [order_key(dataset) for dataset in images]

    if len(set(keys)) != len(keys):
        msg = (
            "Image ordering is ambiguous: duplicate ordering keys. "
            "Provide a different order_key or explicitly use input order."
        )
        raise ValueError(msg)

    return [
        dataset
        for _, dataset in sorted(
            zip(keys, images, strict=True),
            key=lambda pair: pair[0],
        )
    ]


def build_series_preview(
    datasets: Sequence[Dataset],
    *,
    order_key: Callable[[Dataset], float] | None = _instance_number,
) -> DicomSeriesPreview:
    """
    Validate one series and decode only its first and last image frames.

    Image datasets are sorted by InstanceNumber by default. A custom order_key
    must return unique numeric keys; None preserves input order. Stored frame
    order is retained within each dataset. The result's datasets always retain
    input order, including datasets without pixel data.

    Empty input or a series without pixel data produces no images. A single
    frame is decoded once and shared by first_image and last_image.

    Invalid series identifiers, ambiguous ordering, or invalid frame counts
    raise ValueError. Decoding failures raise DicomPreviewError with the
    underlying exception as its cause. Pixels are decoder output; no display
    windowing or intensity rescaling is applied here.
    """
    source = tuple(datasets)

    if not source:
        return DicomSeriesPreview(datasets=())

    _validate_series(source)
    images = _ordered_images(source, order_key)

    if not images:
        return DicomSeriesPreview(datasets=source)

    # Validate all image frame counts before decoding either endpoint.
    counts = [_frame_count(dataset) for dataset in images]

    first_image = _decode_image(images[0], frame_index=0)

    if len(images) == 1 and counts[0] == 1:
        last_image = first_image
    else:
        last_image = _decode_image(
            images[-1],
            frame_index=counts[-1] - 1,
        )

    return DicomSeriesPreview(
        datasets=source,
        first_image=first_image,
        last_image=last_image,
    )


def metadata_rows(dataset: Dataset) -> list[dict[str, str]]:
    """Format top-level elements, hiding binary values and summarizing sequences."""
    rows = []

    for element in dataset:
        # Avoid displaying binary payloads in the metadata table.
        if element.VR in BINARY_VALUE_REPRESENTATIONS:
            value = "<binary data>"
        elif element.VR == "SQ":
            value = f"{len(element.value)} sequence item(s)"
        else:
            value = str(element.value)

        rows.append(
            {
                "Tag": str(element.tag),
                "Name": element.name,
                "Keyword": element.keyword,
                "VR": element.VR,
                "Value": value,
            }
        )

    return rows


def image_to_figure(image: DicomImage) -> Figure:
    """
    Plot a decoded frame in a standalone Matplotlib figure with hidden axes.

    Two-dimensional pixels use grayscale (reversed for MONOCHROME1); decoded
    RGB arrays retain their colors. Matplotlib scales grayscale values to the
    frame's range. No modality/VOI LUT, windowing, palette lookup, or pixel-spacing
    correction is applied. This is a basic view of the decoded pixel array.

    The figure can be embedded or saved with savefig. It is not registered with
    pyplot, does not open a window, and does not modify the input pixels.
    """
    figure = Figure()
    axes = figure.subplots()
    if image.pixels.ndim == 2:  # noqa: PLR2004
        cmap = (
            "gray_r"
            if image.dataset.get("PhotometricInterpretation") == "MONOCHROME1"
            else "gray"
        )
        axes.imshow(image.pixels, cmap=cmap, interpolation="nearest", origin="upper")
    else:
        axes.imshow(image.pixels, interpolation="nearest", origin="upper")
    axes.set_axis_off()
    return figure


def image_to_png(image: DicomImage) -> bytes:
    """Encode a full-resolution PNG for detailed interactive inspection."""
    rows, columns = image.pixels.shape[:2]
    figure = image_to_figure(image)
    figure.set_dpi(100)
    figure.set_size_inches(columns / 100, rows / 100, forward=True)
    figure.axes[0].set_position((0, 0, 1, 1))
    output = BytesIO()
    figure.savefig(output, format="png", dpi=100, pad_inches=0)
    return output.getvalue()


def image_to_pillow_png(image: DicomImage) -> bytes:
    """
    Encode a full-resolution PNG without Matplotlib.

    Matches ``image_to_figure``: grayscale frames are scaled from their own
    minimum to maximum (reversed for MONOCHROME1) and RGB frames keep their
    colours. No modality/VOI LUT or windowing is applied.
    """
    pixels = np.asarray(image.pixels)
    if pixels.ndim == 2 or pixels.dtype != np.uint8:  # noqa: PLR2004
        values = pixels.astype(np.float64)
        low, high = float(values.min()), float(values.max())
        scaled = (
            np.zeros_like(values)
            if high == low
            else (values - low) / (high - low) * 255
        )
        if pixels.ndim == 2 and (  # noqa: PLR2004
            image.dataset.get("PhotometricInterpretation") == "MONOCHROME1"
        ):
            scaled = 255 - scaled
        pixels = scaled.round().astype(np.uint8)
    output = BytesIO()
    Image.fromarray(pixels).save(output, format="PNG")
    return output.getvalue()


def render_series_preview(preview: DicomSeriesPreview) -> DicomSeriesDisplay:
    """
    Combine endpoint figures with tag-keyed metadata for every source dataset.

    Images are in first/last order. A shared single-frame endpoint is rendered
    once; empty or metadata-only previews have no figures. Metadata retains the
    preview's dataset order, including datasets without images. Pixel data is
    already decoded, so rendering never reads files or invokes a DICOM decoder.
    """
    images = []
    decoded_images = []
    if preview.first_image is not None:
        images.append(image_to_figure(preview.first_image))
        decoded_images.append(preview.first_image)
    if preview.last_image is not None and preview.last_image is not preview.first_image:
        images.append(image_to_figure(preview.last_image))
        decoded_images.append(preview.last_image)

    return DicomSeriesDisplay(
        images=tuple(images),
        decoded_images=tuple(decoded_images),
        metadata=tuple(
            {row["Tag"]: row for row in metadata_rows(dataset)}
            for dataset in preview.datasets
        ),
    )
