# Copyright (c) 2026 SAFEHR Data
"""
What is on disk: sources, and the studies, series and instances found in them.

Sources are created by discovery; everything else is written by scanning one.
A study is a folder or a zip inside the source; a series groups instances by
SeriesInstanceUID within a study. Rows are never deleted: anything a later
discovery or scan no longer finds gets ``detected_missing_at`` instead.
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
    # When the current scan was claimed, reset when it actually starts running. A
    # running scan older than an hour is treated as stale so a crashed worker cannot
    # block the source forever; a queued scan never goes stale while it waits.
    scan_started_at = models.DateTimeField(null=True, blank=True)
    last_scanned_at = models.DateTimeField(null=True, blank=True)
    scan_error = models.TextField(blank=True)
    files_total = models.PositiveIntegerField(default=0)
    files_scanned = models.PositiveIntegerField(default=0)
    detected_missing_at = models.DateTimeField(null=True, blank=True)
    issues: RelatedManager[ScanIssue]  # reverse of ScanIssue.source, for type checkers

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
    detected_missing_at = models.DateTimeField(null=True, blank=True)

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
    series_uid = models.CharField(max_length=64)
    path = models.TextField()
    series_number = models.CharField(max_length=16, blank=True)
    series_description = models.CharField(max_length=255, blank=True)
    modality = models.CharField(max_length=16, blank=True)
    manufacturer = models.CharField(max_length=255, blank=True)
    instances: RelatedManager[Instance]  # reverse of Instance.series, for type checkers
    # Every instance found on disk, though only the first and last are stored.
    instance_count = models.PositiveIntegerField(default=0)
    ordering_error = models.TextField(blank=True)
    # sha256 over every instance's path, SOP UID and file signature on disk;
    # changes when any instance is added, removed or rewritten.
    content_hash = models.CharField(max_length=64)
    detected_missing_at = models.DateTimeField(null=True, blank=True)
    issues: RelatedManager[ScanIssue]  # reverse of ScanIssue.series, for type checkers

    class Meta:
        """One row per SeriesInstanceUID within a study."""

        verbose_name_plural = "series"
        ordering = ("study", "path")
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=("study", "series_uid"), name="series_unique_uid"
            ),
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
    # The file's size and mtime (or zip CRC-32) when scanned, as "size:value";
    # a mismatch at review time means the file changed since the scan.
    signature = models.CharField(max_length=64, blank=True)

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
    """
    A problem the last scan of a source found.

    Errors (unreadable files) block review of the whole source; warnings are shown
    in Setup and, when tied to a series, on its review panel.
    """

    class Severity(models.TextChoices):
        """Whether the issue blocks review."""

        ERROR = "error", "Error"
        WARNING = "warning", "Warning"

    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="issues")
    series = models.ForeignKey(
        Series,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="issues",
    )
    severity = models.CharField(max_length=8, choices=Severity.choices)
    path = models.TextField(blank=True)
    message = models.TextField()

    class Meta:
        """Errors first, then by path."""

        ordering = ("source", "severity", "path")

    def __str__(self) -> str:
        """Show the severity, path and problem."""
        location = f"{self.path}: " if self.path else ""
        return f"{self.get_severity_display()}: {location}{self.message}"
