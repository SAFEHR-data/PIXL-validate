#!/usr/bin/env python
# Copyright (c) 2026 SAFEHR Data
"""Run Django administrative commands for PIXL Validate."""

import os
import sys

from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pixl_validate.settings")
    execute_from_command_line(sys.argv)
