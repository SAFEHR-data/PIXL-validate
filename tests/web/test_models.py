# Copyright (c) 2026 SAFEHR Data
"""Ingest and review models, the append-only log and the admin site."""

import importlib
from collections.abc import Callable
from datetime import timedelta
from http import HTTPStatus

import pytest
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from pixl_validate.models import (
    AppendOnlyError,
    Instance,
    Review,
    ScanIssue,
    Series,
    Source,
    UseCase,
    User,
)


def test_ingest_model_labels(series: Series) -> None:
    """Rows display in a form an admin recognises."""
    study = series.study
    assert str(study.source) == "extract"
    assert str(study) == "study.zip"
    assert str(series) == "2 AX T1"
    assert str(series.instances.first()) == "study.zip/series/0001.dcm"
    issue = ScanIssue.objects.create(
        source=study.source, severity="error", path="bad.dcm", message="Not DICOM"
    )
    assert str(issue) == "Error: bad.dcm: Not DICOM"
    general = ScanIssue.objects.create(
        source=study.source, severity="warning", message="UID split"
    )
    assert str(general) == "Warning: UID split"
    series.series_number = series.series_description = ""
    assert str(series) == "study.zip/series"


def test_only_first_and_last_instances_are_stored(series: Series) -> None:
    """A series stores one first and one last instance, and nothing between."""
    first, last = series.instances.all()
    assert (first.is_first, last.is_last) == (True, True)
    for fields in (
        {"path": "second-first.dcm", "is_first": True},
        {"path": "second-last.dcm", "is_last": True},
        {"path": "middle.dcm"},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            Instance.objects.create(series=series, **fields)


def test_single_instance_series_is_first_and_last(series: Series) -> None:
    """One row can be both the first and the last instance."""
    single = Series.objects.create(
        study=series.study, series_uid="9.8", path="single", content_hash="d" * 64
    )
    Instance.objects.create(series=single, path="only.dcm", is_first=True, is_last=True)
    assert single.instances.get().is_last


@pytest.mark.django_db
def test_new_source_is_not_scanned() -> None:
    """A source starts in the not-scanned state."""
    source = Source.objects.create(path="/data", label="data")
    assert source.scan_status == Source.ScanStatus.NEW


def test_review_label_and_copy(make_review: Callable, stroke_use_case: UseCase) -> None:
    """A review stores its file copy and summarises its decision."""
    review = make_review(accepted=False)
    assert str(review) == "Invalid: 2 AX T1 (Stroke audit)"
    assert review.reviewed_copy.read() == b"DICM"
    assert str(stroke_use_case) == "Stroke audit"


def test_reviews_are_append_only(make_review: Callable) -> None:
    """Saved reviews cannot be changed or deleted, singly or in bulk."""
    review = make_review()
    review.notes = "changed"
    with pytest.raises(AppendOnlyError):
        review.save()
    with pytest.raises(AppendOnlyError):
        review.delete()
    with pytest.raises(AppendOnlyError):
        Review.objects.update(notes="changed")
    with pytest.raises(AppendOnlyError):
        Review.objects.all().delete()
    assert Review.objects.get().notes == ""


def test_current_decision_is_the_newest_review(
    make_review: Callable, series: Series, reviewer: User
) -> None:
    """Only the newest review of each series and use case counts."""
    now = timezone.now()
    make_review(accepted=False, created_at=now - timedelta(hours=1))
    newest = make_review(accepted=True, created_at=now)
    other_series = Series.objects.create(
        study=series.study, series_uid="9.9", path="other", content_hash="c" * 64
    )
    other = make_review(series=other_series, reviewer=reviewer)
    assert set(Review.objects.current()) == {newest, other}


def test_reviewers_with_reviews_cannot_be_deleted(
    make_review: Callable, reviewer: User
) -> None:
    """Deleting a reviewer would orphan the audit log, so it is refused."""
    make_review()
    with pytest.raises(Exception, match="protected"):
        reviewer.delete()


def test_admin_edit_preserves_original_creator(
    client: Client, admin_user: User, series: Series
) -> None:
    """An admin editing another admin's use case doesn't change `created_by` value."""
    client.force_login(admin_user)
    response = client.post(
        reverse("admin:pixl_validate_usecase_add"),
        {"source": series.study.source.pk, "name": "Audit", "description": ""},
    )
    assert response.status_code == HTTPStatus.FOUND
    use_case = UseCase.objects.get()
    assert use_case.created_by == admin_user
    other = User.objects.create_superuser("other", "other@example.org", "x")
    client.force_login(other)
    client.post(
        reverse("admin:pixl_validate_usecase_change", args=[use_case.pk]),
        {"source": use_case.source_id, "name": "Renamed", "description": ""},
    )
    use_case.refresh_from_db()
    assert (use_case.name, use_case.created_by) == ("Renamed", admin_user)


@pytest.mark.parametrize(
    "model",
    [
        "pixl_validate_source",
        "pixl_validate_study",
        "pixl_validate_series",
        "pixl_validate_instance",
        "pixl_validate_scanissue",
        "pixl_validate_usecase",
        "pixl_validate_review",
        "pixl_validate_user",
        "pixl_validate_purge",
    ],
)
def test_admin_changelists_load(
    client: Client,
    admin_user: User,
    make_review: Callable,
    model: str,
) -> None:
    """Every admin list page renders with data in it."""
    make_review()
    client.force_login(admin_user)
    assert client.get(reverse(f"admin:{model}_changelist")).status_code == HTTPStatus.OK


def test_scanned_rows_and_reviews_are_read_only_in_admin(
    client: Client, admin_user: User, make_review: Callable
) -> None:
    """The admin offers no way to add, change or delete reviews or scan results."""
    review = make_review()
    client.force_login(admin_user)
    assert (
        client.get(reverse("admin:pixl_validate_review_add")).status_code
        == HTTPStatus.FORBIDDEN
    )
    assert (
        client.get(reverse("admin:pixl_validate_series_add")).status_code
        == HTTPStatus.FORBIDDEN
    )
    delete = reverse("admin:pixl_validate_review_delete", args=[review.pk])
    assert client.post(delete, {"post": "yes"}).status_code == HTTPStatus.FORBIDDEN
    change = reverse("admin:pixl_validate_review_change", args=[review.pk])
    assert client.post(change, {"notes": "edited"}).status_code == HTTPStatus.FORBIDDEN
    assert Review.objects.get().notes == ""


def test_wsgi_application_loads() -> None:
    """The WSGI module builds an application for gunicorn."""
    wsgi = importlib.import_module("pixl_validate.wsgi")
    assert callable(wsgi.application)
