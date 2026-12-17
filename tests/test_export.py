# Copyright (c) 2026 SAFEHR Data
"""Check that exporting adds each review to the export file exactly once."""

from pathlib import Path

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
    export_reviews(database, folder, "gae-1")

    # ADDED: new reviews added.
    for filename in second:
        save_review(
            database,
            filename=filename,
            dicom_data=b"content of dummy DICOM file",
            validator="Vali Dator",
            accepted=True,
        )
    assert export_reviews(database, folder, "gae-1") == expected, (
        "Wrong number of total or added reviews"
    )
    if export_reviews(database, folder, "gae-1") == (0, 0):
        assert not folder.exists(), "No export file should be written without reviews"
    else:
        assert (
            pq.read_table(folder / "reviews-gae-1.parquet").num_rows == expected[1]
        ), "Total number of reviews in the file does not match the reported number"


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
    export_reviews(database, folder, "gae-1")

    uuids = (
        pq.read_table(folder / "reviews-gae-1.parquet")
        .column("Review UUID")
        .to_pylist()
    )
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
    for deployment_id, filenames in deployments.items():
        database = tmp_path / f"{deployment_id}.sqlite3"
        for filename in filenames:
            save_review(
                database,
                filename=filename,
                dicom_data=b"content of dummy DICOM file",
                validator="Vali Dator",
                accepted=True,
            )
        export_reviews(database, folder, deployment_id)

    files = sorted(path.name for path in folder.glob("*"))
    expected_files = [
        f"reviews-{deployment_id}.parquet"
        for deployment_id, filenames in deployments.items()
        if filenames
    ]
    assert files == expected_files, (
        f"Expected one export file per deployment with reviews, got {files}"
    )

    records = pq.read_table(folder).to_pylist() if files else []
    saved = sorted((record["File"], record["Deployment"]) for record in records)
    expected = sorted(
        (filename, deployment_id)
        for deployment_id, filenames in deployments.items()
        for filename in filenames
    )
    assert saved == expected, (
        f"Expected reviews with their deployments {expected}, got {saved}"
    )


def test_export_needs_deployment_id(tmp_path: Path) -> None:
    """
    Check that exporting without a deployment ID stops with an error.

    Without an ID, every deployment would write to the same file and could
    overwrite the others' reviews.
    """
    folder = tmp_path / "export"
    with pytest.raises(ValueError, match="deployment ID"):
        export_reviews(tmp_path / "reviews.sqlite3", folder, "")
    assert not folder.exists(), "No export file should be written without an ID"
