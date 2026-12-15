# Copyright (c) 2026 SAFEHR Data
"""Verify that downloaded samples form canonical single-frame studies."""

import sys
from collections import defaultdict
from pathlib import Path

import pytest
from pydicom import data

from dicom.series import render_dicom_series, scan_dicom_series
from examples import download_samples


def test_download_samples_creates_multi_series_studies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Create three studies, each with two series of single-frame instances."""
    series_names = ("ultrasound", "nuclear-medicine")
    sample_names = tuple(
        name
        for series_name in series_names
        for name in download_samples.SAMPLES[series_name]
    )
    sample_paths = {
        name: data.get_testdata_file(name, download=False) for name in sample_names
    }
    assert all(isinstance(path, str) for path in sample_paths.values())

    def get_cached_sample(name: str, *, download: bool) -> str:
        assert download
        path = sample_paths[name]
        assert isinstance(path, str)
        return path

    monkeypatch.setattr(download_samples.data, "get_testdata_file", get_cached_sample)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "download_samples",
            "--output",
            str(tmp_path),
            "--samples",
            *series_names,
        ],
    )

    download_samples.main()

    root = tmp_path / "examples" / "patient-studies"
    scan = scan_dicom_series(root)
    assert not scan.warnings
    assert not scan.errors
    studies = defaultdict(list)
    for series in scan.series:
        studies[series.study_path].append(series)
    assert {Path(study).relative_to(root).as_posix() for study in studies} == {
        "patient_001/study_001",
        "patient_002/study_001",
        "patient_003/study_001",
    }
    assert len({series.study_uid for series in scan.series}) == len(studies)
    assert len({series.series_uid for series in scan.series}) == len(scan.series)
    sop_uids = set()
    for series_items in studies.values():
        assert {Path(item.series_path).name for item in series_items} == {
            "ultrasound",
            "nuclear_medicine",
        }
        assert len({series.study_uid for series in series_items}) == 1
    for series in scan.series:
        assert len(series.instances) == 2  # noqa: PLR2004
        for instance in series.instances:
            assert Path(instance.name).name.startswith("image")
            assert instance.file_number == instance.instance_number
            assert instance.frame_count == 1
            sop_uids.add(str(instance.dataset.SOPInstanceUID))
        assert len(render_dicom_series(root, series).decoded_images) == 2  # noqa: PLR2004
    assert len(sop_uids) == sum(len(series.instances) for series in scan.series)


def test_download_samples_rejects_a_single_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A filtered download cannot produce studies with only one series."""
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_samples", "--output", str(tmp_path), "--samples", "ultrasound"],
    )
    with pytest.raises(SystemExit) as exc:
        download_samples.main()
    assert exc.value.code != 0
    assert not list(tmp_path.iterdir())
