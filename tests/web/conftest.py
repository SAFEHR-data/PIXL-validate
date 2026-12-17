# Copyright (c) 2026 SAFEHR Data
"""Shared fixtures for the Django web layer."""

from collections.abc import Callable
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from pytest_django.fixtures import Settings

from pixl_validate.models import Instance, Review, Series, Source, Study, UseCase, User

PASSWORD = "correct horse 42"  # noqa: S105


@pytest.fixture(autouse=True)
def media_root(settings: Settings, tmp_path: Path) -> Path:
    """Write uploaded files to a temporary directory and mount no DICOM sources."""
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.DICOM_MOUNTS = []
    settings.EXAMPLES_DIR = tmp_path / "no-examples"
    return settings.MEDIA_ROOT


@pytest.fixture
def reviewer(db: None) -> User:  # noqa: ARG001
    """Create a reviewer account."""
    return User.objects.create_user("alice", "alice@example.org", PASSWORD)


@pytest.fixture
def admin_user(db: None) -> User:  # noqa: ARG001
    """Create an administrator account."""
    return User.objects.create_superuser("root", "root@example.org", PASSWORD)


@pytest.fixture
def series(db: None) -> Series:  # noqa: ARG001
    """Create one scanned series with its first and last instances."""
    source = Source.objects.create(path="/data/ftps/extract", label="extract")
    study = Study.objects.create(source=source, path="study.zip", study_uid="1.2.3")
    series = Series.objects.create(
        study=study,
        series_uid="1.2.3.4",
        path="study.zip/series",
        series_number="2",
        series_description="AX T1",
        modality="MR",
        instance_count=3,
        content_hash="a" * 64,
    )
    Instance.objects.create(
        series=series, path="study.zip/series/0001.dcm", is_first=True
    )
    Instance.objects.create(
        series=series, path="study.zip/series/0003.dcm", is_last=True
    )
    return series


@pytest.fixture
def use_case(series: Series) -> UseCase:
    """Create a use case for the series' source."""
    return UseCase.objects.create(source=series.study.source, name="Stroke audit")


@pytest.fixture
def make_review(series: Series, use_case: UseCase, reviewer: User) -> Callable:
    """Create reviews of the fixture series."""

    def make(*, accepted: bool = True, **fields: object) -> Review:
        values = {
            "series": series,
            "use_case": use_case,
            "reviewer": reviewer,
            "accepted": accepted,
            "reviewed_copy": ContentFile(b"DICM", name="0001.dcm"),
            "reviewed_copy_sha256": "b" * 64,
            "series_content_hash": series.content_hash,
        }
        return Review.objects.create(**(values | fields))

    return make
