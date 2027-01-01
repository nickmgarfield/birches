"""Runs the examples in the docstrings and the guides of the library."""

import doctest
import importlib.util
import pathlib
import re

import pytest

import birches

_ROOT = pathlib.Path(birches.__file__).parent
_MODULES = sorted(
    ".".join(("birches", *path.relative_to(_ROOT).with_suffix("").parts))
    for path in _ROOT.rglob("*.py")
    if path.name != "__init__.py"
)
# These need the extra "house", which the library alone does not install.
_HOUSE_MODULES = {"birches.common.parallel"} | {
    name
    for name in _MODULES
    if name.startswith("birches.house.")
    and name
    not in ("birches.house.building", "birches.house.geometry", "birches.house.insulation", "birches.house.drafts")
}


@pytest.mark.parametrize("name", _MODULES)
def test_examples_work(name):
    if name in _HOUSE_MODULES and importlib.util.find_spec("ochre") is None:
        pytest.skip("needs OCHRE")
    result = doctest.testmod(importlib.import_module(name))
    assert result.failed == 0


@pytest.mark.parametrize("path", ["README.md", "birches/README.md"])
def test_guide_examples_work(path):
    examples = re.findall(r"```python\n(.*?)```", (_ROOT.parent / path).read_text(), re.DOTALL)
    assert examples
    for example in examples:
        exec(example, {})
