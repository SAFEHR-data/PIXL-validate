# Copyright (c) 2026 SAFEHR Data
"""The audit Summary page, decision log exports, Review again and purging."""

import csv
import html
from collections.abc import Callable, Iterable
from http import HTTPStatus
from io import BytesIO, StringIO
from pathlib import Path
from typing import cast

import pyarrow.parquet as pq
import pytest
from django.http import StreamingHttpResponse
from django.test import Client
from django.urls import reverse

from pixl_validate.models import Purge, Review, Series, Source, UseCase, User
from tests.web.helpers import decide, scan, series, write_series

pytestmark = pytest.mark.django_db


def streamed(response: object) -> bytes:
    """Collect a streaming response's body."""
    content = cast("StreamingHttpResponse", response).streaming_content
    return b"".join(cast("Iterable[bytes]", content))


def page(client: Client, **filters: str) -> str:
    """Render the Summary page with filters."""
    response = client.get(reverse("summary"), filters)
    return " ".join(html.unescape(response.content.decode()).split())


@pytest.fixture
def decided(signed_in: Client, use_case: UseCase) -> UseCase:
    """Decide study-a: series 1 Valid, series 2 Invalid; study-b stays undecided."""
    decide(signed_in, use_case, series("1.2.3.1"), "valid")
    decide(signed_in, use_case, series("1.2.3.2"), "invalid")
    return use_case


class TestSummaryPage:
    """Every present series' current status, per use case."""

    def test_empty(self, signed_in: Client) -> None:
        """Without use cases the page points to Sources."""
        assert "No use cases yet" in page(signed_in)

    def test_counts_statuses_and_rejected_studies(
        self, signed_in: Client, decided: UseCase
    ) -> None:
        """Counts cover all series; rejected studies are called out."""
        body = page(signed_in)
        assert (
            "1 valid · 1 invalid · 0 changed since review · 1 not reviewed · "
            "50.0% of decided series valid"
        ) in body
        assert "Study study-a rejected because of series" in body
        assert body.count("Review again") == 2  # noqa: PLR2004
        assert "Not reviewed" in body
        assert decided.name in body

    @pytest.mark.usefixtures("decided")
    def test_changed_series_show_as_stale(
        self, signed_in: Client, folder: Path
    ) -> None:
        """A rescan that changes a decided series makes its decision stale."""
        write_series(folder / "study-a" / "series-1", 4, series_uid="1.2.3.1")
        scan(folder)
        body = page(signed_in)
        assert (
            "0 valid · 1 invalid · 1 changed since review · 1 not reviewed · "
            "0.0% of decided series valid"
        ) in body
        assert "Changed since review" in body

    def test_filters(
        self, signed_in: Client, decided: UseCase, tmp_path: Path, admin_user: User
    ) -> None:
        """Rows narrow by use case, status and reviewer; counts stay whole."""
        other = tmp_path / "other"
        write_series(other / "study" / "series", 1, series_uid="7.7")
        UseCase.objects.create(source=scan(other), name="Other audit")
        assert "<h2>Other audit</h2>" in page(signed_in)
        assert "— of decided series valid" in page(signed_in)
        assert "<h2>Other audit</h2>" not in page(signed_in, use_case=str(decided.pk))

        body = page(signed_in, status="invalid")
        assert body.count("Review again") == 1
        assert str(series("1.2.3.2")) in body
        assert "No series match these filters." in body  # the other use case

        assert page(signed_in, status="bogus").count("Review again") == 2  # noqa: PLR2004
        assert page(signed_in, reviewer="alice").count("Review again") == 2  # noqa: PLR2004
        assert page(signed_in, reviewer=admin_user.username).count("Review again") == 0


class TestReviewAgain:
    """Correcting a decision from Summary."""

    def test_review_again_replaces_the_current_decision(
        self, signed_in: Client, decided: UseCase
    ) -> None:
        """The series opens out of order; a new decision becomes current."""
        target = series("1.2.3.2")
        url = reverse("review_series", args=[decided.source_id, target.pk])
        body = " ".join(html.unescape(signed_in.get(url).content.decode()).split())
        assert "Current decision: Invalid by alice" in body
        assert f"<h2>{target}</h2>" in body
        previous = Review.objects.filter(series=target).get()
        response = decide(
            signed_in, decided, target, "valid", seen_review_id=previous.pk
        )
        assert "Saved" in response
        assert Review.objects.filter(series=target).count() == 2  # noqa: PLR2004
        assert "rejected because" not in page(signed_in)

    def test_undecidable_or_missing_series(
        self, signed_in: Client, decided: UseCase, folder: Path
    ) -> None:
        """Unordered series go back to Summary; missing ones are not found."""
        folder_one = folder / "study-a" / "series-1"
        (folder_one / "MR003.dcm").rename(folder_one / "MRxx.dcm")
        scan(folder)
        target = series("1.2.3.1")
        url = reverse("review_series", args=[decided.source_id, target.pk])
        response = signed_in.get(url, follow=True)
        assert "cannot be reviewed until it is fixed" in html.unescape(
            response.content.decode()
        )
        Series.objects.filter(pk=target.pk).update(
            detected_missing_at="2026-01-01T00:00Z"
        )
        assert signed_in.get(url).status_code == HTTPStatus.NOT_FOUND


class TestExports:
    """The full decision log as CSV and Parquet."""

    def correct(self, client: Client, use_case: UseCase) -> None:
        """Replace series 1.2.3.2's decision so the log holds a superseded row."""
        target = series("1.2.3.2")
        previous = Review.objects.get(series=target)
        decide(client, use_case, target, "valid", seen_review_id=previous.pk)

    def test_csv_marks_current_decisions(
        self, signed_in: Client, decided: UseCase
    ) -> None:
        """Every review is exported, oldest first; superseded ones aren't current."""
        self.correct(signed_in, decided)
        response = signed_in.get(reverse("export_csv"))
        assert response["Content-Type"] == "text/csv"
        content = streamed(response).decode()
        rows = list(csv.DictReader(StringIO(content)))
        assert [row["decision"] for row in rows] == ["Valid", "Invalid", "Valid"]
        assert [row["current"] for row in rows] == ["True", "False", "True"]
        assert rows[0]["reviewer"] == "alice"
        assert rows[0]["series_instance_uid"] == "1.2.3.1"
        assert rows[0]["use_case"] == "Audit"
        assert len(rows[0]["reviewed_copy_sha256"]) == 64  # noqa: PLR2004

    def test_exports_follow_the_use_case_filter(
        self, signed_in: Client, decided: UseCase, tmp_path: Path
    ) -> None:
        """With a use case selected, only its reviews are exported."""
        other = tmp_path / "other"
        write_series(other / "study" / "series", 1, series_uid="7.7")
        other_case = UseCase.objects.create(source=scan(other), name="Other")
        decide(signed_in, other_case, series("7.7"))
        everything = streamed(signed_in.get(reverse("export_csv")))
        filtered = streamed(
            signed_in.get(reverse("export_csv"), {"use_case": decided.pk})
        )
        assert everything.count(b"\n") == 4  # noqa: PLR2004
        assert filtered.count(b"\n") == 3  # noqa: PLR2004
        assert b"Other" not in filtered

    def test_empty_parquet_export(self, signed_in: Client) -> None:
        """An empty log still exports a valid Parquet file with every column."""
        response = signed_in.get(reverse("export_parquet"))
        table = pq.read_table(BytesIO(streamed(response)))
        assert (table.num_rows, len(table.columns)) == (0, 20)

    def test_parquet_is_typed_and_batched(
        self,
        signed_in: Client,
        decided: UseCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Parquet keeps the same columns, with typed id and current flag."""
        monkeypatch.setattr("pixl_validate.views.PARQUET_BATCH", 2)
        self.correct(signed_in, decided)
        response = signed_in.get(reverse("export_parquet"), {"use_case": decided.pk})
        table = pq.read_table(BytesIO(streamed(response)))
        assert table.num_rows == 3  # noqa: PLR2004
        assert table.column("current").to_pylist() == [True, False, True]
        assert str(table.schema.field("review_id").type) == "int64"
        assert response["Content-Disposition"].endswith('"pixl-reviews.parquet"')


class TestPurge:
    """Staff deleting one use case's reviews."""

    def test_reviewers_cannot_purge(self, signed_in: Client, decided: UseCase) -> None:
        """Only staff may delete reviews."""
        url = reverse("purge", args=[decided.pk])
        assert (
            signed_in.post(url, {"confirm": "Audit"}).status_code
            == HTTPStatus.FORBIDDEN
        )
        assert "Delete this use case's reviews" not in page(signed_in)
        assert Review.objects.count() == 2  # noqa: PLR2004

    def test_purge_needs_the_exact_name(
        self, client: Client, decided: UseCase, admin_user: User
    ) -> None:
        """A wrong confirmation deletes nothing."""
        client.force_login(admin_user)
        response = client.post(
            reverse("purge", args=[decided.pk]), {"confirm": "audit"}, follow=True
        )
        assert "Type the use case name “Audit” exactly" in html.unescape(
            response.content.decode()
        )
        assert Review.objects.count() == 2  # noqa: PLR2004

    def test_purge_deletes_reviews_copies_and_use_case(
        self,
        client: Client,
        decided: UseCase,
        admin_user: User,
        media_root: Path,
        django_capture_on_commit_callbacks: Callable,
    ) -> None:
        """Reviews, copies and the use case go; a Purge record stays."""
        copies = [
            Path(media_root) / review.reviewed_copy.name
            for review in Review.objects.all()
        ]
        assert all(path.exists() for path in copies)
        client.force_login(admin_user)
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(
                reverse("purge", args=[decided.pk]), {"confirm": " Audit "}, follow=True
            )
        body = html.unescape(response.content.decode())
        assert "Deleted 2 reviews of Audit (extract) purged by root." in body
        assert "Deleted reviews" in body
        assert not Review.objects.exists()
        assert not UseCase.objects.exists()
        assert not any(path.exists() for path in copies)
        assert Source.objects.filter(label="extract").exists()
        assert Series.objects.count() == 3  # noqa: PLR2004
        record = Purge.objects.get()
        assert (record.purged_by, record.use_case_name, record.review_count) == (
            admin_user,
            "Audit",
            2,
        )
