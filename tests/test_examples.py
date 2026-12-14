# Copyright (c) 2026 SAFEHR Data
"""Verify that downloaded samples form canonical single-frame studies."""

import sys
from pathlib import Path

import pytest
from pydicom import data

from dicom.series import scan_dicom_series
from examples import download_samples


def test_download_samples_creates_separate_numbered_studies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write each sample below a study and series folder with a matching number."""
    names = (
        "CT_small.dcm",
        "MR_small.dcm",
        "MR_small_jpeg_ls_lossless.dcm",
    )
    sample_paths = {
        name: data.get_testdata_file(name, download=False) for name in names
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
        ["download_samples", "--output", str(tmp_path), "--samples", *names],
    )

    download_samples.main()

    scan = scan_dicom_series(tmp_path / "examples")
    assert not scan.warnings
    assert not scan.errors
    assert {Path(series.study_path).name for series in scan.series} == {
        "study-ct-small",
        "study-mr-small",
        "study-mr-small-jpeg-ls-lossless",
    }
    assert len({series.study_uid for series in scan.series}) == len(scan.series)
    assert len({series.series_uid for series in scan.series}) == len(scan.series)
    for series in scan.series:
        assert len(series.instances) == 1
        instance = series.instances[0]
        assert instance.file_number == 1
        assert instance.instance_number == 1
        assert instance.frame_count == 1
