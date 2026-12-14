# Copyright (c) 2026 SAFEHR Data
"""Verify that downloaded samples form canonical single-frame studies."""

import sys
from pathlib import Path

import pytest
from pydicom import data

from dicom.series import scan_dicom_series
from examples import download_samples


def test_download_samples_creates_multiple_instances_per_series(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write two genuine single-frame instances per series with matching numbers."""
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

    scan = scan_dicom_series(tmp_path / "examples" / "multiple-instances")
    assert not scan.warnings
    assert not scan.errors
    assert {Path(series.study_path).name for series in scan.series} == {
        "study-ultrasound",
        "study-nuclear-medicine",
    }
    assert len({series.study_uid for series in scan.series}) == len(scan.series)
    assert len({series.series_uid for series in scan.series}) == len(scan.series)
    for series in scan.series:
        assert len(series.instances) == 2  # noqa: PLR2004
        for instance in series.instances:
            assert instance.file_number == instance.instance_number
            assert instance.frame_count == 1
