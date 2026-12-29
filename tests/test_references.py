"""Tests that the sources of the data and the papers are written down."""

import re

import pytest

from studies import DATA_DIR

_REFERENCES = (DATA_DIR / "references.md").read_text()
_PAPERS = sorted((DATA_DIR.parent / "docs").glob("*-model.md"))


def test_every_data_file_has_a_source():
    named = set(re.findall(r"`([\w.]+\.csv)`", _REFERENCES))
    assert {file.name for file in DATA_DIR.glob("*.csv")} <= named


def test_references_are_numbered_in_order():
    numbers = [int(number) for number in re.findall(r"^(\d+)\. ", _REFERENCES, re.MULTILINE)]
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.mark.parametrize("paper", _PAPERS, ids=lambda paper: paper.stem)
def test_papers_number_references_in_order_of_citation(paper):
    text, references = paper.read_text().split("## References\n")
    listed = [int(number) for number in re.findall(r"^(\d+)\. ", references, re.MULTILINE)]
    cited = []
    for group in re.findall(r"\[(\d+(?:, \d+|–\d+)*)\](?!\()", text):
        for part in group.split(", "):
            first, _, last = part.partition("–")
            cited.extend(range(int(first), int(last or first) + 1))
    assert list(dict.fromkeys(cited)) == listed == list(range(1, len(listed) + 1))
