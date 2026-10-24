# Copyright (c) 2026 SAFEHR Data
"""Extract data from DICOM files."""

import logging

import pydicom
from pydicom import data

logger = logging.getLogger(__name__)

dataset_name = "MR-SIEMENS-DICOM-WithOverlays.dcm"
dataset_path = data.get_testdata_file(
    dataset_name, download=True,
)
if not isinstance(dataset_path, str):
    raise FileNotFoundError(dataset_name)

dataset = pydicom.dcmread(dataset_path)

logger.info("Dataset: %s", dataset_name)
logger.info("Dataset path: %s", dataset_path)
logger.info("Dataset: %s", dataset)
