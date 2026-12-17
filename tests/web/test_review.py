# Copyright (c) 2026 SAFEHR Data
"""The Setup and Review pages: scanning, use cases, the queue and decisions."""

import os
from http import HTTPStatus
from io import BytesIO
from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from pytest_django.fixtures import Settings

from pixl_validate.models import Review, Series, Source, UseCase, User
from tests.test_dicom_series import make_dataset, write_dataset
from tests.web.helpers import HTMX, decide, review_url, scan, series, write_series

pytestmark = pytest.mark.django_db


class TestSetup:
    """Discovering, scanning and naming sources."""

    def test_lists_discovered_sources(
        self, signed_in: Client, folder: Path, settings: Settings
    ) -> None:
        """Mounted folders appear as sources needing a scan and a use case."""
        settings.DICOM_MOUNTS = [folder]
        page = signed_in.get(reverse("home")).content.decode()
        assert "extract" in page
        assert "Not scanned" in page
        assert ">Scan<" in page
        assert "Needs a use case" in page

    def test_no_sources(self, signed_in: Client) -> None:
        """An empty install explains where sources come from."""
        assert (
            "No DICOM sources found" in signed_in.get(reverse("home")).content.decode()
        )

    def test_scan_runs_and_updates_the_row(
        self, signed_in: Client, folder: Path
    ) -> None:
        """Scanning from Setup queues the scan and returns the updated row."""
        source = Source.objects.create(path=str(folder.resolve()), label="extract")
        row = signed_in.post(reverse("scan", args=[source.pk]), headers=HTMX)
        assert "Scanned" in row.content.decode()
        assert "Rescan" in row.content.decode()
        assert Series.objects.filter(study__source=source).count() == 3  # noqa: PLR2004
        response = signed_in.post(reverse("scan", args=[source.pk]))
        assert response["Location"] == reverse("home")

    def test_busy_scan_is_reported_and_polled(
        self, signed_in: Client, folder: Path, settings: Settings
    ) -> None:
        """A second scan request while one runs is refused; the row keeps polling."""
        settings.DICOM_MOUNTS = [folder]
        source = Source.objects.create(path=str(folder.resolve()), label="extract")
        source.scan_status = Source.ScanStatus.RUNNING
        source.scan_started_at = source.last_scanned_at = None
        source.save()
        Source.objects.filter(pk=source.pk).update(
            scan_started_at="2099-01-01T00:00:00Z", files_total=10, files_scanned=4
        )
        row = signed_in.post(
            reverse("scan", args=[source.pk]), headers=HTMX
        ).content.decode()
        assert "already has a running scan" in row
        assert "every 2s" in row
        assert "4 / 10 files" in row
        page = signed_in.post(reverse("scan", args=[source.pk]), follow=True)
        assert "already has a running scan" in page.content.decode()
        status = signed_in.get(reverse("source_status", args=[source.pk]))
        assert "every 2s" in status.content.decode()

    def test_scan_problems_show_on_the_row(
        self, signed_in: Client, folder: Path
    ) -> None:
        """Failed scans and blocking errors are visible in Setup."""
        (folder / "broken.zip").write_bytes(b"not a zip")
        source = scan(folder)
        Source.objects.filter(pk=source.pk).update(
            scan_status=Source.ScanStatus.FAILED, scan_error="disk on fire"
        )
        page = signed_in.get(reverse("source_status", args=[source.pk])).content
        assert b"disk on fire" in page
        assert b"1 error block review" in page

    def test_use_case_create_rename_and_validation(
        self, signed_in: Client, folder: Path, reviewer: User, settings: Settings
    ) -> None:
        """Any reviewer can create and rename a use case; names are required."""
        settings.DICOM_MOUNTS = [folder]
        source = scan(folder)
        url = reverse("use_case", args=[source.pk])
        page = signed_in.post(url, {"name": "  "}, follow=True).content.decode()
        assert "A use case name of 1-200 characters is needed." in page
        page = signed_in.post(url, {"name": "Audit"}, follow=True).content.decode()
        assert "Use case “Audit” created" in page
        assert ">Review<" in page
        assert UseCase.objects.get().created_by == reviewer
        page = signed_in.post(url, {"name": "Stroke"}, follow=True).content.decode()
        assert "Use case renamed to “Stroke”" in page
        signed_in.post(url, {"name": "Stroke"})
        assert UseCase.objects.get().name == "Stroke"

    def test_unscanned_source_with_a_use_case(
        self, signed_in: Client, folder: Path
    ) -> None:
        """A named source still needs a scan before review."""
        source = Source.objects.create(path=str(folder.resolve()), label="extract")
        UseCase.objects.create(source=source, name="Audit")
        row = signed_in.get(reverse("source_status", args=[source.pk])).content
        assert b"Needs a scan" in row


class TestReviewPage:
    """What the reviewer sees."""

    def test_requires_a_use_case(self, signed_in: Client, folder: Path) -> None:
        """Reviewing a source without a use case sends the reviewer to Setup."""
        source = scan(folder)
        page = signed_in.get(reverse("review", args=[source.pk]), follow=True)
        assert "before reviewing it" in page.content.decode()

    def test_shows_the_first_series_with_images_and_metadata(
        self, signed_in: Client, use_case: UseCase
    ) -> None:
        """The next series is the first in study and series order."""
        page = signed_in.get(review_url(use_case)).content.decode()
        first = series("1.2.3.1")
        assert "0 of 3 series decided" in page
        assert f"<h2>{first}</h2>" in page
        assert reverse("frame", args=[first.pk, "first"]) in page
        assert reverse("frame", args=[first.pk, "last"]) in page
        assert "Series Instance UID" in page
        assert 'target="_blank"' in page
        assert 'aria-keyshortcuts="V"' in page
        assert "pixl_validate/review-shortcuts.js" in page

    def test_single_instance_series_has_no_last_image(
        self, signed_in: Client, use_case: UseCase, media_root: Path
    ) -> None:
        """A one-instance series renders only its first image."""
        body = decide(signed_in, use_case, series("1.2.3.1"))
        single = series("1.2.3.2")
        assert f"<h2>{single}</h2>" in body
        assert "Only one instance in this series." in body
        assert reverse("frame", args=[single.pk, "first"]) in body
        assert reverse("frame", args=[single.pk, "last"]) not in body
        # Only this series' first image was rendered; the first series was never
        # opened, and there is no last image to render.
        assert len(list((media_root / "previews").rglob("*.png"))) == 1
        last = signed_in.get(reverse("frame", args=[single.pk, "last"]))
        assert last.status_code == 404  # noqa: PLR2004
        first = signed_in.get(reverse("frame", args=[single.pk, "first"]))
        assert first["Content-Type"] == "image/png"

    def test_frame_pngs_are_served_and_cached(
        self, signed_in: Client, use_case: UseCase, media_root: Path
    ) -> None:
        """Frames are full-resolution PNGs, rendered once per file version."""
        first = series("1.2.3.1")
        response = signed_in.get(reverse("frame", args=[first.pk, "last"]))
        assert response["Content-Type"] == "image/png"
        assert Image.open(BytesIO(response.content)).size == (1, 1)
        cached = list((media_root / "previews").rglob("*.png"))
        assert len(cached) == 1
        assert signed_in.get(reverse("frame", args=[first.pk, "last"])).content == (
            response.content
        )
        assert (
            signed_in.get(f"/series/{first.pk}/middle.png").status_code
            == HTTPStatus.NOT_FOUND
        )
        assert use_case.name == "Audit"

    def test_missing_images_and_unreadable_files(
        self, signed_in: Client, folder: Path
    ) -> None:
        """An end without pixels shows 'Image not found'; unreadable files an error."""
        no_pixels = make_dataset(series_uid="1.2.3.1", instance=4)
        del no_pixels.PixelData
        write_dataset(folder / "study-a" / "series-1" / "MR004.dcm", no_pixels)
        use_case = UseCase.objects.create(source=scan(folder), name="Audit")
        first = series("1.2.3.1")
        page = signed_in.get(review_url(use_case)).content.decode()
        assert "Image not found" in page
        last_frame = signed_in.get(reverse("frame", args=[first.pk, "last"]))
        assert last_frame.status_code == HTTPStatus.NOT_FOUND

        (folder / "study-a" / "series-1" / "MR001.dcm").unlink()
        page = signed_in.get(review_url(use_case)).content.decode()
        assert "Could not read this series" in page
        assert 'name="decision"' not in page
        (folder / "study-b" / "series-1" / "MR001.dcm").unlink()
        uncached = reverse("frame", args=[series("9.1").pk, "first"])
        assert signed_in.get(uncached).status_code == HTTPStatus.NOT_FOUND


class TestDecisions:
    """Recording decisions and walking the queue."""

    def test_saving_moves_to_the_next_series_until_done(
        self, signed_in: Client, use_case: UseCase, reviewer: User
    ) -> None:
        """Each save shows the next series; an Invalid series rejects its study."""
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "Saved" in body
        assert "1 of 3 series decided" in body
        assert f"<h2>{series('1.2.3.2')}</h2>" in body
        body = decide(signed_in, use_case, series("1.2.3.2"), "invalid")
        assert "Invalid: PID found" in body
        assert "Study study-a rejected because of series" in body
        body = decide(signed_in, use_case, series("9.1"))
        assert "No series left to review" in body

        review = Review.objects.get(series=series("1.2.3.1"))
        assert (review.reviewer, review.accepted, review.notes) == (
            reviewer,
            True,
            "looked fine",
        )
        assert review.reviewed_copy.read()[128:132] == b"DICM"
        assert review.series_description == "Series 1.2.3.1"
        assert len(review.reviewed_copy_sha256) == 64  # noqa: PLR2004

    def test_study_is_only_rejected_once_complete(
        self, signed_in: Client, use_case: UseCase
    ) -> None:
        """A rejected series shows its study rejected only after the study is done."""
        body = decide(signed_in, use_case, series("1.2.3.1"), "invalid")
        assert "rejected because" not in body

    def test_lost_race_is_refused(
        self, signed_in: Client, use_case: UseCase, admin_user: User
    ) -> None:
        """A save made after someone else decided the series is refused."""
        other = Client()
        other.force_login(admin_user)
        first = series("1.2.3.1")
        decide(other, use_case, first)
        body = decide(signed_in, use_case, first, "invalid")
        assert "Not saved: root already reviewed this series (Valid)." in body
        assert Review.objects.count() == 1

    def test_rescan_while_reviewing_is_refused(
        self, signed_in: Client, use_case: UseCase
    ) -> None:
        """A save for content the reviewer did not see is refused."""
        body = decide(signed_in, use_case, series("1.2.3.1"), content_hash="old")
        assert "rescanned while you were reviewing" in body

    def test_changed_files_are_refused(
        self, signed_in: Client, use_case: UseCase, folder: Path
    ) -> None:
        """A first or last file that changed since the scan stops the save."""
        last = folder / "study-a" / "series-1" / "MR003.dcm"
        stat = last.stat()
        os.utime(last, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "changed since the last scan" in body
        assert not Review.objects.exists()

    def test_changed_series_needs_a_fresh_decision(
        self, signed_in: Client, use_case: UseCase, folder: Path
    ) -> None:
        """After a rescan finds new files, the old decision no longer counts."""
        decide(signed_in, use_case, series("1.2.3.1"))
        write_series(folder / "study-a" / "series-1", 4, series_uid="1.2.3.1")
        scan(folder)
        page = signed_in.get(review_url(use_case)).content.decode()
        assert "0 of 3 series decided" in page
        assert "changed since alice last reviewed it" in page
        latest = Review.objects.get()
        body = decide(signed_in, use_case, series("1.2.3.1"), seen_review_id=latest.pk)
        assert "1 of 3 series decided" in body

    def test_unordered_series_are_listed_and_skipped(
        self, signed_in: Client, use_case: UseCase, folder: Path
    ) -> None:
        """Series with an ordering error never come up next and cannot be saved."""
        folder_one = folder / "study-a" / "series-1"
        (folder_one / "MR003.dcm").rename(folder_one / "MRxx.dcm")
        scan(folder)
        page = signed_in.get(review_url(use_case)).content.decode()
        assert "1 series need fixing before review" in page
        assert f"<h2>{series('1.2.3.2')}</h2>" in page
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "Not saved: Cannot determine slice order" in body

    def test_scan_errors_block_the_source(
        self, signed_in: Client, use_case: UseCase, folder: Path
    ) -> None:
        """Blocking scan errors stop review and decisions for the whole source."""
        (folder / "broken.zip").write_bytes(b"not a zip")
        scan(folder)
        page = signed_in.get(review_url(use_case)).content.decode()
        assert "Scan errors block review" in page
        assert "<h2>" not in page
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "fix the source's scan errors" in body

    def test_missing_or_foreign_series_are_refused(
        self, signed_in: Client, use_case: UseCase, tmp_path: Path
    ) -> None:
        """Only present series of the use case's source can be decided."""
        Series.objects.filter(series_uid="9.1").update(
            detected_missing_at=timezone.now()
        )
        body = decide(signed_in, use_case, series("9.1"))
        assert "no longer in the source" in body
        other_folder = tmp_path / "other"
        write_series(other_folder / "study" / "series", 1, series_uid="5.5")
        scan(other_folder)
        body = decide(signed_in, use_case, series("5.5"))
        assert "does not belong to this use case's source" in body

    def test_unreadable_first_file_is_refused(
        self, signed_in: Client, use_case: UseCase, folder: Path
    ) -> None:
        """A first file that vanished stops the save before anything is written."""
        (folder / "study-a" / "series-1" / "MR001.dcm").unlink()
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "changed since the last scan" in body

    def test_read_failure_while_saving(
        self, signed_in: Client, use_case: UseCase, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A file that cannot be read while copying is reported, not saved."""

        def fail(*_: object) -> bytes:
            msg = "disk unavailable"
            raise OSError(msg)

        monkeypatch.setattr("pixl_validate.review_queue.read_dicom", fail)
        body = decide(signed_in, use_case, series("1.2.3.1"))
        assert "could not read the series' files: disk unavailable" in body

    def test_without_htmx_and_bad_input(
        self, signed_in: Client, use_case: UseCase
    ) -> None:
        """Plain form posts redirect with a message; a missing choice is refused."""
        body = decide(signed_in, use_case, series("1.2.3.1"), "maybe")
        assert "Choose Valid or Invalid." in body
        body = decide(signed_in, use_case, series("1.2.3.1"), htmx=False)
        assert "Saved" in body
        assert "<h1>DICOM PID review</h1>" in body


class TestIncludeExamples:
    """INCLUDE_EXAMPLES=false hides the included examples from the app."""

    def test_disabled_examples_disappear_and_come_back(
        self, signed_in: Client, settings: Settings, tmp_path: Path
    ) -> None:
        """An examples source goes missing, is hidden and its pages 404."""
        examples = tmp_path / "examples" / "patient-studies"
        write_series(examples / "study" / "series", 2)
        settings.EXAMPLES_DIR = tmp_path / "examples"
        assert "Included examples" in signed_in.get(reverse("home")).content.decode()
        source = Source.objects.get(label="Included examples")
        use_case = UseCase.objects.create(source=scan(examples), name="Demo")
        assert signed_in.get(review_url(use_case)).status_code == 200  # noqa: PLR2004

        settings.INCLUDE_EXAMPLES = False
        assert (
            "Included examples" not in signed_in.get(reverse("home")).content.decode()
        )
        source.refresh_from_db()
        assert source.detected_missing_at is not None
        assert signed_in.get(review_url(use_case)).status_code == 404  # noqa: PLR2004
        scan_url = reverse("scan", args=[source.pk])
        assert signed_in.post(scan_url).status_code == 404  # noqa: PLR2004
        again = reverse("review_series", args=[source.pk, series("1.2.3.4").pk])
        assert signed_in.get(again).status_code == 404  # noqa: PLR2004

        settings.INCLUDE_EXAMPLES = True
        assert "Included examples" in signed_in.get(reverse("home")).content.decode()
        assert signed_in.get(review_url(use_case)).status_code == 200  # noqa: PLR2004
