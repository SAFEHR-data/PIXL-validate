# Copyright (c) 2026 SAFEHR Data
"""Check that exporting adds each review to the export file exactly once."""

from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pyarrow.parquet as pq
import pytest

from pixl_validate.export import export_reviews
from pixl_validate.reviews import save_review


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        pytest.param([], [], (0, 0), id="0 present, 0 added"),
        pytest.param([], ["a.dcm"], (1, 1), id="0 present, 1 added"),
        pytest.param(["a.dcm", "b.dcm"], [], (0, 2), id="2 present, 0 added"),
        pytest.param(["a.dcm"], ["b.dcm", "c.dcm"], (2, 3), id="1 present, 2 added"),
    ],
)
def test_second_export_adds_only_new_reviews(
    tmp_path: Path, first: list[str], second: list[str], expected: tuple[int, int]
) -> None:
    """
    Check the second export returns (number of reviews added, total number of reviews).

    Reviews are saved and exported, then new ones (e.g. 2) are saved and
    exported again. Only the new ones should be added.
    """
    database, folder = tmp_path / "reviews.sqlite3", tmp_path / "export"

    # PRESENT: reviews saved and exported before adding new ones.
    for filename in first:
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )
    export_reviews(database, folder)

    # ADDED: new reviews added.
    for filename in second:
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )
    assert export_reviews(database, folder) == expected, (
        "Wrong number of total or added reviews"
    )
    if export_reviews(database, folder) == (0, 0):
        assert not folder.exists(), "No export file should be written without reviews"
    else:
        assert pq.read_table(folder).num_rows == expected[1], (
            "Total number of reviews in the file does not match the reported number"
        )


def test_unique_uuids(tmp_path: Path) -> None:
    """
    Check that two reviews saved in one deployment get different UUIDs.

    The export uses the UUID to tell reviews apart. If two reviews shared one,
    the second would be taken as already exported and left out.
    """
    database, folder = tmp_path / "reviews.sqlite3", tmp_path / "export"
    filenames = ["a.dcm", "b.dcm"]
    for filename in filenames:
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )
    export_reviews(database, folder)

    uuids = pq.read_table(folder).column("Review UUID").to_pylist()
    assert len(set(uuids)) == len(filenames), (
        f"Expected {len(filenames)} different review UUIDs, got {uuids}"
    )


@pytest.mark.parametrize(
    "deployments",
    [
        pytest.param(
            {"gae-1": ["a.dcm"], "gae-2": ["b.dcm", "c.dcm"]}, id="both have reviews"
        ),
        pytest.param({"gae-1": [], "gae-2": ["b.dcm"]}, id="first has no reviews"),
        pytest.param({"gae-1": [], "gae-2": []}, id="both have no reviews"),
    ],
)
def test_two_deployments_export_to_one_folder(
    tmp_path: Path, deployments: dict[str, list[str]]
) -> None:
    """
    Check that deployments sharing a folder write separate files.

    Each deployment has its own database but may export to a shared folder.
    Separate files mean they can never overwrite each other's reviews.
    A deployment without reviews writes no file.
    Reading the folder must still give every review once, with the
    deployment it came from.
    """
    folder = tmp_path / "export"
    for deployment, filenames in deployments.items():
        database = tmp_path / f"{deployment}.sqlite3"
        for filename in filenames:
            save_review(
                database,
                filename=filename,
                dicom_data=b"content of dummy DICOM file",
                validator="Vali Dator",
                accepted=True,
            )
        export_reviews(database, folder)

    files = sorted(folder.glob("*"))
    saved = sorted(
        sorted(pq.read_table(file).column("File").to_pylist()) for file in files
    )
    expected = sorted(filenames for filenames in deployments.values() if filenames)
    assert saved == expected, (
        f"Expected one export file per deployment with reviews {expected}, got {saved}"
    )

    records = pq.read_table(folder).to_pylist() if files else []
    named = sorted({f"reviews-{record['Deployment']}.parquet" for record in records})
    assert named == [file.name for file in files], (
        f"Expected each review to name the deployment in its file name, got {named}"
    )


def stop_while_writing(path: Path, data: bytes) -> None:
    """Write half the file, then stop."""
    with path.open("wb") as file:
        file.write(data[: len(data) // 2])
    msg = "server stopped while writing temporary file"
    raise OSError(msg)


def stop_before_renaming(_path: Path, _target: Path) -> None:
    """Stop once the temporary file is complete."""
    msg = "server stopped after writing temporary file"
    raise OSError(msg)


@pytest.mark.parametrize(
    ("method", "stop"),
    [
        pytest.param("write_bytes", stop_while_writing, id="while writing"),
        pytest.param("replace", stop_before_renaming, id="after writing"),
    ],
)
def test_failed_export_keeps_folder_readable(
    tmp_path: Path, method: str, stop: Callable[..., None]
) -> None:
    """
    Check that a failed export does not affect reviews exported earlier.

    If the server stops during an export, a temporary file is left in the
    shared folder. It may be half-written, or complete but not yet renamed.
    Reading the folder must ignore it and give only the earlier reviews.
    """
    database, folder = tmp_path / "reviews.sqlite3", tmp_path / "export"

    # Review a
    save_review(
        database,
        filename="a.dcm",
        dicom_data=b"content of dummy DICOM file",
        validator="Vali Dator",
        accepted=True,
    )
    export_a = export_reviews(database, folder)
    assert export_a == (1, 1), "Review a should be exported before the failure"

    # Review b (export fails)
    save_review(
        database,
        filename="b.dcm",
        dicom_data=b"content of dummy DICOM file",
        validator="Vali Dator",
        accepted=True,
    )

    with (
        patch.object(Path, method, stop),
        pytest.raises(OSError, match="server stopped"),
    ):
        export_reviews(database, folder)

    assert pq.read_table(folder).num_rows == 1, "Only 1 review (a) is expected"
