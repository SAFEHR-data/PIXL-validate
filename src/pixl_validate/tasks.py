# Copyright (c) 2026 SAFEHR Data
"""Background tasks, run by the worker (`manage.py db_worker`)."""

# django-types has no stubs for django.tasks (new in Django 6.0) yet.
from django.tasks import task  # ty: ignore[unresolved-import]

from pixl_validate.models import Source
from pixl_validate.scanning import claim_source, scan_source


@task
def scan_source_task(source_id: int) -> None:
    """Scan a source that `enqueue_scan` has already claimed."""
    scan_source(Source.objects.get(pk=source_id))


def enqueue_scan(source: Source, *, force: bool = False) -> Source:
    """Claim a source as queued and hand its scan to the worker."""
    claimed = claim_source(source, queued=True, force=force)
    scan_source_task.enqueue(claimed.pk)
    return claimed
