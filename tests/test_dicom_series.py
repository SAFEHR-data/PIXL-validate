# Copyright (c) 2026 SAFEHR Data
"""Discover and preview DICOM series from canonical folders and ZIPs."""

import zipfile
from pathlib import Path

import numpy as np
import pytest
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian, MRImageStorage

from dicom.series import render_dicom_series, scan_dicom_series


def make_dataset(  # noqa: PLR0913
    *,
    study_uid: str = "1.2.3",
    series_uid: str = "1.2.3.4",
    instance: int = 1,
    pixel: int = 7,
    frames: tuple[int, ...] = (7,),
    position: float | None = None,
) -> Dataset:
    """Create a small single-slice DICOM suitable for folder and preview tests."""
    dataset = Dataset()
    dataset.file_meta = FileMetaDataset()
    dataset.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    dataset.file_meta.MediaStorageSOPClassUID = MRImageStorage
    sop_instance_uid = f"{study_uid}.{series_uid}.{instance}"
    dataset.file_meta.MediaStorageSOPInstanceUID = UID(sop_instance_uid)
    dataset.SOPClassUID = MRImageStorage
    dataset.SOPInstanceUID = sop_instance_uid
    dataset.StudyInstanceUID = study_uid
    dataset.SeriesInstanceUID = series_uid
    dataset.StudyDescription = f"Study {study_uid}"
    dataset.SeriesDescription = f"Series {series_uid}"
    dataset.SeriesNumber = 1
    dataset.InstanceNumber = instance
    dataset.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    dataset.ImagePositionPatient = [0, 0, instance if position is None else position]
    dataset.Rows = 1
    dataset.Columns = 1
    dataset.SamplesPerPixel = 1
    dataset.PhotometricInterpretation = "MONOCHROME2"
    dataset.BitsAllocated = 8
    dataset.BitsStored = 8
    dataset.HighBit = 7
    dataset.PixelRepresentation = 0
    if len(frames) > 1:
        dataset.NumberOfFrames = len(frames)
    dataset.PixelData = bytes(frames if len(frames) > 1 else (pixel,))
    return dataset


def write_dataset(path: Path, dataset: Dataset) -> None:
    """Write a DICOM instance and create its parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    dataset.save_as(path, enforce_file_format=True)


def test_scan_groups_multiple_studies_and_orders_series(tmp_path: Path) -> None:
    """Group by UIDs, allow multiple studies, and order by spatial position."""
    write_dataset(
        tmp_path / "study-a" / "series-one" / "MR002.dcm",
        make_dataset(instance=2, pixel=22, position=2),
    )
    write_dataset(
        tmp_path / "study-a" / "series-one" / "MR001.dcm",
        make_dataset(instance=1, pixel=11, position=1),
    )
    write_dataset(
        tmp_path / "study-b" / "series-two" / "CT001.dcm",
        make_dataset(study_uid="1.2.9", series_uid="1.2.9.4"),
    )

    scan = scan_dicom_series(tmp_path)

    assert {item.series_uid for item in scan.series} == {"1.2.3.4", "1.2.9.4"}
    first_series = next(item for item in scan.series if item.series_uid == "1.2.3.4")
    assert [item.name for item in first_series.instances] == [
        "study-a/series-one/MR001.dcm",
        "study-a/series-one/MR002.dcm",
    ]
    assert not scan.warnings
    assert not scan.errors


def test_series_review_key_changes_when_instances_are_added(tmp_path: Path) -> None:
    """Re-review a series when its set of DICOM instances changes."""
    write_dataset(
        tmp_path / "study" / "series" / "MR001.dcm",
        make_dataset(instance=1),
    )
    initial_key = scan_dicom_series(tmp_path).series[0].key
    write_dataset(
        tmp_path / "study" / "series" / "MR002.dcm",
        make_dataset(instance=2),
    )

    updated_key = scan_dicom_series(tmp_path).series[0].key

    assert updated_key != initial_key


def test_review_key_is_stable_when_source_root_changes(tmp_path: Path) -> None:
    """Keep decisions tied to the same physical series under either source root."""
    write_dataset(
        tmp_path / "study" / "series" / "MR001.dcm",
        make_dataset(instance=1),
    )

    root_key = scan_dicom_series(tmp_path).series[0].key
    study_key = scan_dicom_series(tmp_path / "study").series[0].key

    assert study_key == root_key


def test_preview_shows_first_and_last_series_instances(tmp_path: Path) -> None:
    """Render endpoint pixels from the first and last ordered instances."""
    write_dataset(
        tmp_path / "study" / "series" / "MR002.dcm",
        make_dataset(instance=2, pixel=22),
    )
    write_dataset(
        tmp_path / "study" / "series" / "MR001.dcm",
        make_dataset(instance=1, pixel=11),
    )
    series = scan_dicom_series(tmp_path).series[0]

    display = render_dicom_series(tmp_path, series)

    assert [image.dataset.InstanceNumber for image in display.decoded_images] == [1, 2]
    np.testing.assert_array_equal(
        display.images[0].axes[0].images[0].get_array(), [[11]]
    )
    np.testing.assert_array_equal(
        display.images[1].axes[0].images[0].get_array(), [[22]]
    )
    assert len(display.metadata) == 1
    assert display.metadata[0]["(0008,103E)"]["Value"] == "Series 1.2.3.4"


def test_noncanonical_files_and_multiframe_are_reported(tmp_path: Path) -> None:
    """Report filename, frame-count, and hierarchy deviations without dropping data."""
    write_dataset(
        tmp_path / "series" / "scan.dcm",
        make_dataset(instance=4, frames=(3, 4)),
    )
    write_dataset(
        tmp_path / "series" / "MR003.dcm",
        make_dataset(instance=5, pixel=5),
    )
    scan = scan_dicom_series(tmp_path)

    assert len(scan.series) == 1
    assert any(
        "expected [patient/]study/series" in warning for warning in scan.warnings
    )
    assert any(
        "filename must contain an instance number" in warning
        for warning in scan.warnings
    )
    assert any(
        "does not match InstanceNumber 5" in warning for warning in scan.warnings
    )
    assert any("found 2 frames" in warning for warning in scan.warnings)


def test_series_uid_groups_instances_even_across_folder_names(tmp_path: Path) -> None:
    """Group by DICOM identity and report a series split across directories."""
    for folder, instance in (("named-a", 1), ("named-b", 2)):
        write_dataset(
            tmp_path / "study" / folder / f"MR{instance:03}.dcm",
            make_dataset(instance=instance),
        )

    scan = scan_dicom_series(tmp_path)

    assert len(scan.series) == 1
    assert [item.instance_number for item in scan.series[0].instances] == [1, 2]
    assert any(
        "appears in multiple series directories" in warning for warning in scan.warnings
    )


def test_zip_members_include_study_series_hierarchy(tmp_path: Path) -> None:
    """Read multiple canonical study hierarchies from inside one archive."""
    file_path = tmp_path / "source" / "study" / "series" / "MR001.dcm"
    write_dataset(file_path, make_dataset())
    second_path = tmp_path / "second.dcm"
    write_dataset(
        second_path,
        make_dataset(study_uid="1.2.9", series_uid="1.2.9.4"),
    )
    archive_path = tmp_path / "source" / "export.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.write(file_path, "patient/study/series/MR001.dcm")
        archive.write(second_path, "patient-b/study-b/series-b/CT001.dcm")
    file_path.unlink()

    scan = scan_dicom_series(tmp_path / "source")

    assert {item.series_uid for item in scan.series} == {"1.2.3.4", "1.2.9.4"}
    assert not scan.warnings


@pytest.mark.parametrize("filename", ["image.dcm", "image-abc.dcm"])
def test_missing_numeric_filename_part_is_reported(
    tmp_path: Path, filename: str
) -> None:
    """Require the instance filename to contain a numeric suffix."""
    write_dataset(
        tmp_path / "study" / "series" / filename,
        make_dataset(instance=1),
    )

    scan = scan_dicom_series(tmp_path)

    assert any(
        "filename must contain an instance number" in warning
        for warning in scan.warnings
    )
