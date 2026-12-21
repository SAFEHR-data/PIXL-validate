# Copyright (c) 2026 SAFEHR Data
"""
What is on disk: sources, and the studies, series and instances found in them.

Rows are written by scanning a source. A study is a folder or a zip inside the
source; a series groups instances by Series Instance UID within a study.
"""

from typing import TYPE_CHECKING, ClassVar

from django.db import models

if TYPE_CHECKING:
    from django.db.models.manager import RelatedManager


class Source(models.Model):
    """A mounted folder (or the included examples) that can be scanned."""

    class ScanStatus(models.TextChoices):
        """Where the source is in its scan lifecycle."""

        NEW = "new", "Not scanned"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Scanning"
        DONE = "done", "Scanned"
        FAILED = "failed", "Scan failed"

    path = models.TextField(unique=True)
    label = models.CharField(max_length=200)
    scan_status = models.CharField(
        max_length=16, choices=ScanStatus.choices, default=ScanStatus.NEW
    )
    last_scanned_at = models.DateTimeField(null=True, blank=True)
    scan_error = models.TextField(blank=True)

    class Meta:
        """Sort sources by name."""

        ordering = ("label",)

    def __str__(self) -> str:
        """Show the label."""
        return self.label


class Study(models.Model):
    """A folder or zip inside a source."""

    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="studies")
    path = models.TextField()
    study_uid = models.CharField(max_length=64, blank=True)

    class Meta:
        """One row per study path within a source."""

        verbose_name_plural = "studies"
        ordering = ("source", "path")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=("source", "path"), name="study_unique_path"
            ),
        ]

    def __str__(self) -> str:
        """Show the study path."""
        return self.path


class Series(models.Model):
    """One DICOM series: the unit a reviewer accepts or rejects."""

    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name="series")
    key = models.CharField(max_length=255)
    series_uid = models.CharField(max_length=64, blank=True)
    path = models.TextField()
    series_number = models.CharField(max_length=16, blank=True)
    series_description = models.CharField(max_length=255, blank=True)
    modality = models.CharField(max_length=16, blank=True)
    manufacturer = models.CharField(max_length=255, blank=True)
    instances: RelatedManager[Instance]  # reverse of Instance.series, for type checkers
    # Every instance found on disk, though only the first and last are stored.
    instance_count = models.PositiveIntegerField(default=0)
    ordering_error = models.TextField(blank=True)
    # Computed by the scan over all instances' paths, sizes and mtimes on disk;
    # changes when any instance does.
    content_hash = models.CharField(max_length=64)

    class Meta:
        """One row per series key within a study."""

        verbose_name_plural = "series"
        ordering = ("study", "path")
        constraints: ClassVar = [
            models.UniqueConstraint(fields=("study", "key"), name="series_unique_key"),
        ]

    def __str__(self) -> str:
        """Show the number and description, or the path."""
        label = f"{self.series_number} {self.series_description}".strip()
        return label or self.path


class Instance(models.Model):
    """
    The first or last DICOM file of a series, possibly a member of a zip.

    Only these two are stored: they are what reviewers see, and the first is the
    copy kept with each review. A single-instance series has one row that is both.
    """

    series = models.ForeignKey(
        Series, on_delete=models.CASCADE, related_name="instances"
    )
    path = models.TextField()
    sop_instance_uid = models.CharField(max_length=64, blank=True)
    instance_number = models.IntegerField(null=True, blank=True)
    is_first = models.BooleanField(default=False)
    is_last = models.BooleanField(default=False)

    class Meta:
        """At most one first and one last instance per series, and nothing else."""

        ordering = ("series", "-is_first")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=("series", "path"), name="instance_unique_path"
            ),
            models.UniqueConstraint(
                fields=("series",),
                condition=models.Q(is_first=True),
                name="instance_one_first_per_series",
            ),
            models.UniqueConstraint(
                fields=("series",),
                condition=models.Q(is_last=True),
                name="instance_one_last_per_series",
            ),
            models.CheckConstraint(
                condition=models.Q(is_first=True) | models.Q(is_last=True),
                name="instance_is_first_or_last",
            ),
        ]

    def __str__(self) -> str:
        """Show the file path."""
        return self.path


class ScanIssue(models.Model):
    """A file the last scan of a source could not read; blocks review of it."""

    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="issues")
    path = models.TextField()
    message = models.TextField()

    class Meta:
        """Sort issues by path."""

        ordering = ("source", "path")

    def __str__(self) -> str:
        """Show the path and problem."""
        return f"{self.path}: {self.message}"
