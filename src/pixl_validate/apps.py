# Copyright (c) 2026 SAFEHR Data
"""Django app configuration."""

from django.apps import AppConfig


class PixlValidateConfig(AppConfig):
    """Accounts, scanned DICOM sources and review decisions."""

    name = "pixl_validate"
    verbose_name = "PIXL Validate"
