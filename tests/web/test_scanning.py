# Copyright (c) 2026 SAFEHR Data
"""Discover sources and scan DICOM folders and zips into the database."""

import os
import zipfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from pytest_django.fixtures import Settings

from pixl_validate import scanning
from pixl_validate.models import Instance, ScanIssue, Series, Source, Study
from pixl_validate.scanning import (
    ScanInProgressError,
    _relative,
    claim_source,
    discover_sources,
    scan_source,
)
from pixl_validate.tasks import enqueue_scan
from tests.test_dicom_series import make_dataset, write_dataset

pytestmark = pytest.mark.django_db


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


def snapshot(source: Source) -> list[tuple]:
    """Everything a scan stores for a source, for comparing two scans."""
    return [
        *Study.objects.filter(source=source).values_list(
            "path", "study_uid", "missing_since"
        ),
        *Series.objects.filter(study__source=source).values_list(
            "series_uid",
            "path",
            "series_number",
            "series_description",
            "modality",
            "instance_count",
            "ordering_error",
            "content_hash",
            "missing_since",
        ),
        *Instance.objects.filter(series__study__source=source).values_list(
            "path",
            "sop_instance_uid",
            "instance_number",
            "is_first",
            "is_last",
            "signature",
        ),
        *ScanIssue.objects.filter(source=source).values_list(
            "severity", "path", "message"
        ),
    ]


@pytest.fixture
def dicom_folder(tmp_path: Path) -> Path:
    """Create a source folder with a three-instance and a one-instance series."""
    folder = tmp_path / "extract"
    write_series(folder / "study-a" / "series-one", 3)
    write_series(
        folder / "study-b" / "series-two", 1, study_uid="1.2.9", series_uid="1.2.9.4"
    )
    return folder


class TestDiscovery:
    """Sources come from directory listings alone."""

    def test_mounts_zip_folders_and_examples(
        self, tmp_path: Path, settings: Settings
    ) -> None:
        """Loose files make the mount a source; each folder of zips is one too."""
        mount = tmp_path / "ftps"
        (mount / "loose.dcm").parent.mkdir(parents=True)
        (mount / "loose.dcm").write_bytes(b"")
        (mount / "extract-1").mkdir()
        (mount / "extract-1" / "study.zip").write_bytes(b"")
        examples = tmp_path / "examples"
        (examples / "patient-studies").mkdir(parents=True)
        (tmp_path / "zips-only").mkdir()
        (tmp_path / "zips-only" / "a.zip").write_bytes(b"")
        settings.DICOM_MOUNTS = [mount, tmp_path / "zips-only", tmp_path / "absent"]
        settings.EXAMPLES_DIR = examples

        result = discover_sources()

        assert {(s.label, s.path) for s in result.created} == {
            ("ftps", str(mount.resolve())),
            ("ftps/extract-1", str((mount / "extract-1").resolve())),
            ("zips-only", str((tmp_path / "zips-only").resolve())),
            ("Included examples", str((examples / "patient-studies").resolve())),
        }
        again = discover_sources()
        assert (again.created, again.missing, len(again.present)) == ([], [], 4)

    def test_vanished_sources_are_marked_missing_then_restored(
        self, tmp_path: Path, settings: Settings
    ) -> None:
        """A folder that disappears keeps its row, flagged missing."""
        examples = tmp_path / "examples"
        examples.mkdir()
        settings.DICOM_MOUNTS = []
        settings.EXAMPLES_DIR = examples
        (source,) = discover_sources().created
        assert source.label == "Included examples"

        examples.rmdir()
        assert discover_sources().missing == [source]
        source.refresh_from_db()
        assert source.missing_since is not None
        assert discover_sources().missing == []

        examples.mkdir()
        assert discover_sources().present == [source]
        source.refresh_from_db()
        assert source.missing_since is None


class TestScan:
    """Scanning stores studies, series, end instances and issues."""

    def test_stores_series_and_their_first_and_last_instances(
        self, dicom_folder: Path
    ) -> None:
        """Instances are ordered by filename; only the ends are stored."""
        source = scan(dicom_folder)

        assert source.scan_status == Source.ScanStatus.DONE
        assert (source.files_total, source.files_scanned) == (4, 4)
        assert source.last_scanned_at is not None
        series = Series.objects.get(series_uid="1.2.3.4")
        assert (series.study.path, series.path) == ("study-a", "study-a/series-one")
        assert (series.instance_count, series.series_description) == (
            3,
            "Series 1.2.3.4",
        )
        first, last = series.instances.all()
        assert (first.path, first.is_first, first.is_last) == (
            "study-a/series-one/MR001.dcm",
            True,
            False,
        )
        assert (last.path, last.instance_number, last.is_last) == (
            "study-a/series-one/MR003.dcm",
            3,
            True,
        )
        single = Series.objects.get(series_uid="1.2.9.4").instances.get()
        assert (single.is_first, single.is_last) == (True, True)

    def test_rescanning_unchanged_files_changes_nothing(
        self, dicom_folder: Path
    ) -> None:
        """Two scans of the same files store identical rows."""
        source = scan(dicom_folder)
        before = snapshot(source)
        assert snapshot(scan(dicom_folder)) == before

    def test_changed_instance_changes_the_content_hash(
        self, dicom_folder: Path
    ) -> None:
        """Rewriting, adding or removing an instance changes its series' hash."""
        scan(dicom_folder)
        series = Series.objects.get(series_uid="1.2.3.4")
        hashes = [series.content_hash]
        middle = dicom_folder / "study-a" / "series-one" / "MR002.dcm"
        stat = middle.stat()
        os.utime(middle, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        scan(dicom_folder)
        series.refresh_from_db()
        hashes.append(series.content_hash)
        middle.unlink()
        scan(dicom_folder)
        series.refresh_from_db()
        hashes.append(series.content_hash)
        assert len(set(hashes)) == 3  # noqa: PLR2004
        assert series.instance_count == 2  # noqa: PLR2004
        other = Series.objects.get(series_uid="1.2.9.4")
        assert other.missing_since is None

    def test_zip_studies_go_missing_and_come_back(self, tmp_path: Path) -> None:
        """Deleting a zip marks its study and series missing without deleting."""
        staging = tmp_path / "staging"
        write_series(staging / "study" / "series", 2)
        extract = tmp_path / "extract"
        archive = extract / "batch.zip"
        zip_folder(staging, archive)
        write_series(
            extract / "loose" / "series", 1, study_uid="7.7", series_uid="7.7.1"
        )
        source = scan(extract)
        series = Series.objects.get(series_uid="1.2.3.4")
        assert series.study.path == "batch.zip/study"
        assert series.instances.get(is_first=True).path == (
            "batch.zip/study/series/MR001.dcm"
        )
        zipped_hash = series.content_hash

        archive.unlink()
        scan(extract)
        series.refresh_from_db()
        assert series.missing_since is not None
        assert series.study.missing_since is not None
        assert Series.objects.get(series_uid="7.7.1").missing_since is None

        zip_folder(staging, archive)
        scan(extract)
        series.refresh_from_db()
        assert (series.missing_since, series.study.missing_since) == (None, None)
        assert series.content_hash == zipped_hash
        assert Series.objects.filter(study__source=source).count() == 2  # noqa: PLR2004

    def test_scan_leaves_nested_sources_to_their_own_scans(
        self, tmp_path: Path
    ) -> None:
        """A mount with loose files does not also store a nested extract's studies."""
        staging = tmp_path / "staging"
        write_series(staging / "study" / "series", 1, series_uid="1.2.3.4")
        mount = tmp_path / "ftps"
        write_series(mount, 1, study_uid="7.7", series_uid="7.7.1")
        zip_folder(staging, mount / "extract-1" / "batch.zip")
        nested = source_for(mount / "extract-1")

        outer = scan(mount)

        assert list(Series.objects.values_list("series_uid", "study__source")) == [
            ("7.7.1", outer.pk)
        ]
        scan(mount / "extract-1")
        nested.refresh_from_db()
        assert Series.objects.get(series_uid="1.2.3.4").study.source == nested

    def test_series_missing_from_a_present_study_is_marked(
        self, dicom_folder: Path
    ) -> None:
        """A series whose files vanish from a study that remains goes missing."""
        write_series(dicom_folder / "study-a" / "series-extra", 1, series_uid="1.2.3.9")
        scan(dicom_folder)
        for path in (dicom_folder / "study-a" / "series-extra").iterdir():
            path.unlink()
        scan(dicom_folder)
        assert Series.objects.get(series_uid="1.2.3.9").missing_since is not None
        assert Series.objects.get(series_uid="1.2.3.4").missing_since is None

    def test_issues_are_recorded_and_replaced(self, dicom_folder: Path) -> None:
        """Errors, warnings and series-level warnings are stored per scan."""
        no_uid = make_dataset(instance=1)
        del no_uid.SeriesInstanceUID
        write_dataset(dicom_folder / "study-c" / "series" / "MR001.dcm", no_uid)
        (dicom_folder / "study-a" / "series-one" / "MR009.dcm").write_bytes(b"x")
        (dicom_folder / "broken.zip").write_bytes(b"not a zip")
        write_dataset(
            dicom_folder / "study-d" / "series" / "MR001.dcm",
            make_dataset(study_uid="1.2.8", series_uid="1.2.9.4"),
        )
        source = scan(dicom_folder)

        issues = {
            (issue.severity, issue.path, issue.series_id is not None)
            for issue in source.issues.all()
        }
        assert ("error", "broken.zip", False) in issues
        assert ("error", "study-a/series-one/MR009.dcm", False) in issues
        assert ("warning", "study-c/series/MR001.dcm", False) in issues
        assert ("warning", "study-b", True) in issues
        assert ("warning", "study-d", True) in issues
        assert not Series.objects.filter(study__path="study-c").exists()
        duplicate = source.issues.get(path="study-b")
        assert "also appears in another study" in duplicate.message

        (dicom_folder / "broken.zip").unlink()
        scan(dicom_folder)
        assert not source.issues.filter(path="broken.zip").exists()

    def test_ordering_errors_and_source_level_warnings(
        self, dicom_folder: Path
    ) -> None:
        """Unordered series keep a warning; folder-level warnings have no series."""
        folder = dicom_folder / "study-a" / "series-one"
        (folder / "MR003.dcm").rename(folder / "MRxx.dcm")
        write_dataset(
            dicom_folder / "study-e" / "series-x" / "MR001.dcm",
            make_dataset(study_uid="5.5", series_uid="5.5.1"),
        )
        write_dataset(
            dicom_folder / "study-f" / "series-x" / "MR001.dcm",
            make_dataset(study_uid="5.5", series_uid="5.5.2"),
        )
        source = scan(dicom_folder)
        series = Series.objects.get(series_uid="1.2.3.4")
        assert series.ordering_error.startswith("Cannot determine slice order")
        assert source.issues.filter(
            series=series, message__startswith="Cannot determine"
        ).exists()
        general = source.issues.get(path="", severity="warning")
        assert "StudyInstanceUID 5.5 appears in multiple" in general.message

    def test_same_uid_under_two_study_uids_in_one_folder(self, tmp_path: Path) -> None:
        """Only the first copy of a SeriesInstanceUID in a study is kept."""
        folder = tmp_path / "extract"
        write_dataset(
            folder / "study" / "series" / "MR001.dcm", make_dataset(study_uid="1.1")
        )
        write_dataset(
            folder / "study" / "series" / "MR002.dcm",
            make_dataset(study_uid="1.2", instance=2),
        )
        source = scan(folder)
        assert Series.objects.filter(study__source=source).count() == 1
        assert source.issues.filter(message__contains="only the first").exists()

    def test_missing_folder_fails_the_scan(self, tmp_path: Path) -> None:
        """A scan of a vanished folder is recorded as failed."""
        source = source_for(tmp_path / "gone")
        with pytest.raises(FileNotFoundError):
            scan_source(claim_source(source, queued=False))
        source.refresh_from_db()
        assert source.scan_status == Source.ScanStatus.FAILED
        assert "missing or unreadable" in source.scan_error


class TestClaim:
    """Only one scan of a source runs at a time."""

    def test_fresh_claim_blocks_until_stale_or_forced(self, dicom_folder: Path) -> None:
        """A queued or running scan blocks others, unless forced or stale."""
        source = claim_source(source_for(dicom_folder), queued=True)
        assert source.scan_status == Source.ScanStatus.QUEUED
        with pytest.raises(ScanInProgressError, match="already has a queued scan"):
            claim_source(source, queued=False)
        running = claim_source(source, queued=False, force=True)
        assert running.scan_status == Source.ScanStatus.RUNNING
        with pytest.raises(ScanInProgressError, match="already has a running scan"):
            claim_source(source, queued=False)
        Source.objects.filter(pk=source.pk).update(
            scan_started_at=timezone.now() - timedelta(hours=2)
        )
        assert claim_source(source, queued=True).scan_status == Source.ScanStatus.QUEUED

    def test_queued_scan_does_not_go_stale_while_waiting(
        self, dicom_folder: Path
    ) -> None:
        """A scan waiting in a long queue still blocks a second claim."""
        source = claim_source(source_for(dicom_folder), queued=True)
        Source.objects.filter(pk=source.pk).update(
            scan_started_at=timezone.now() - timedelta(hours=5)
        )
        with pytest.raises(ScanInProgressError, match="already has a queued scan"):
            claim_source(source, queued=True)

    def test_staleness_is_measured_from_when_the_scan_starts(
        self, dicom_folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A scan that waited past the stale limit is fresh once it starts running."""
        source = claim_source(source_for(dicom_folder), queued=True)
        Source.objects.filter(pk=source.pk).update(
            scan_started_at=timezone.now() - timedelta(hours=5)
        )
        seen = {}
        real_scan = scanning.scan_dicom_series

        def spy(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            seen["started"] = Source.objects.get(pk=source.pk).scan_started_at
            with pytest.raises(ScanInProgressError):
                claim_source(source, queued=True)
            return real_scan(*args, **kwargs)

        monkeypatch.setattr(scanning, "scan_dicom_series", spy)
        scan_source(source)

        assert timezone.now() - seen["started"] < timedelta(minutes=1)

    def test_enqueued_scan_runs_in_the_worker(self, dicom_folder: Path) -> None:
        """The task scans the source it was queued for."""
        source = enqueue_scan(source_for(dicom_folder))
        source.refresh_from_db()
        assert source.scan_status == Source.ScanStatus.DONE
        assert Series.objects.filter(study__source=source).count() == 2  # noqa: PLR2004


class TestCommands:
    """The discover_sources and scan_source management commands."""

    def test_discover_sources_reports_changes(
        self, tmp_path: Path, settings: Settings
    ) -> None:
        """New and missing sources are listed."""
        examples = tmp_path / "examples"
        examples.mkdir()
        settings.DICOM_MOUNTS = []
        settings.EXAMPLES_DIR = examples
        out = StringIO()
        call_command("discover_sources", stdout=out)
        assert "New: Included examples" in out.getvalue()
        examples.rmdir()
        out = StringIO()
        call_command("discover_sources", stdout=out)
        assert "Missing: Included examples" in out.getvalue()
        assert "0 new, 0 unchanged, 1 missing." in out.getvalue()

    def test_scan_source_inline_and_enqueued(self, dicom_folder: Path) -> None:
        """Scans run here by default or via the task queue with --enqueue."""
        source_for(dicom_folder)
        out = StringIO()
        call_command("scan_source", str(dicom_folder), stdout=out)
        assert "4 files, 2 series, 0 errors, 0 warnings." in out.getvalue()
        out = StringIO()
        call_command("scan_source", str(dicom_folder), "--enqueue", stdout=out)
        assert "Queued extract." in out.getvalue()

    def test_scan_source_reports_blocking_errors(self, dicom_folder: Path) -> None:
        """Errors found by a scan are called out."""
        (dicom_folder / "broken.zip").write_bytes(b"not a zip")
        source_for(dicom_folder)
        out = StringIO()
        call_command("scan_source", str(dicom_folder), stdout=out)
        assert "1 errors" in out.getvalue()
        assert "Errors block review" in out.getvalue()

    def test_scan_source_failures(self, tmp_path: Path, dicom_folder: Path) -> None:
        """Unknown folders, busy sources and failed scans exit with an error."""
        with pytest.raises(CommandError, match="Run discover_sources first"):
            call_command("scan_source", str(tmp_path / "unknown"))
        source = source_for(dicom_folder)
        claim_source(source, queued=True)
        with pytest.raises(CommandError, match="already has a queued scan"):
            call_command("scan_source", str(dicom_folder))
        call_command("scan_source", str(dicom_folder), "--force", stdout=StringIO())
        missing = source_for(tmp_path / "vanished")
        with pytest.raises(CommandError, match="Scan of vanished failed"):
            call_command("scan_source", missing.path)


def test_paths_outside_the_source_stay_absolute(tmp_path: Path) -> None:
    """Scanner paths are made relative to the source only when inside it."""
    assert _relative(tmp_path, str(tmp_path / "a" / "b")) == "a/b"
    assert _relative(tmp_path / "a", str(tmp_path / "other")) == str(
        (tmp_path / "other").as_posix()
    )
    assert _relative(tmp_path, "study/1.dcm") == "study/1.dcm"
