# Copyright (c) 2026 SAFEHR Data
"""Read series headers efficiently and reuse scans across Streamlit reruns."""

import io
import os
import zipfile
from pathlib import Path

import pytest
from pydicom import Dataset

from dicom.series import scan_dicom_series
from pixl_validate import sources
from pixl_validate.data_source import review_sources, source_fingerprint
from pixl_validate.sources import read_dicom_headers
from tests.test_dicom_series import make_dataset

PIXEL_BYTES = 1024 * 1024
INSTANCE_COUNT = 12


def dicom_bytes(dataset: Dataset) -> bytes:
    """Serialize a dataset as a DICOM file."""
    buffer = io.BytesIO()
    dataset.save_as(buffer, enforce_file_format=True)
    return buffer.getvalue()


def write_study_zip(path: Path, count: int, *, pixel_bytes: int = 1) -> Path:
    """Write one zipped study/series with ``count`` ordered instances."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for instance in range(1, count + 1):
            dataset = make_dataset(instance=instance)
            if pixel_bytes > 1:
                dataset.Rows = dataset.Columns = int(pixel_bytes**0.5)
                dataset.PixelData = os.urandom(dataset.Rows * dataset.Columns)
            archive.writestr(f"study/series/MR{instance:03d}.dcm", dicom_bytes(dataset))
    return path


def test_scan_opens_each_zip_once_for_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Open a zip once to list and once to read headers, not once per member."""
    write_study_zip(tmp_path / "study.zip", INSTANCE_COUNT)
    opened = []
    real_zipfile = zipfile.ZipFile

    def counting_zipfile(file: Path) -> zipfile.ZipFile:
        opened.append(file)
        return real_zipfile(file)

    monkeypatch.setattr(sources.zipfile, "ZipFile", counting_zipfile)
    scan = scan_dicom_series(tmp_path)

    assert len(scan.series[0].instances) == INSTANCE_COUNT
    assert not scan.errors
    assert len(opened) == 2  # noqa: PLR2004


def test_header_scan_does_not_decompress_pixel_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stream members so only the bytes before PixelData are inflated."""
    write_study_zip(tmp_path / "study.zip", 3, pixel_bytes=PIXEL_BYTES)
    inflated = []
    real_read = zipfile.ZipExtFile.read

    def counting_read(self: zipfile.ZipExtFile, n: int = -1) -> bytes:
        data = real_read(self, n)
        inflated.append(len(data))
        return data

    monkeypatch.setattr(zipfile.ZipExtFile, "read", counting_read)
    headers = dict(
        read_dicom_headers(
            tmp_path, [f"study.zip/study/series/MR00{i}.dcm" for i in (1, 2, 3)]
        )
    )

    assert all(isinstance(header, Dataset) for header in headers.values())
    first = headers["study.zip/study/series/MR001.dcm"]
    assert isinstance(first, Dataset)
    assert "PixelData" not in first
    assert sum(inflated) < PIXEL_BYTES // 10


def test_header_reader_reports_errors_per_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Yield an exception for each unreadable name and keep reading the rest."""
    good = dicom_bytes(make_dataset())
    with zipfile.ZipFile(tmp_path / "batch.zip", "w") as archive:
        archive.writestr("good.dcm", good)
        archive.writestr("big.dcm", good + b"0" * 100)
        archive.writestr("junk.dcm", b"not dicom")
    (tmp_path / "loose.dcm").write_bytes(good)
    (tmp_path / "junk.dcm").write_bytes(b"not dicom")
    (tmp_path / "broken.zip").write_bytes(b"PK\x03\x04 truncated")
    monkeypatch.setenv("MAX_DICOM_BYTES", str(len(good)))

    headers = dict(
        read_dicom_headers(
            tmp_path,
            [
                "batch.zip/good.dcm",
                "batch.zip/big.dcm",
                "batch.zip/junk.dcm",
                "batch.zip/missing.dcm",
                "batch.zip/../escape.dcm",
                "broken.zip/a.dcm",
                "loose.dcm",
                "junk.dcm",
            ],
        )
    )

    assert isinstance(headers["batch.zip/good.dcm"], Dataset)
    assert isinstance(headers["loose.dcm"], Dataset)
    assert "byte limit" in str(headers["batch.zip/big.dcm"])
    assert isinstance(headers["batch.zip/junk.dcm"], Exception)
    assert "is not in" in str(headers["batch.zip/missing.dcm"])
    assert "Invalid zip member" in str(headers["batch.zip/../escape.dcm"])
    assert "Not a readable zip" in str(headers["broken.zip/a.dcm"])
    assert isinstance(headers["junk.dcm"], Exception)


def test_corrupt_member_is_a_scan_error(tmp_path: Path) -> None:
    """Report a member whose compressed payload is corrupt as a metadata error."""
    archive = write_study_zip(tmp_path / "study.zip", 1, pixel_bytes=PIXEL_BYTES)
    data = bytearray(archive.read_bytes())
    data[100:200] = bytes(100)
    archive.write_bytes(bytes(data))

    scan = scan_dicom_series(tmp_path)

    assert not scan.series
    assert scan.errors
    assert "could not read DICOM metadata" in scan.errors[0]


def test_review_sources_reuses_scan_until_files_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Serve reruns from the cache and rescan when a zip is replaced."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    source = tmp_path / "source"
    write_study_zip(source / "study.zip", 2)

    first = review_sources(source)
    assert review_sources(source) is first

    write_study_zip(source / "study.zip", 3)
    changed = review_sources(source)
    assert changed is not first
    assert len(changed.series[0].instances) == 3  # noqa: PLR2004


def test_fingerprint_skips_excluded_and_unrelated_files(tmp_path: Path) -> None:
    """Only DICOM files and zips outside excluded folders key the cache."""
    write_study_zip(tmp_path / "study.zip", 1)
    (tmp_path / "notes.txt").write_text("ignored")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    (uploads / "a.dcm").write_bytes(b"a")

    fingerprint = source_fingerprint(tmp_path, (uploads.resolve(),))

    assert [Path(path).name for path, *_ in fingerprint] == ["study.zip"]
