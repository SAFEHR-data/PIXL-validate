# Copyright (c) 2026 SAFEHR Data
"""Save uploaded DICOM folders as stable, separate review batches."""

import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath


def save_uploads(root: Path, files: list[tuple[str, bytes]]) -> Path:
    """Preserve relative paths and reuse an identical batch on subsequent uploads."""
    if not files:
        msg = "Select a folder containing .dcm files."
        raise ValueError(msg)
    names = set()
    for name, _ in files:
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or PureWindowsPath(name).drive
            or ".." in path.parts
            or "\\" in name
            or path.suffix.lower() != ".dcm"
            or name != path.as_posix()
            or "\x00" in name
            or name in names
        ):
            msg = f"Invalid or duplicate upload filename: {name!r}"
            raise ValueError(msg)
        names.add(name)
    manifest = [
        (name, hashlib.sha256(content).hexdigest()) for name, content in sorted(files)
    ]
    batch_id = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()
    root = root.resolve()
    directory = root / batch_id
    # Check every destination before writing any uploaded files.
    for name, _ in files:
        if not (directory / name).resolve().is_relative_to(root):
            msg = "Upload destination is outside the upload directory."
            raise ValueError(msg)
    for name, content in files:
        destination = directory / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            destination.write_bytes(content)
        elif destination.read_bytes() != content:
            msg = f"Stored upload differs from the selected file: {name}"
            raise ValueError(msg)
    return directory
