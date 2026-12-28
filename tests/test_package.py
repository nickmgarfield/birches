"""Tests that the models work as an installed library, where only the model folder and its dependencies exist."""

import pathlib
import subprocess
import sys

import birches

_REPO_DIR = pathlib.Path(__file__).parents[1]


def _run_without(modules: list[str], program: str) -> str:
    """Runs a program in a process where some modules cannot be imported, and returns what it prints."""
    # A process of its own, because this one has imported the modules already.
    block = f"import sys\nsys.modules.update(dict.fromkeys({modules}))\n"
    result = subprocess.run(
        [sys.executable, "-c", block + program], check=True, cwd=_REPO_DIR, capture_output=True, text=True
    )
    return result.stdout


def test_equipment_needs_only_numpy_and_scipy():
    program = "import birches; print(birches.HeatPump(24_000).run_at_load(12_000, 17).power_kw)"
    power_kw = float(_run_without(["ochre", "pandas", "pvlib", "pyarrow", "threadpoolctl", "sklearn"], program))
    assert power_kw == float(birches.HeatPump(24_000).run_at_load(12_000, 17).power_kw)


def test_missing_simulator_is_explained():
    program = """
try:
    import birches.house
except ModuleNotFoundError as error:
    print(error)
"""
    message = _run_without(["ochre"], program)
    assert "ochre" in message
    assert "'house' extra" in message


def test_package_holds_its_data():
    assert pathlib.Path(birches.__file__).with_name("r410a.json").exists()
