# Copyright (c) 2026 SAFEHR Data
"""Scan one DICOM source into the database."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from pixl_validate.models import ScanIssue, Series, Source
from pixl_validate.scanning import ScanInProgressError, claim_source, scan_source
from pixl_validate.tasks import enqueue_scan


class Command(BaseCommand):
    """`manage.py scan_source <folder>`."""

    help = (
        "Scan a discovered source in this process, or hand it to the worker with "
        "--enqueue. Run discover_sources first for new folders."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        """Accept the source folder and scan options."""
        parser.add_argument("folder", help="The source's folder path.")
        parser.add_argument(
            "--enqueue",
            action="store_true",
            help="Queue the scan for the worker instead of running it here.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Scan even if another scan of this source looks in progress.",
        )

    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ANN401, ARG002
        """Claim the source, then scan or enqueue it."""
        folder = str(Path(options["folder"]).resolve())
        try:
            source = Source.objects.get(path=folder)
        except Source.DoesNotExist as exc:
            msg = f"No source for {folder}. Run discover_sources first."
            raise CommandError(msg) from exc
        try:
            if options["enqueue"]:
                enqueue_scan(source, force=options["force"])
                self.stdout.write(self.style.SUCCESS(f"Queued {source.label}."))
                return
            scan_source(claim_source(source, queued=False, force=options["force"]))
        except ScanInProgressError as exc:
            raise CommandError(str(exc)) from exc
        except Exception as exc:
            msg = f"Scan of {source.label} failed: {exc}"
            raise CommandError(msg) from exc
        self._report(source)

    def _report(self, source: Source) -> None:
        """Summarise what the scan stored and found."""
        source.refresh_from_db()
        errors = source.issues.filter(severity=ScanIssue.Severity.ERROR).count()
        warnings = source.issues.filter(severity=ScanIssue.Severity.WARNING).count()
        series = Series.objects.filter(
            study__source=source, missing_since__isnull=True
        ).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Scanned {source.label}: {source.files_scanned} files, "
                f"{series} series, {errors} errors, "
                f"{warnings} warnings."
            )
        )
        if errors:
            self.stdout.write(
                self.style.WARNING("Errors block review until they are fixed.")
            )
