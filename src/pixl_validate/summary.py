# Copyright (c) 2026 SAFEHR Data
"""
Build the audit Summary.

Covers each series' current status, the decision log export, and purging one use
case's reviews.
"""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import QuerySet

from pixl_validate.models import Purge, Review, Series, UseCase, User
from pixl_validate.review_queue import (
    is_decided,
    latest_reviews,
    present_series,
    queue_state,
)


class Status(StrEnum):
    """Where a series stands for a use case."""

    VALID = "valid"
    INVALID = "invalid"
    STALE = "stale"
    UNDECIDED = "undecided"

    @property
    def label(self) -> str:
        """Human-readable status."""
        return {
            Status.VALID: "Valid",
            Status.INVALID: "Invalid",
            Status.STALE: "Changed since review",
            Status.UNDECIDED: "Not reviewed",
        }[self]


@dataclass
class SeriesRow:
    """One series' current status for a use case."""

    series: Series
    status: Status
    review: Review | None


@dataclass
class UseCaseSummary:
    """A use case's counts, rejected studies and series rows."""

    use_case: UseCase
    counts: Counter = field(default_factory=Counter)
    rejected: dict[str, list[Series]] = field(default_factory=dict)
    rows: list[SeriesRow] = field(default_factory=list)

    @property
    def percent_valid(self) -> str:
        """Share of decided series (Valid or Invalid) that are Valid, or '—'."""
        decided = self.counts[Status.VALID] + self.counts[Status.INVALID]
        return f"{self.counts[Status.VALID] / decided:.1%}" if decided else "—"


def series_status(series: Series, review: Review | None) -> Status:
    """Classify a series from its newest review."""
    if review is None:
        return Status.UNDECIDED
    if not is_decided(series, review):
        return Status.STALE
    return Status.VALID if review.accepted else Status.INVALID


def summarise(
    use_case: UseCase, *, status: str = "", reviewer: str = ""
) -> UseCaseSummary:
    """Count every present series' status; list the rows matching the filters."""
    summary = UseCaseSummary(use_case=use_case, rejected=queue_state(use_case).rejected)
    latest = latest_reviews(use_case)
    for series in present_series(use_case):
        review = latest.get(series.pk)
        row = SeriesRow(series, series_status(series, review), review)
        summary.counts[row.status] += 1
        if status and row.status != status:
            continue
        if reviewer and (review is None or review.reviewer.username != reviewer):
            continue
        summary.rows.append(row)
    return summary


EXPORT_COLUMNS = (
    "review_id",
    "reviewed_at",
    "reviewer",
    "use_case",
    "source",
    "study_path",
    "study_instance_uid",
    "series_path",
    "series_instance_uid",
    "series_number",
    "series_description",
    "modality",
    "manufacturer",
    "decision",
    "notes",
    "current",
    "series_content_hash",
    "reviewed_copy",
    "reviewed_copy_sha256",
    "app_version",
)


def export_rows(use_case: UseCase | None = None) -> Iterator[dict[str, object]]:
    """
    Yield every review in the log, oldest first, for one use case or all.

    ``current`` is True only for each series' newest review when it still counts
    (it was made on the series' current files).
    """
    use_cases = [use_case] if use_case else list(UseCase.objects.all())
    current = {
        review.pk
        for item in use_cases
        for review in latest_reviews(item).values()
        if is_decided(review.series, review)
    }
    reviews = (
        Review.objects.filter(use_case__in=use_cases)
        .select_related("reviewer", "use_case", "series__study__source")
        .order_by("created_at", "id")
    )
    for review in reviews.iterator(chunk_size=2000):
        series = review.series
        yield {
            "review_id": review.pk,
            "reviewed_at": review.created_at.isoformat(),
            "reviewer": review.reviewer.username,
            "use_case": review.use_case.name,
            "source": series.study.source.path,
            "study_path": series.study.path,
            "study_instance_uid": review.study_instance_uid,
            "series_path": series.path,
            "series_instance_uid": series.series_uid,
            "series_number": review.series_number,
            "series_description": review.series_description,
            "modality": review.modality,
            "manufacturer": review.manufacturer,
            "decision": "Valid" if review.accepted else "Invalid",
            "notes": review.notes,
            "current": review.pk in current,
            "series_content_hash": review.series_content_hash,
            "reviewed_copy": review.reviewed_copy.name,
            "reviewed_copy_sha256": review.reviewed_copy_sha256,
            "app_version": review.app_version,
        }


class PurgeRefusedError(Exception):
    """A purge was not carried out; the message says why."""


def purge_use_case(use_case: UseCase, user: User, confirmation: str) -> Purge:
    """
    Delete a use case, its reviews and their stored copies; record the purge.

    Staff only, and the use case's name must be typed exactly to confirm. Files
    are removed only after the database transaction commits.
    """
    if not user.is_staff:
        msg = "Only staff can delete reviews."
        raise PermissionDenied(msg)
    if confirmation.strip() != use_case.name:
        msg = f"Type the use case name “{use_case.name}” exactly to confirm."
        raise PurgeRefusedError(msg)
    source = use_case.source
    with transaction.atomic():
        # A plain QuerySet, not ReviewQuerySet: the one path past append-only guards.
        reviews = QuerySet(model=Review).filter(use_case=use_case)
        files = list(reviews.values_list("reviewed_copy", flat=True))
        purge = Purge.objects.create(
            purged_by=user,
            use_case_name=use_case.name,
            source_label=source.label,
            source_path=source.path,
            review_count=len(files),
        )
        reviews.delete()
        UseCase.objects.filter(pk=use_case.pk).delete()
        transaction.on_commit(lambda: _delete_copies(files))
    return purge


def _delete_copies(names: list[str]) -> None:
    """Remove stored review copies from disk."""
    for name in names:
        default_storage.delete(name)
