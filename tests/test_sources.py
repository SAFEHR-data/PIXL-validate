# Copyright (c) 2026 SAFEHR Data
"""Read DICOM files from folders, including in memory from zip archives."""

import os
import struct
import zipfile
from pathlib import Path

import pytest

from pixl_validate.sources import (
    file_signatures,
    list_dicoms,
    read_dicom,
    source_path,
    study_of,
)


def make_zip(path: Path, members: dict[str, bytes]) -> Path:
    """Write a deflated zip containing the given members."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def update_member_header(
    archive_path: Path, *, flag_bits: int | None = None, compression: int | None = None
) -> None:
    """Change ZIP metadata in both headers for a single-member archive."""
    with zipfile.ZipFile(archive_path) as archive:
        info = archive.getinfo("blocked.dcm")
    data = bytearray(archive_path.read_bytes())
    central_header = data.index(b"PK\x01\x02")
    if flag_bits is not None:
        struct.pack_into("<H", data, info.header_offset + 6, flag_bits)
        struct.pack_into("<H", data, central_header + 8, flag_bits)
    if compression is not None:
        struct.pack_into("<H", data, info.header_offset + 8, compression)
        struct.pack_into("<H", data, central_header + 10, compression)
    archive_path.write_bytes(data)


def test_folder_lists_loose_files_and_zip_members(tmp_path: Path) -> None:
    """List nested .dcm files and every zip's .dcm members under one folder."""
    (tmp_path / "loose").mkdir()
    (tmp_path / "loose" / "a.dcm").write_bytes(b"loose")
    (tmp_path / "notes.txt").write_bytes(b"n")
    make_zip(tmp_path / "b.zip", {"series/1.dcm": b"b1", "readme.txt": b"r"})
    make_zip(tmp_path / "site" / "C.ZIP", {"2.DCM": b"c2", "empty/": b""})
    (tmp_path / "partial.zip").write_bytes(b"PK\x03\x04 still uploading")
    listing = list_dicoms(tmp_path)
    assert listing.names == ["b.zip/series/1.dcm", "loose/a.dcm", "site/C.ZIP/2.DCM"]
    assert listing.unreadable == [tmp_path / "partial.zip"]
    assert read_dicom(tmp_path, "loose/a.dcm") == b"loose"
    assert read_dicom(tmp_path, "b.zip/series/1.dcm") == b"b1"
    assert read_dicom(tmp_path, "site/C.ZIP/2.DCM") == b"c2"


@pytest.mark.parametrize(
    ("flag_bits", "compression"),
    [
        pytest.param(1, None, id="encrypted"),
        pytest.param(None, 9, id="deflate64"),
    ],
)
def test_unreadable_zip_members_are_reported(
    tmp_path: Path, flag_bits: int | None, compression: int | None
) -> None:
    """Do not queue encrypted or unsupported-compression DICOM members."""
    archive = make_zip(tmp_path / "blocked.zip", {"blocked.dcm": b"data"})
    update_member_header(archive, flag_bits=flag_bits, compression=compression)

    listing = list_dicoms(tmp_path)

    assert listing.names == []
    assert listing.unreadable == [archive]


def test_each_zip_is_one_study(tmp_path: Path) -> None:
    """Record zip members beneath the archive and group them by zip."""
    make_zip(tmp_path / "batch.zip", {"series/a.dcm": b"a"})
    (tmp_path / "study").mkdir()
    recorded = source_path(tmp_path, "batch.zip/series/a.dcm")
    assert recorded == str(tmp_path.resolve() / "batch.zip" / "series" / "a.dcm")
    assert study_of(recorded) == str(tmp_path.resolve() / "batch.zip")
    loose = source_path(tmp_path, "study/b.dcm")
    assert study_of(loose) == str(tmp_path.resolve() / "study")


def test_unsafe_names_are_ignored_and_refused(tmp_path: Path) -> None:
    """Never list or read members or names that could escape the folder."""
    make_zip(
        tmp_path / "batch.zip",
        {"../evil.dcm": b"x", "/abs.dcm": b"x", "ok.dcm": b"ok"},
    )
    assert list_dicoms(tmp_path).names == ["batch.zip/ok.dcm"]
    with pytest.raises(ValueError, match="Invalid DICOM name"):
        read_dicom(tmp_path, "batch.zip/../evil.dcm")
    with pytest.raises(ValueError, match="Invalid zip member"):
        read_dicom(tmp_path, "batch.zip/notes.txt")
    with pytest.raises(ValueError, match="not in"):
        read_dicom(tmp_path, "batch.zip/missing.dcm")


def test_oversized_member_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check the declared size before decompressing a member."""
    make_zip(tmp_path / "batch.zip", {"big.dcm": b"0" * 100})
    monkeypatch.setenv("MAX_DICOM_BYTES", "10")
    with pytest.raises(ValueError, match="byte limit"):
        read_dicom(tmp_path, "batch.zip/big.dcm")


def test_corrupt_zip_reports_value_error(tmp_path: Path) -> None:
    """Treat zips that disappear or have corrupt members as readable errors."""
    archive = make_zip(tmp_path / "batch.zip", {"a.dcm": os.urandom(1000)})
    data = bytearray(archive.read_bytes())
    data[100:120] = bytes(20)  # Corrupt the compressed payload.
    archive.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="Could not read"):
        read_dicom(tmp_path, "batch.zip/a.dcm")
    archive.write_bytes(b"PK\x03\x04 truncated")
    with pytest.raises(ValueError, match="Not a readable zip"):
        read_dicom(tmp_path, "batch.zip/a.dcm")


def test_folder_named_like_a_zip_is_a_folder(tmp_path: Path) -> None:
    """Only real zip files are opened; a folder ending in .zip is read directly."""
    (tmp_path / "export.zip").mkdir()
    (tmp_path / "export.zip" / "a.dcm").write_bytes(b"a")
    assert list_dicoms(tmp_path).names == ["export.zip/a.dcm"]
    assert read_dicom(tmp_path, "export.zip/a.dcm") == b"a"


def test_file_signatures_fingerprint_loose_files_and_zip_members(
    tmp_path: Path,
) -> None:
    """Loose files use size and mtime; zip members use size and CRC-32."""
    (tmp_path / "loose.dcm").write_bytes(b"abc")
    archive = make_zip(tmp_path / "batch.zip", {"study/1.dcm": b"hello"})
    (tmp_path / "broken.zip").write_bytes(b"not a zip")

    signatures = file_signatures(
        tmp_path,
        [
            "loose.dcm",
            "gone.dcm",
            "batch.zip/study/1.dcm",
            "batch.zip/study/absent.dcm",
            "broken.zip/x.dcm",
        ],
    )

    stat = (tmp_path / "loose.dcm").stat()
    with zipfile.ZipFile(archive) as zipped:
        crc = zipped.getinfo("study/1.dcm").CRC
    assert signatures == {
        "loose.dcm": (3, stat.st_mtime_ns),
        "batch.zip/study/1.dcm": (5, crc),
    }
