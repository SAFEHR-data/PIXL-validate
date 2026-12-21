# Copyright (c) 2026 SAFEHR Data
"""Edge cases of DICOM frame counting and integer values."""

from unittest.mock import patch

import pytest
from pydicom.dataset import Dataset

from dicom.extract_data import _frame_count
from dicom.series import _integer_value


def test_invalid_number_of_frames() -> None:
    """Reject nonnumeric and nonpositive frame counts."""
    dataset = Dataset()
    with (
        patch.object(Dataset, "get", return_value="bad"),
        pytest.raises(ValueError, match="Invalid NumberOfFrames: 'bad'"),
    ):
        _frame_count(dataset)
    with (
        patch.object(Dataset, "get", return_value=0),
        pytest.raises(ValueError, match="Invalid NumberOfFrames: 0"),
    ):
        _frame_count(dataset)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("3", 3), (4.0, 4), ("1.5", None), ("nan", None), ("abc", None), (None, None)],
)
def test_integer_value(value: object, expected: int | None) -> None:
    """Accept whole numbers only, rejecting fractions, NaN, text and None."""
    assert _integer_value(value) == expected
