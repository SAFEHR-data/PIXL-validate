# Copyright (c) 2026 SAFEHR Data
"""
Discover DICOM sources and scan them into the database.

Discovery only lists directories. Scanning reads every DICOM header in a source
(reusing ``dicom.series``), then writes studies, series and each series' first
and last instances, one transaction per study. Nothing is deleted: rows that a
scan no longer finds are marked with ``detected_missing_at``.
"""

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from pydicom import Dataset

from dicom.series import DicomSeriesRecord, DicomSeriesScan, scan_dicom_series
from pixl_validate.models import Instance, ScanIssue, Series, Source, Study
from pixl_validate.sources import file_signatures

PROGRESS_EVERY = 100
STALE_CLAIM = timedelta(hours=1)
EXAMPLES_LABEL = "Included examples"
# Preferred example folders, newest generator first.
EXAMPLE_FOLDERS = (
    "patient-studies-250",
    "patient-studies",
    "multi-series-studies",
    "multiple-instances",
)


class ScanInProgressError(Exception):
    """Raised when a source already has a queued or running scan."""


@dataclass
class DiscoveryResult:
    """What a discovery pass changed."""

    created: list[Source] = field(default_factory=list)
    missing: list[Source] = field(default_factory=list)
    present: list[Source] = field(default_factory=list)


def _source_folders() -> dict[Path, str]:
    """Return each discoverable source folder with its label."""
    folders: dict[Path, str] = {}
    for configured in settings.DICOM_MOUNTS:
        mount = configured.resolve()
        if not mount.is_dir():
            continue
        zip_folders = set()
        has_loose = False
        for path in mount.rglob("*"):
            suffix = path.suffix.lower()
            if suffix == ".dcm" and path.is_file():
                has_loose = True
            elif suffix == ".zip" and path.is_file():
                zip_folders.add(path.parent)
        if has_loose:
            folders[mount] = mount.name
        # Each folder of zipped studies, such as one extract, is its own source.
        for folder in sorted(zip_folders):
            folders.setdefault(folder, folder.relative_to(mount.parent).as_posix())
    examples = _examples_folder() if settings.INCLUDE_EXAMPLES else None
    if examples is not None:
        folders.setdefault(examples, EXAMPLES_LABEL)
    return folders


def _examples_folder() -> Path | None:
    """Pick the preferred generated examples folder, if any exist."""
    root = Path(settings.EXAMPLES_DIR).resolve()
    for name in EXAMPLE_FOLDERS:
        if (root / name).is_dir():
            return root / name
    return root if root.is_dir() else None


def discover_sources() -> DiscoveryResult:
    """Create sources for new folders and mark vanished ones missing."""
    folders = _source_folders()
    result = DiscoveryResult()
    now = timezone.now()
    with transaction.atomic():
        known = {source.path: source for source in Source.objects.select_for_update()}
        for folder, label in folders.items():
            source = known.pop(str(folder), None)
            if source is None:
                result.created.append(
                    Source.objects.create(path=str(folder), label=label)
                )
                continue
            if source.detected_missing_at is not None:
                source.detected_missing_at = None
                source.save(update_fields=["detected_missing_at"])
            result.present.append(source)
        for source in known.values():
            if source.detected_missing_at is None:
                source.detected_missing_at = now
                source.save(update_fields=["detected_missing_at"])
                result.missing.append(source)
    return result


def claim_source(source: Source, *, queued: bool) -> Source:
    """
    Mark a source as queued or running, refusing if a recent scan holds it.

    A claim older than ``STALE_CLAIM`` is assumed to belong to a crashed worker.
    """
    now = timezone.now()
    with transaction.atomic():
        locked = Source.objects.select_for_update().get(pk=source.pk)
        busy = locked.scan_status in {
            Source.ScanStatus.QUEUED,
            Source.ScanStatus.RUNNING,
        }
        # A queued scan may wait behind others for longer than any timeout, so only
        # a running scan can go stale, measured from when it actually started.
        fresh = locked.scan_status == Source.ScanStatus.QUEUED or (
            locked.scan_started_at is not None
            and now - locked.scan_started_at < STALE_CLAIM
        )
        if busy and fresh:
            msg = f"{locked.label} already has a {locked.scan_status} scan."
            raise ScanInProgressError(msg)
        locked.scan_status = (
            Source.ScanStatus.QUEUED if queued else Source.ScanStatus.RUNNING
        )
        locked.scan_started_at = now
        locked.scan_error = ""
        locked.files_total = locked.files_scanned = 0
        locked.save()
    return locked


def _nested_source_folders(source: Source) -> tuple[Path, ...]:
    """
    Return the folders of other sources inside this source's folder.

    A mount with loose files is a source and so is each extract folder below it;
    the outer source must leave the nested ones to their own scans.
    """
    folder = Path(source.path)
    nested = (Path(path) for path in Source.objects.values_list("path", flat=True))
    return tuple(
        path for path in nested if path != folder and path.is_relative_to(folder)
    )


def scan_source(source: Source) -> None:
    """Scan a claimed source and record the outcome on it."""
    # The clock for staleness starts now, not when the scan was queued.
    Source.objects.filter(pk=source.pk).update(
        scan_status=Source.ScanStatus.RUNNING, scan_started_at=timezone.now()
    )
    try:
        folder = Path(source.path)
        if not folder.is_dir():
            msg = f"Source folder {folder} is missing or unreadable."
            raise FileNotFoundError(msg)  # noqa: TRY301 - recorded below.
        scan = scan_dicom_series(
            folder,
            exclude_paths=_nested_source_folders(source),
            progress=_progress_recorder(source),
        )
        _store_scan(source, folder, scan)
    except Exception as exc:
        Source.objects.filter(pk=source.pk).update(
            scan_status=Source.ScanStatus.FAILED, scan_error=str(exc)
        )
        raise
    Source.objects.filter(pk=source.pk).update(
        scan_status=Source.ScanStatus.DONE, last_scanned_at=timezone.now()
    )


def _progress_recorder(source: Source) -> Callable[[int, int], None]:
    """Write scan progress to the source every ``PROGRESS_EVERY`` headers."""

    def record(done: int, total: int) -> None:
        if done == 1 or done % PROGRESS_EVERY == 0 or done == total:
            Source.objects.filter(pk=source.pk).update(
                files_total=total, files_scanned=done
            )

    return record


@dataclass
class _Issue:
    severity: str
    path: str
    message: str
    series_key: tuple[str, str] | None = None


def _store_scan(source: Source, folder: Path, scan: DicomSeriesScan) -> None:
    """Write a scan's studies, series and issues to the database."""
    root = folder.resolve()
    issues = _scan_issues(root, scan)
    by_study: dict[str, list[DicomSeriesRecord]] = defaultdict(list)
    for record in scan.series:
        if record.series_uid:
            by_study[_relative(root, record.study_path)].append(record)
    issues.extend(_duplicate_uid_warnings(by_study))

    series_rows: dict[tuple[str, str], Series] = {}
    now = timezone.now()
    for study_path, records in sorted(by_study.items()):
        with transaction.atomic():
            series_rows.update(
                _store_study(source, root, study_path, records, issues, now)
            )
    with transaction.atomic():
        seen = Study.objects.filter(source=source, path__in=list(by_study))
        gone = Study.objects.filter(source=source).exclude(pk__in=seen)
        Series.objects.filter(study__in=gone, detected_missing_at__isnull=True).update(
            detected_missing_at=now
        )
        gone.filter(detected_missing_at__isnull=True).update(detected_missing_at=now)
        ScanIssue.objects.filter(source=source).delete()
        ScanIssue.objects.bulk_create(
            ScanIssue(
                source=source,
                series=series_rows.get(issue.series_key) if issue.series_key else None,
                severity=issue.severity,
                path=issue.path,
                message=issue.message,
            )
            for issue in issues
        )


def _store_study(  # noqa: PLR0913 - one transaction's worth of context.
    source: Source,
    root: Path,
    study_path: str,
    records: list[DicomSeriesRecord],
    issues: list[_Issue],
    now: datetime,
) -> dict[tuple[str, str], Series]:
    """Upsert one study and its series; mark its vanished series missing."""
    study, _ = Study.objects.update_or_create(
        source=source,
        path=study_path,
        defaults={"study_uid": records[0].study_uid, "detected_missing_at": None},
    )
    stored: dict[tuple[str, str], Series] = {}
    signatures = file_signatures(
        root, [instance.name for record in records for instance in record.instances]
    )
    for record in records:
        key = (study_path, record.series_uid)
        if key in stored:
            issues.append(
                _Issue(
                    ScanIssue.Severity.WARNING,
                    _relative(root, record.series_path),
                    f"SeriesInstanceUID {record.series_uid} appears under more than "
                    "one StudyInstanceUID in this study; only the first was kept.",
                )
            )
            continue
        stored[key] = _store_series(study, root, record, signatures)
    Series.objects.filter(study=study, detected_missing_at__isnull=True).exclude(
        pk__in=[series.pk for series in stored.values()]
    ).update(detected_missing_at=now)
    return stored


def _store_series(
    study: Study,
    root: Path,
    record: DicomSeriesRecord,
    signatures: dict[str, tuple[int, int]],
) -> Series:
    """Upsert one series and replace its stored first and last instances."""
    first = record.instances[0]
    series, _ = Series.objects.update_or_create(
        study=study,
        series_uid=record.series_uid,
        defaults={
            "path": _relative(root, record.series_path),
            "series_number": _text(first.dataset, "SeriesNumber"),
            "series_description": _text(first.dataset, "SeriesDescription"),
            "modality": _text(first.dataset, "Modality"),
            "manufacturer": _text(first.dataset, "Manufacturer"),
            "instance_count": len(record.instances),
            "ordering_error": record.ordering_error or "",
            "content_hash": _content_hash(record, signatures),
            "detected_missing_at": None,
        },
    )
    series.instances.all().delete()
    ends = (
        [record.instances[0]]
        if len(record.instances) == 1
        else [record.instances[0], record.instances[-1]]
    )
    Instance.objects.bulk_create(
        Instance(
            series=series,
            path=instance.name,
            sop_instance_uid=_text(instance.dataset, "SOPInstanceUID"),
            instance_number=instance.instance_number,
            is_first=instance is record.instances[0],
            is_last=instance is record.instances[-1],
            signature=format_signature(signatures.get(instance.name)),
        )
        for instance in ends
    )
    return series


def format_signature(signature: tuple[int, int] | None) -> str:
    """Store a file signature as "size:value", or '' when the file was unreadable."""
    return "" if signature is None else f"{signature[0]}:{signature[1]}"


def _content_hash(
    record: DicomSeriesRecord, signatures: dict[str, tuple[int, int]]
) -> str:
    """Hash every instance's path, SOP UID and file signature."""
    data = sorted(
        [
            instance.name,
            _text(instance.dataset, "SOPInstanceUID"),
            *signatures.get(instance.name, (-1, -1)),
        ]
        for instance in record.instances
    )
    encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _scan_issues(root: Path, scan: DicomSeriesScan) -> list[_Issue]:
    """Turn the scanner's messages into issues, tied to a series when possible."""
    series_by_location: dict[str, tuple[str, str]] = {}
    for record in scan.series:
        if not record.series_uid:
            continue
        key = (_relative(root, record.study_path), record.series_uid)
        series_by_location[record.series_path] = key
        for instance in record.instances:
            series_by_location[instance.name] = key

    issues = [
        _Issue(
            ScanIssue.Severity.ERROR,
            _relative(root, str(archive)),
            "Zip file is unreadable, encrypted or uses unsupported compression.",
        )
        for archive in scan.unreadable_archives
    ]
    for severity, messages in (
        (ScanIssue.Severity.ERROR, scan.errors),
        (ScanIssue.Severity.WARNING, scan.warnings),
    ):
        for message in messages:
            # Messages about one file or folder start with its path and ": ".
            location, separator, detail = message.partition(": ")
            if not separator:
                issues.append(_Issue(severity, "", message))
                continue
            issues.append(
                _Issue(
                    severity,
                    _relative(root, location),
                    detail,
                    series_by_location.get(location),
                )
            )
    return issues


def _duplicate_uid_warnings(
    by_study: dict[str, list[DicomSeriesRecord]],
) -> list[_Issue]:
    """Warn about a SeriesInstanceUID that appears in more than one study."""
    counts = Counter(
        record.series_uid for records in by_study.values() for record in records
    )
    return [
        _Issue(
            ScanIssue.Severity.WARNING,
            study_path,
            f"SeriesInstanceUID {record.series_uid} also appears in another study.",
            (study_path, record.series_uid),
        )
        for study_path, records in sorted(by_study.items())
        for record in records
        if counts[record.series_uid] > 1
    ]


def _relative(root: Path, path: str) -> str:
    """Express a scanner path relative to the source folder when it lies inside."""
    candidate = Path(path)
    if not candidate.is_absolute():
        return candidate.as_posix()
    try:
        return candidate.relative_to(root).as_posix()
    except ValueError:
        return candidate.as_posix()


def _text(dataset: Dataset, keyword: str) -> str:
    """Read a DICOM value as stripped text, or '' when absent."""
    value = dataset.get(keyword)
    return "" if value is None else str(value).strip()
