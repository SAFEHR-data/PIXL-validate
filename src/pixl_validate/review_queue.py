# Copyright (c) 2026 SAFEHR Data
"""
The review queue for a use case, and recording decisions on it.

A series counts as decided only while its newest review for the use case was
made on the files the series has now (matching ``content_hash``). Reviewers
always get the next undecided series in study and series order; series that
cannot be decided are listed separately.
"""

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction

from pixl_validate.build_info import app_version
from pixl_validate.models import Instance, Review, ScanIssue, Series, UseCase, User
from pixl_validate.previews import read_instance
from pixl_validate.scanning import format_signature
from pixl_validate.sources import file_signatures, read_dicom


class DecisionRefusedError(Exception):
    """A decision could not be saved; the message says why."""


@dataclass
class QueueState:
    """Everything the review page shows about a use case's queue."""

    use_case: UseCase
    total: int = 0
    decided: int = 0
    next_series: Series | None = None
    latest_review: Review | None = None
    blocked: list[Series] = field(default_factory=list)
    errors: list[ScanIssue] = field(default_factory=list)
    rejected: dict[str, list[Series]] = field(default_factory=dict)


def present_series(use_case: UseCase) -> list[Series]:
    """Series of the use case's source that the last scan still found."""
    return list(
        Series.objects.filter(
            study__source=use_case.source,
            detected_missing_at__isnull=True,
            study__detected_missing_at__isnull=True,
        )
        .select_related("study")
        .order_by("study__path", "path")
    )


def latest_reviews(use_case: UseCase) -> dict[int, Review]:
    """Map each series id to its newest review for this use case."""
    reviews = (
        Review.objects.filter(use_case=use_case)
        .current()
        .select_related("reviewer", "series")
    )
    return {review.series_id: review for review in reviews}


def is_decided(series: Series, latest: Review | None) -> bool:
    """Count a decision only while it was made on the series' current files."""
    return latest is not None and latest.series_content_hash == series.content_hash


def queue_state(use_case: UseCase) -> QueueState:
    """Work out progress, the next series, blocked series and rejected studies."""
    state = QueueState(use_case=use_case)
    series = present_series(use_case)
    latest = latest_reviews(use_case)
    state.errors = list(
        use_case.source.issues.filter(severity=ScanIssue.Severity.ERROR)
    )
    state.total = len(series)
    by_study: dict[str, list[Series]] = defaultdict(list)
    for item in series:
        by_study[item.study.path].append(item)
        if is_decided(item, latest.get(item.pk)):
            state.decided += 1
        elif item.ordering_error:
            state.blocked.append(item)
        elif state.next_series is None and not state.errors:
            state.next_series = item
            state.latest_review = latest.get(item.pk)
    for study_path, members in by_study.items():
        decisions = [latest.get(item.pk) for item in members]
        if not all(
            is_decided(item, review)
            for item, review in zip(members, decisions, strict=True)
        ):
            continue
        rejected = [
            item
            for item, review in zip(members, decisions, strict=True)
            if review is not None and not review.accepted
        ]
        if rejected:
            state.rejected[study_path] = rejected
    return state


def record_decision(  # noqa: PLR0913 - every field the form submits.
    *,
    series: Series,
    use_case: UseCase,
    reviewer: User,
    accepted: bool,
    notes: str,
    seen_content_hash: str,
    seen_review_id: int | None,
) -> Review:
    """
    Save a decision, refusing it when the reviewer's view is out of date.

    Refused when the series is not decidable, someone else decided it after the
    reviewer opened it, a rescan changed it, or its first or last file no longer
    matches the scan.
    """
    with transaction.atomic():
        # Serialise saves on this series so two reviewers cannot both win.
        locked = Series.objects.select_for_update().get(pk=series.pk)
        _check_decidable(locked, use_case)
        latest = latest_reviews_for(locked, use_case)
        if latest is not None and latest.pk != seen_review_id:
            msg = (
                f"Not saved: {latest.reviewer} already reviewed this series "
                f"({'Valid' if latest.accepted else 'Invalid'})."
            )
            raise DecisionRefusedError(msg)
        if locked.content_hash != seen_content_hash:
            msg = "Not saved: this series was rescanned while you were reviewing it."
            raise DecisionRefusedError(msg)
        first = _check_files_unchanged(locked, use_case)
        data = read_dicom_bytes(first)
        dataset = read_instance(first, pixels=False)
        return Review.objects.create(
            series=locked,
            use_case=use_case,
            reviewer=reviewer,
            accepted=accepted,
            notes=notes.strip(),
            reviewed_copy=ContentFile(data, name=first.path.rsplit("/", 1)[-1]),
            reviewed_copy_sha256=hashlib.sha256(data).hexdigest(),
            series_content_hash=locked.content_hash,
            manufacturer=str(dataset.get("Manufacturer", "")),
            study_instance_uid=str(dataset.get("StudyInstanceUID", "")),
            modality=str(dataset.get("Modality", "")),
            series_number=str(dataset.get("SeriesNumber", "")),
            series_description=str(dataset.get("SeriesDescription", "")),
            app_version=app_version(),
        )


def latest_reviews_for(series: Series, use_case: UseCase) -> Review | None:
    """Return the newest review of one series for a use case."""
    return (
        Review.objects.filter(series=series, use_case=use_case)
        .select_related("reviewer")
        .order_by("-created_at", "-id")
        .first()
    )


def read_dicom_bytes(instance: Instance) -> bytes:
    """Read a stored instance's file bytes from its source folder."""
    return read_dicom(Path(instance.series.study.source.path), instance.path)


def _check_decidable(series: Series, use_case: UseCase) -> None:
    """Refuse decisions on series the queue would not offer."""
    if series.study.source_id != use_case.source_id:
        msg = "Not saved: this series does not belong to this use case's source."
        raise DecisionRefusedError(msg)
    if (
        series.detected_missing_at is not None
        or series.study.detected_missing_at is not None
    ):
        msg = "Not saved: this series is no longer in the source."
        raise DecisionRefusedError(msg)
    if series.ordering_error:
        msg = f"Not saved: {series.ordering_error}"
        raise DecisionRefusedError(msg)
    if use_case.source.issues.filter(severity=ScanIssue.Severity.ERROR).exists():
        msg = "Not saved: fix the source's scan errors and rescan it first."
        raise DecisionRefusedError(msg)


def _check_files_unchanged(series: Series, use_case: UseCase) -> Instance:
    """Refuse when the first or last file differs from the scan; return the first."""
    ends = list(series.instances.select_related("series__study__source"))
    current = file_signatures(
        Path(use_case.source.path), [instance.path for instance in ends]
    )
    for instance in ends:
        if format_signature(current.get(instance.path)) != instance.signature:
            msg = (
                "Not saved: files in this series changed since the last scan. "
                "Rescan the source, then review it again."
            )
            raise DecisionRefusedError(msg)
    return next(instance for instance in ends if instance.is_first)
