"""Runs the examples in the docstrings of the library."""

import doctest
import importlib.util
import pathlib

import pytest

import birches

_MODULES = sorted(path.stem for path in pathlib.Path(birches.__file__).parent.glob("[!_]*.py"))
# These need the extra "house", which the library alone does not install.
_HOUSE_MODULES = {"house", "parallel"}


@pytest.mark.parametrize("name", _MODULES)
def test_examples_work(name):
    if name in _HOUSE_MODULES and importlib.util.find_spec("ochre") is None:
        pytest.skip("needs OCHRE")
    result = doctest.testmod(importlib.import_module(f"birches.{name}"))
    assert result.failed == 0
