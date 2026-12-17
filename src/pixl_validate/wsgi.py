# Copyright (c) 2026 SAFEHR Data
"""WSGI entry point, served by gunicorn in production."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pixl_validate.settings")

application = get_wsgi_application()
