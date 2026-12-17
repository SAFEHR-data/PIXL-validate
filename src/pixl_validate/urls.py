# Copyright (c) 2026 SAFEHR Data
"""URL routes."""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from pixl_validate import views
from pixl_validate.forms import LoginForm

urlpatterns = [
    path("", views.setup, name="home"),
    path("sources/<int:source_id>/scan/", views.scan, name="scan"),
    path("sources/<int:source_id>/status/", views.source_status, name="source_status"),
    path("sources/<int:source_id>/use-case/", views.save_use_case, name="use_case"),
    path("review/<int:source_id>/", views.review, name="review"),
    path(
        "review/<int:source_id>/series/<int:series_id>/again/",
        views.review_series,
        name="review_series",
    ),
    path("summary/", views.summary, name="summary"),
    path("summary/reviews.csv", views.export_csv, name="export_csv"),
    path("summary/reviews.parquet", views.export_parquet, name="export_parquet"),
    path("summary/purge/<int:use_case_id>/", views.purge, name="purge"),
    path(
        "review/<int:source_id>/series/<int:series_id>/",
        views.decide,
        name="decide",
    ),
    path("series/<int:series_id>/<str:position>.png", views.frame, name="frame"),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            authentication_form=LoginForm, redirect_authenticated_user=True
        ),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "accounts/password/",
        auth_views.PasswordChangeView.as_view(),
        name="password_change",
    ),
    path(
        "accounts/password/done/",
        auth_views.PasswordChangeDoneView.as_view(),
        name="password_change_done",
    ),
    # One login page for everyone: staff reach the admin through it too.
    path(
        "admin/login/",
        RedirectView.as_view(url=reverse_lazy("login"), query_string=True),
    ),
    path("admin/", admin.site.urls),
]
