# Copyright (c) 2026 SAFEHR Data
"""
Render a series' first and last frames as PNGs, cached on disk.

The cache key includes the instance's scanned file signature, so a file that
changed since the scan never reuses an image rendered from its old contents.
"""

import hashlib
import os
import tempfile
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from django.conf import settings
from pydicom import Dataset, dcmread

from dicom.extract_data import (
    PIXEL_DATA_TAGS,
    build_series_preview,
    image_to_pillow_png,
)
from pixl_validate.sources import read_dicom

if TYPE_CHECKING:
    from pixl_validate.models import Instance


def read_instance(instance: Instance, *, pixels: bool = True) -> Dataset:
    """Read a stored instance from its source folder."""
    source = Path(instance.series.study.source.path)
    data = read_dicom(source, instance.path)
    return dcmread(BytesIO(data), stop_before_pixels=not pixels)


def frame_png(instance: Instance, *, last: bool) -> bytes | None:
    """
    Return the instance's first (or last) frame as PNG, or None without pixels.

    Raises OSError or ValueError when the file cannot be read or decoded.
    """
    cache = _cache_path(instance, last=last)
    if cache.exists():
        return cache.read_bytes() or None
    dataset = read_instance(instance)
    png = b""
    if any(tag in dataset for tag in PIXEL_DATA_TAGS):
        preview = build_series_preview([dataset], order_key=None)
        image = preview.last_image if last else preview.first_image
        if image is not None:
            png = image_to_pillow_png(image)
    _write_atomically(cache, png)
    return png or None


def _cache_path(instance: Instance, *, last: bool) -> Path:
    """Locate the cached PNG for this file version and frame."""
    key = "|".join(
        (
            instance.series.study.source.path,
            instance.path,
            instance.signature,
            "last" if last else "first",
        )
    )
    digest = hashlib.sha256(key.encode()).hexdigest()
    return Path(settings.MEDIA_ROOT) / "previews" / digest[:2] / f"{digest}.png"


def _write_atomically(path: Path, data: bytes) -> None:
    """Write via a temporary file so a concurrent reader never sees half a PNG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "wb") as stream:
        stream.write(data)
    Path(temporary).replace(path)
