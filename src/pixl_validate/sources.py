# Copyright (c) 2026 SAFEHR Data
"""
List and read DICOM files in a folder, including files inside zip archives.

A file inside a zip is named by the zip's relative path followed by the member
path, for example ``site/batch.zip/series/1.dcm``. Members are read into memory
on demand, so nothing is extracted and the folder can be read-only. Each zip is
treated as one study.
"""

import os
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path, PurePosixPath

from pydicom import Dataset, dcmread
from pydicom.errors import InvalidDicomError

DEFAULT_MAX_DICOM_BYTES = 2 * 1024**3

_ZIP_READ_ERRORS = (
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    NotImplementedError,
    RuntimeError,
)

_SUPPORTED_ZIP_COMPRESSION = {
    zipfile.ZIP_STORED,
    zipfile.ZIP_DEFLATED,
    zipfile.ZIP_BZIP2,
    zipfile.ZIP_LZMA,
    zipfile.ZIP_ZSTANDARD,
}


@dataclass(kw_only=True)
class DicomListing:
    """Relative DICOM names in a folder and the zips that held or failed them."""

    names: list[str] = field(default_factory=list)
    loose: bool = False
    archives: list[Path] = field(default_factory=list)
    unreadable: list[Path] = field(default_factory=list)


def _is_zip_name(name: str) -> bool:
    return name.lower().endswith(".zip")


def _safe_member(name: str) -> bool:
    """Accept relative .dcm member names that cannot escape the archive."""
    path = PurePosixPath(name)
    return (
        path.suffix.lower() == ".dcm"
        and not path.is_absolute()
        and ".." not in path.parts
        and "\\" not in name
        and "\x00" not in name
    )


def _open_zip(archive: Path) -> zipfile.ZipFile:
    """Open an archive, reporting corrupt or incomplete zips as ValueError."""
    try:
        return zipfile.ZipFile(archive)
    except zipfile.BadZipFile as exc:
        msg = f"Not a readable zip file: {archive}"
        raise ValueError(msg) from exc


def _zip_members(archive: Path) -> list[str]:
    with _open_zip(archive) as zipped:
        members = []
        for info in zipped.infolist():
            if info.is_dir() or not _safe_member(info.filename):
                continue
            if info.flag_bits & 0x1:
                msg = f"Encrypted DICOM member {info.filename} in {archive}"
                raise ValueError(msg)
            if info.compress_type not in _SUPPORTED_ZIP_COMPRESSION:
                msg = (
                    f"Unsupported compression for DICOM member "
                    f"{info.filename} in {archive}"
                )
                raise ValueError(msg)
            members.append(info.filename)
        return members


def list_dicoms(source: Path) -> DicomListing:
    """List loose .dcm files and .dcm members of every zip under a folder."""
    listing = DicomListing()
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source).as_posix()
        if path.suffix.lower() == ".dcm":
            listing.names.append(relative)
            listing.loose = True
        elif _is_zip_name(path.name):
            try:
                members = _zip_members(path)
            except OSError, ValueError:
                listing.unreadable.append(path)
            else:
                if members:
                    listing.archives.append(path)
                listing.names.extend(f"{relative}/{member}" for member in members)
    listing.names.sort()
    return listing


def _split_zip(source: Path, name: str) -> tuple[Path, str] | None:
    """Return the zip and member for a name inside a zip, else None."""
    parts = PurePosixPath(name).parts
    for index, part in enumerate(parts[:-1]):
        if _is_zip_name(part):
            archive = source.joinpath(*parts[: index + 1])
            if archive.is_file():
                return archive, "/".join(parts[index + 1 :])
    return None


def read_dicom(source: Path, name: str) -> bytes:
    """Read one DICOM file's bytes, decompressing only that zip member."""
    if ".." in PurePosixPath(name).parts:
        msg = f"Invalid DICOM name: {name!r}"
        raise ValueError(msg)
    located = _split_zip(source, name)
    if located is None:
        return (source / name).read_bytes()
    archive, member = located
    if not _safe_member(member):
        msg = f"Invalid zip member name: {member!r}"
        raise ValueError(msg)
    limit = _max_dicom_bytes()
    with _open_zip(archive) as zipped:
        try:
            info = zipped.getinfo(member)
        except KeyError as exc:
            msg = f"{member} is not in {archive}"
            raise ValueError(msg) from exc
        if info.file_size > limit:
            msg = f"{member} is larger than the {limit} byte limit."
            raise ValueError(msg)
        try:
            return zipped.read(info)
        except _ZIP_READ_ERRORS as exc:
            msg = f"Could not read {member} from {archive}: {exc}"
            raise ValueError(msg) from exc


def _max_dicom_bytes() -> int:
    return int(os.environ.get("MAX_DICOM_BYTES", DEFAULT_MAX_DICOM_BYTES))


def read_dicom_headers(
    source: Path, names: list[str]
) -> Iterator[tuple[str, Dataset | Exception]]:
    """
    Read the metadata of each named DICOM file without its pixel data.

    Each zip is opened once for all of its members, and members are streamed so
    only the header bytes are decompressed. Failures are yielded per name rather
    than raised. Results come grouped by archive, not in the input order.
    """

    def archive_of(name: str) -> Path | None:
        located = _split_zip(source, name)
        return None if located is None else located[0]

    located = sorted(
        ((archive_of(name), name) for name in names),
        key=lambda item: (item[0] is not None, str(item[0])),
    )
    for archive, group in groupby(located, key=lambda item: item[0]):
        group_names = [name for _, name in group]
        if archive is None:
            for name in group_names:
                yield name, _read_loose_header(source, name)
        else:
            yield from _read_zip_headers(source, archive, group_names)


def _read_loose_header(source: Path, name: str) -> Dataset | Exception:
    if ".." in PurePosixPath(name).parts:
        return ValueError(f"Invalid DICOM name: {name!r}")
    try:
        return dcmread(source / name, stop_before_pixels=True)
    except (InvalidDicomError, OSError, ValueError) as exc:
        return exc


def _read_zip_headers(
    source: Path, archive: Path, names: list[str]
) -> Iterator[tuple[str, Dataset | Exception]]:
    prefix = len(archive.relative_to(source).as_posix()) + 1
    try:
        zipped = _open_zip(archive)
    except (OSError, ValueError) as exc:
        for name in names:
            yield name, exc
        return
    limit = _max_dicom_bytes()
    with zipped:
        for name in names:
            yield name, _read_zip_header(zipped, archive, name[prefix:], limit)


def _read_zip_header(
    zipped: zipfile.ZipFile, archive: Path, member: str, limit: int
) -> Dataset | Exception:
    if ".." in PurePosixPath(member).parts or not _safe_member(member):
        return ValueError(f"Invalid zip member name: {member!r}")
    try:
        info = zipped.getinfo(member)
    except KeyError:
        return ValueError(f"{member} is not in {archive}")
    if info.file_size > limit:
        return ValueError(f"{member} is larger than the {limit} byte limit.")
    try:
        with zipped.open(info) as stream:
            return dcmread(stream, stop_before_pixels=True)
    except _ZIP_READ_ERRORS as exc:
        return ValueError(f"Could not read {member} from {archive}: {exc}")
    except (InvalidDicomError, OSError, ValueError) as exc:
        return exc


def file_signatures(source: Path, names: list[str]) -> dict[str, tuple[int, int]]:
    """
    Cheaply fingerprint each named DICOM file without reading its contents.

    Loose files give (size, mtime in ns); zip members give (size, CRC-32) from
    the archive's directory, so a rewritten zip only changes its edited members.
    Unreadable files are left out.
    """
    signatures = {}
    archives: dict[Path, list[str]] = {}
    for name in names:
        located = _split_zip(source, name)
        if located is not None:
            archives.setdefault(located[0], []).append(name)
            continue
        try:
            stat = (source / name).stat()
        except OSError:
            continue
        signatures[name] = (stat.st_size, stat.st_mtime_ns)
    for archive, members in archives.items():
        prefix = len(archive.relative_to(source).as_posix()) + 1
        try:
            with _open_zip(archive) as zipped:
                infos = {info.filename: info for info in zipped.infolist()}
        except OSError, ValueError:
            continue
        for name in members:
            info = infos.get(name[prefix:])
            if info is not None:
                signatures[name] = (info.file_size, info.CRC)
    return signatures


def source_path(source: Path, name: str) -> str:
    """Return the stable path recorded for a reviewed file, virtual inside zips."""
    located = _split_zip(source, name)
    if located is None:
        return str((source / name).resolve())
    archive, member = located
    return str(archive.resolve() / member)


def study_of(path: str) -> str:
    """Group a recorded path into its study: the enclosing zip, else its folder."""
    parts = Path(path).parts
    for index, part in enumerate(parts[:-1]):
        if _is_zip_name(part):
            return str(Path(*parts[: index + 1]))
    return str(Path(path).parent)
