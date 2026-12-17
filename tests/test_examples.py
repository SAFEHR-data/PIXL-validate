# Copyright (c) 2026 SAFEHR Data
"""Verify that downloaded samples form canonical single-frame studies."""

import sys
from collections import defaultdict
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from pydicom import data, dcmread

from dicom.extract_data import build_series_preview
from dicom.series import scan_dicom_series
from examples import download_samples
from pixl_validate.sources import read_dicom


def test_download_samples_creates_multi_series_studies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Create 10 studies with 60 series and 250 single-frame files."""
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

    root = tmp_path / "examples" / "patient-studies-250"
    scan = scan_dicom_series(root)
    assert not scan.warnings
    assert not scan.errors
    studies = defaultdict(list)
    for series in scan.series:
        studies[series.study_path].append(series)
    patient_studies = defaultdict(set)
    for study in studies:
        patient, study_name = Path(study).relative_to(root).parts
        patient_studies[patient].add(study_name)
    assert {patient: len(items) for patient, items in patient_studies.items()} == {
        "patient_001": 4,
        "patient_002": 3,
        "patient_003": 3,
    }
    assert len(scan.series) == 60  # noqa: PLR2004
    assert sum(len(series.instances) for series in scan.series) == 250  # noqa: PLR2004
    assert len({series.study_uid for series in scan.series}) == len(studies)
    assert len({series.series_uid for series in scan.series}) == len(scan.series)
    sop_uids = set()
    for series_items in studies.values():
        assert len(series_items) == 6  # noqa: PLR2004
        assert sorted(len(item.instances) for item in series_items) == [
            4,
            4,
            4,
            4,
            4,
            5,
        ]
        assert len({series.study_uid for series in series_items}) == 1
    for series in scan.series:
        for instance in series.instances:
            assert Path(instance.name).name.startswith("image")
            assert instance.file_number == instance.instance_number
            assert instance.frame_count == 1
            sop_uids.add(str(instance.dataset.SOPInstanceUID))
    assert len(sop_uids) == sum(len(series.instances) for series in scan.series)
    for modality in ("ultrasound", "nuclear_medicine"):
        series = next(item for item in scan.series if modality in item.series_path)
        first, last = (
            build_series_preview(
                [dcmread(BytesIO(read_dicom(root, instance.name)))], order_key=None
            ).first_image
            for instance in (series.instances[0], series.instances[-1])
        )
        assert first is not None
        assert last is not None
        assert not np.array_equal(first.pixels, last.pixels)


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
