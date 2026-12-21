# Copyright (c) 2026 SAFEHR Data
"""
The Django admin: accounts and use cases are editable; the rest is read-only.

Scan results are written only by scanning, and reviews are an append-only log.
"""

from typing import TYPE_CHECKING

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.forms import ModelForm
from django.http import HttpRequest

from pixl_validate.models import (
    Instance,
    Purge,
    Review,
    ScanIssue,
    Series,
    Source,
    Study,
    UseCase,
    User,
)

# ModelAdmin is generic only in the type stubs, not at runtime.
if TYPE_CHECKING:
    UseCaseAdminBase = admin.ModelAdmin[UseCase]
else:
    UseCaseAdminBase = admin.ModelAdmin


class ReadOnlyAdmin(admin.ModelAdmin):
    """Viewable in the admin, never added, changed or deleted by hand."""

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: ARG002
        """Refuse adding rows."""
        return False

    def has_change_permission(
        self,
        request: HttpRequest,  # noqa: ARG002
        obj: object = None,  # noqa: ARG002
    ) -> bool:
        """Refuse changing rows."""
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,  # noqa: ARG002
        obj: object = None,  # noqa: ARG002
    ) -> bool:
        """Refuse deleting rows."""
        return False


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Require an email when creating a reviewer."""

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "email", "password1", "password2"),
            },
        ),
    )


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    """Sources and their scan status."""

    list_display = (
        "label",
        "path",
        "scan_status",
        "last_scanned_at",
        "detected_missing_at",
    )
    readonly_fields = (
        "scan_status",
        "scan_started_at",
        "last_scanned_at",
        "scan_error",
        "files_total",
        "files_scanned",
        "detected_missing_at",
    )
    search_fields = ("label", "path")


@admin.register(Study)
class StudyAdmin(ReadOnlyAdmin):
    """Studies found by scanning."""

    list_display = ("path", "study_uid", "source", "detected_missing_at")
    list_filter = ("source",)
    search_fields = ("path", "study_uid")


@admin.register(Series)
class SeriesAdmin(ReadOnlyAdmin):
    """Series found by scanning."""

    list_display = (
        "__str__",
        "modality",
        "instance_count",
        "study",
        "detected_missing_at",
    )
    list_filter = ("modality", "study__source")
    search_fields = ("path", "series_uid", "series_description")


@admin.register(Instance)
class InstanceAdmin(ReadOnlyAdmin):
    """Instances found by scanning."""

    list_display = ("path", "instance_number", "is_first", "is_last", "series")
    search_fields = ("path", "sop_instance_uid")


@admin.register(ScanIssue)
class ScanIssueAdmin(ReadOnlyAdmin):
    """Files the last scan could not read."""

    list_display = ("severity", "path", "message", "series", "source")
    list_filter = ("severity", "source")


@admin.register(UseCase)
class UseCaseAdmin(UseCaseAdminBase):
    """Name and describe why each source is reviewed."""

    list_display = ("name", "source", "created_by", "created_at")
    readonly_fields = ("created_by", "created_at")
    search_fields = ("name",)

    def save_model(
        self,
        request: HttpRequest,
        obj: UseCase,
        form: ModelForm,
        change: bool,  # noqa: FBT001 - Django's signature.
    ) -> None:
        """Record who created the use case."""
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Review)
class ReviewAdmin(ReadOnlyAdmin):
    """The append-only review log."""

    list_display = ("created_at", "reviewer", "use_case", "series", "accepted")
    list_filter = ("accepted", "use_case")
    search_fields = ("series__path", "reviewer__username", "notes")


@admin.register(Purge)
class PurgeAdmin(ReadOnlyAdmin):
    """Records of use cases whose reviews staff deleted."""

    list_display = ("purged_at", "purged_by", "use_case_name", "source_label")
