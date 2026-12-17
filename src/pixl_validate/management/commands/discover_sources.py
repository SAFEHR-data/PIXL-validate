# Copyright (c) 2026 SAFEHR Data
"""Find DICOM source folders without reading any DICOM files."""

from typing import Any

from django.core.management.base import BaseCommand

from pixl_validate.scanning import discover_sources


class Command(BaseCommand):
    """`manage.py discover_sources`."""

    help = (
        "Create a source for each mounted folder with DICOM files, each folder of "
        "zips and the included examples; mark vanished sources missing."
    )

    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ANN401, ARG002
        """Run discovery and report what changed."""
        result = discover_sources()
        for source in result.created:
            self.stdout.write(f"New: {source.label} ({source.path})")
        for source in result.missing:
            self.stdout.write(f"Missing: {source.label} ({source.path})")
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(result.created)} new, {len(result.present)} unchanged, "
                f"{len(result.missing)} missing."
            )
        )
