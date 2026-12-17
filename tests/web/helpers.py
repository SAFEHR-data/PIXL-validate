# Copyright (c) 2026 SAFEHR Data
"""Helpers shared by the web tests: writing DICOM folders, scanning, deciding."""

import html
import zipfile
from pathlib import Path

from django.test import Client
from django.urls import reverse

from pixl_validate.models import Series, Source, UseCase
from pixl_validate.scanning import claim_source, scan_source
from tests.test_dicom_series import make_dataset, write_dataset

HTMX = {"HX-Request": "true"}


def write_series(
    folder: Path, count: int, study_uid: str = "1.2.3", series_uid: str = "1.2.3.4"
) -> None:
    """Write `count` numbered instances of one series into a folder."""
    for number in range(1, count + 1):
        write_dataset(
            folder / f"MR{number:03}.dcm",
            make_dataset(study_uid=study_uid, series_uid=series_uid, instance=number),
        )


def zip_folder(folder: Path, archive: Path) -> None:
    """Zip a folder's DICOM files, keeping paths relative to the folder."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w") as zipped:
        for path in sorted(folder.rglob("*.dcm")):
            zipped.write(path, path.relative_to(folder).as_posix())


def source_for(folder: Path) -> Source:
    """Create a source for a folder, as discovery would."""
    return Source.objects.create(path=str(folder.resolve()), label=folder.name)


def scan(folder: Path) -> Source:
    """Discover-free helper: create a source for a folder and scan it inline."""
    source = Source.objects.filter(path=str(folder.resolve())).first()
    source = source or source_for(folder)
    scan_source(claim_source(source, queued=False))
    source.refresh_from_db()
    return source


def review_url(use_case: UseCase) -> str:
    """Return the review page URL for a use case's source."""
    return reverse("review", args=[use_case.source_id])


def decide(  # noqa: PLR0913 - mirrors the form's fields.
    client: Client,
    use_case: UseCase,
    series: Series,
    decision: str = "valid",
    *,
    seen_review_id: int | None = None,
    content_hash: str | None = None,
    htmx: bool = True,
) -> str:
    """Post a decision as the review form does and return the response body."""
    response = client.post(
        reverse("decide", args=[use_case.source_id, series.pk]),
        {
            "decision": decision,
            "notes": " looked fine ",
            "content_hash": series.content_hash
            if content_hash is None
            else content_hash,
            "seen_review_id": "" if seen_review_id is None else seen_review_id,
        },
        follow=not htmx,
        headers=HTMX if htmx else None,
    )
    return html.unescape(response.content.decode())


def series(uid: str) -> Series:
    """Look a series up by its SeriesInstanceUID."""
    return Series.objects.get(series_uid=uid)
