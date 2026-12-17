# Copyright (c) 2026 SAFEHR Data
"""Setup and review pages."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from pydicom.errors import InvalidDicomError

from dicom.extract_data import DicomPreviewError, metadata_rows
from pixl_validate.models import Instance, ScanIssue, Series, Source, UseCase, User
from pixl_validate.previews import frame_png, read_instance
from pixl_validate.review_queue import (
    DecisionRefusedError,
    QueueState,
    queue_state,
    record_decision,
)
from pixl_validate.scanning import ScanInProgressError, discover_sources
from pixl_validate.tasks import enqueue_scan

READ_ERRORS = (OSError, ValueError, InvalidDicomError, DicomPreviewError)
USE_CASE_MAX_LENGTH = 200


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


def _current_user(request: HttpRequest) -> User:
    """Return the signed-in user; every view here requires sign-in."""
    user = request.user
    if not isinstance(user, User):  # pragma: no cover - login_required guards this.
        raise Http404
    return user


@login_required
def setup(request: HttpRequest) -> HttpResponse:
    """List sources with their scan status and use case, discovering new ones."""
    discover_sources()
    sources = Source.objects.filter(missing_since__isnull=True).order_by("label")
    rows = [_source_row(source) for source in sources]
    return render(request, "setup.html", {"rows": rows})


def _source_row(source: Source) -> dict:
    """Template context for one row of the Setup table."""
    use_case = UseCase.objects.filter(source=source).first()
    issues = source.issues.values_list("severity", flat=True)
    return {
        "source": source,
        "use_case": use_case,
        "errors": sum(1 for severity in issues if severity == ScanIssue.Severity.ERROR),
        "warnings": sum(
            1 for severity in issues if severity == ScanIssue.Severity.WARNING
        ),
        "scanning": source.scan_status
        in {Source.ScanStatus.QUEUED, Source.ScanStatus.RUNNING},
        "reviewable": use_case is not None
        and source.scan_status == Source.ScanStatus.DONE,
    }


@login_required
def source_status(request: HttpRequest, source_id: int) -> HttpResponse:
    """One Setup row; polled while a scan is queued or running."""
    source = get_object_or_404(Source, pk=source_id)
    return render(request, "_source_row.html", {"row": _source_row(source)})


@login_required
@require_POST
def scan(request: HttpRequest, source_id: int) -> HttpResponse:
    """Queue a scan of a source for the worker."""
    source = get_object_or_404(Source, pk=source_id)
    notice = None
    try:
        source = enqueue_scan(source)
    except ScanInProgressError as exc:
        notice = str(exc)
    if _is_htmx(request):
        row = _source_row(Source.objects.get(pk=source.pk))
        return render(request, "_source_row.html", {"row": row, "notice": notice})
    if notice:
        messages.warning(request, notice)
    return redirect("home")


@login_required
@require_POST
def save_use_case(request: HttpRequest, source_id: int) -> HttpResponse:
    """Create or rename a source's use case."""
    source = get_object_or_404(Source, pk=source_id)
    name = request.POST.get("name", "").strip()
    if not name or len(name) > USE_CASE_MAX_LENGTH:
        messages.error(
            request, f"A use case name of 1-{USE_CASE_MAX_LENGTH} characters is needed."
        )
        return redirect("home")
    use_case = UseCase.objects.filter(source=source).first()
    if use_case is None:
        UseCase.objects.create(
            source=source, name=name, created_by=_current_user(request)
        )
        messages.success(request, f"Use case “{name}” created for {source.label}.")
    elif use_case.name != name:
        use_case.name = name
        use_case.save(update_fields=["name"])
        messages.success(request, f"Use case renamed to “{name}”.")
    return redirect("home")


@login_required
def review(request: HttpRequest, source_id: int) -> HttpResponse:
    """Show the next series of the source's queue."""
    source = get_object_or_404(Source, pk=source_id)
    use_case = UseCase.objects.filter(source=source).first()
    if use_case is None:
        messages.info(request, f"Give {source.label} a use case before reviewing it.")
        return redirect("home")
    return render(request, "review.html", _review_context(queue_state(use_case)))


def _review_context(state: QueueState, notice: tuple[str, str] | None = None) -> dict:
    """Context for the review page body: progress, banners and the panel."""
    context: dict = {"state": state, "notice": notice}
    series = state.next_series
    if series is None:
        return context
    ends = list(series.instances.select_related("series__study__source"))
    first = next(instance for instance in ends if instance.is_first)
    last = next(instance for instance in ends if instance.is_last)
    try:
        context["metadata"] = metadata_rows(read_instance(first, pixels=False))
        context["has_first"] = frame_png(first, last=False) is not None
        context["has_last"] = frame_png(last, last=True) is not None
    except READ_ERRORS as exc:
        context["read_error"] = str(exc)
    context["series_warnings"] = series.issues.filter(
        severity=ScanIssue.Severity.WARNING
    )
    return context


@login_required
@require_POST
def decide(request: HttpRequest, source_id: int, series_id: int) -> HttpResponse:
    """Record a Valid or Invalid decision, then show the next series."""
    source = get_object_or_404(Source, pk=source_id)
    use_case = get_object_or_404(UseCase, source=source)
    series = get_object_or_404(Series.objects.select_related("study"), pk=series_id)
    decision = request.POST.get("decision")
    seen_review = request.POST.get("seen_review_id", "")
    notice: tuple[str, str]
    if decision not in {"valid", "invalid"}:
        notice = ("error", "Choose Valid or Invalid.")
    else:
        try:
            record_decision(
                series=series,
                use_case=use_case,
                reviewer=_current_user(request),
                accepted=decision == "valid",
                notes=request.POST.get("notes", ""),
                seen_content_hash=request.POST.get("content_hash", ""),
                seen_review_id=int(seen_review) if seen_review.isdigit() else None,
            )
        except DecisionRefusedError as exc:
            notice = ("error", str(exc))
        except READ_ERRORS as exc:
            notice = ("error", f"Not saved: could not read the series' files: {exc}")
        else:
            verdict = (
                "Valid: no PID found" if decision == "valid" else "Invalid: PID found"
            )
            notice = (
                "success" if decision == "valid" else "warning",
                f"Saved {series}: {verdict}.",
            )
    state = queue_state(use_case)
    if _is_htmx(request):
        return render(request, "_review_body.html", _review_context(state, notice))
    getattr(messages, notice[0])(request, notice[1])
    return redirect(reverse("review", args=[source.pk]))


@login_required
def frame(request: HttpRequest, series_id: int, position: str) -> HttpResponse:  # noqa: ARG001
    """Serve the first or last frame of a series as a full-resolution PNG."""
    if position not in {"first", "last"}:
        raise Http404
    last = position == "last"
    instance = get_object_or_404(
        Instance.objects.select_related("series__study__source"),
        series_id=series_id,
        **({"is_last": True} if last else {"is_first": True}),
    )
    try:
        png = frame_png(instance, last=last)
    except READ_ERRORS as exc:
        raise Http404(str(exc)) from exc
    if png is None:
        raise Http404
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = "private, max-age=300"
    return response
