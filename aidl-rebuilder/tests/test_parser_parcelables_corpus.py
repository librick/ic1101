"""Checks against the smali tree produced by apk-rebuilder.

Skipped when that tree is not present.
"""

from pathlib import Path

import pytest

from file_finder import file_finder_parcelables
from parser_parcelables import _scan_write_to_parcel
from parser_smali import parse_field_generic_types
from utils import read_file_lines

_CORPUS_DIR = Path(__file__).resolve().parents[2] / "apk-rebuilder" / "output"
_SMALI_DIRS = [
    _CORPUS_DIR / "vendor-app-smali",
    _CORPUS_DIR / "vendor-framework-smali",
    _CORPUS_DIR / "system-framework-smali",
]

pytestmark = pytest.mark.skipif(
    not all(smali_dir.is_dir() for smali_dir in _SMALI_DIRS),
    reason=f"apk-rebuilder smali output not found under {_CORPUS_DIR}",
)


def test_every_parcel_write_is_listed_or_explained():
    """No vendor Parcelable writes a value to the Parcel that the parser cannot account for."""
    paths = file_finder_parcelables(*(str(smali_dir) for smali_dir in _SMALI_DIRS)).find()
    assert paths

    unexplained = []
    for path in paths:
        lines = read_file_lines(path)
        _, unlisted = _scan_write_to_parcel(lines, parse_field_generic_types(lines), {})
        unexplained.extend(
            f"{path}:{write.line_index + 1}: {write.parcel_method}"
            for write in unlisted
            if write.reason == "unexplained"
        )

    assert unexplained == []
