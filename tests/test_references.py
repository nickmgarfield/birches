"""Tests that the sources of the data are written down."""

import re

from studies import DATA_DIR

_REFERENCES = (DATA_DIR / "references.md").read_text()


def test_every_data_file_has_a_source():
    named = set(re.findall(r"`([\w.]+\.csv)`", _REFERENCES))
    assert {file.name for file in DATA_DIR.glob("*.csv")} <= named


def test_references_are_numbered_in_order():
    numbers = [int(number) for number in re.findall(r"^(\d+)\. ", _REFERENCES, re.MULTILINE)]
    assert numbers == list(range(1, len(numbers) + 1))
