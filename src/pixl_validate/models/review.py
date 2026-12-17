# Copyright (c) 2026 SAFEHR Data
"""
What people decided: use cases and an append-only log of series reviews.

The current decision for a (series, use case) pair is its newest review.
"""

from typing import Any, ClassVar, Self

from django.conf import settings
from django.db import models
from django.utils import timezone

from pixl_validate.models.ingest import Series, Source


class AppendOnlyError(Exception):
    """Raised when code tries to change or delete a recorded review."""


class UseCase(models.Model):
    """Why a source is being reviewed; one per source."""

    source = models.OneToOneField(
        Source, on_delete=models.PROTECT, related_name="use_case"
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        """Sort use cases by name."""

        ordering = ("name",)

    def __str__(self) -> str:
        """Show the name."""
        return self.name


class ReviewQuerySet(models.QuerySet):
    """Reviews are never updated or deleted in bulk."""

    def update(self, **kwargs: Any) -> int:  # noqa: ANN401, ARG002
        """Refuse bulk updates."""
        msg = "Reviews are append-only."
        raise AppendOnlyError(msg)

    def delete(self) -> tuple[int, dict[str, int]]:
        """Refuse bulk deletes."""
        msg = "Reviews are append-only."
        raise AppendOnlyError(msg)

    def current(self) -> Self:
        """Keep only the newest review of each (series, use case) pair."""
        return self.order_by("series_id", "use_case_id", "-created_at", "-id").distinct(
            "series_id", "use_case_id"
        )


class Review(models.Model):
    """One decision on one series for one use case, never changed once written."""

    series = models.ForeignKey(Series, on_delete=models.PROTECT, related_name="reviews")
    use_case = models.ForeignKey(
        UseCase, on_delete=models.PROTECT, related_name="reviews"
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviews"
    )
    accepted = models.BooleanField(help_text="True when no PID was found.")
    notes = models.TextField(blank=True)
    # A copy of the series' first instance, as the reviewer saw it.
    reviewed_copy = models.FileField(upload_to="reviewed/%Y/%m/")
    reviewed_copy_sha256 = models.CharField(max_length=64)
    # Series.content_hash when reviewed; a mismatch means the files changed since.
    series_content_hash = models.CharField(max_length=64)
    manufacturer = models.CharField(max_length=255, blank=True)
    study_instance_uid = models.CharField(max_length=64, blank=True)
    modality = models.CharField(max_length=16, blank=True)
    series_number = models.CharField(max_length=16, blank=True)
    series_description = models.CharField(max_length=255, blank=True)
    app_version = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    objects = ReviewQuerySet.as_manager()

    class Meta:
        """Newest first; indexed for finding each series' current decision."""

        ordering = ("-created_at", "-id")
        indexes: ClassVar = [
            models.Index(
                "series",
                "use_case",
                models.F("created_at").desc(),
                name="review_current_decision_idx",
            ),
        ]

    def __str__(self) -> str:
        """Summarise the decision."""
        decision = "Valid" if self.accepted else "Invalid"
        return f"{decision}: {self.series} ({self.use_case})"

    def save(self, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        """Insert a new review; refuse to overwrite an existing one."""
        if not self._state.adding:
            msg = "Reviews are append-only."
            raise AppendOnlyError(msg)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:  # noqa: ANN401, ARG002
        """Refuse to delete a review."""
        msg = "Reviews are append-only."
        raise AppendOnlyError(msg)


class Purge(models.Model):
    """
    A record that staff deleted one use case's reviews.

    Purging is the only path that deletes reviews (it uses a plain ``QuerySet``
    to bypass the append-only guards), so every purge leaves one of these behind.
    """

    purged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    purged_at = models.DateTimeField(default=timezone.now)
    use_case_name = models.CharField(max_length=200)
    source_label = models.CharField(max_length=200)
    source_path = models.TextField()
    review_count = models.PositiveIntegerField()

    class Meta:
        """Newest first."""

        ordering = ("-purged_at",)

    def __str__(self) -> str:
        """Summarise what was purged."""
        return (
            f"{self.review_count} reviews of {self.use_case_name} "
            f"({self.source_label}) purged by {self.purged_by}"
        )
