"""Tests of the programs in examples/."""

import pathlib
import runpy
import subprocess
import sys

import numpy as np
import pytest

from studies import load_table

_PATH = pathlib.Path(__file__).parents[1] / "examples" / "compare_heaters.py"
_EXAMPLE = runpy.run_path(str(_PATH))
_OUTAGE_PATH = _PATH.with_name("ride_out_outage.py")
_OUTAGE = runpy.run_path(str(_OUTAGE_PATH))


def test_comparison_agrees_with_the_paper():
    # Table 2 of docs/emissions-model.md, in lb of equivalent CO2.
    published = {
        "Ductless heat pumps": 3_200, "Central heat pump": 4_300, "Natural gas boiler": 8_800, "Propane boiler": 10_200,
        "Electric baseboards": 10_300, "Oil boiler": 14_900, "Wood stove": 8_100,
    }  # fmt: skip
    bills = _EXAMPLE["compare_heaters"]()
    assert {name: emissions_lb for name, (_, emissions_lb) in bills.items()} == pytest.approx(published, rel=0.04)


def test_baseboards_pay_for_the_heat_and_heat_pumps_for_less():
    dollars = {name: cost for name, (cost, _) in _EXAMPLE["compare_heaters"]().items()}
    heat_btu = _EXAMPLE["HOURS"] @ _EXAMPLE["compute_load"]()
    assert dollars["Electric baseboards"] == pytest.approx(heat_btu / 3412 * 0.303, rel=0.001)
    assert 2 < dollars["Electric baseboards"] / dollars["Ductless heat pumps"] < 4


def test_hours_are_those_of_the_weather():
    temps_f, middles_f = load_table("augusta_weather.csv")["outdoor_temp_f"], _EXAMPLE["OUTDOOR_TEMPS_F"]
    edges_f = np.append(middles_f - 2.5, middles_f[-1] + 2.5)
    assert temps_f.min() > edges_f[0]
    np.testing.assert_array_equal(np.histogram(temps_f[temps_f < edges_f[-1]], edges_f)[0], _EXAMPLE["HOURS"])


def _run(path):
    """Runs a program and checks that the README shows what it prints."""
    output = subprocess.run([sys.executable, path], capture_output=True, text=True, check=True).stdout.splitlines()
    assert "\n".join(f"    {line}" for line in output) in (_PATH.parents[1] / "README.md").read_text(encoding="utf-8")
    return output


def test_program_prints_the_table_of_the_readme():
    output = _run(_PATH)
    dollars = [float(line.split("$")[1].split()[0].replace(",", "")) for line in output[1:]]
    assert dollars == sorted(dollars)


def test_outage_prints_the_table_of_the_readme():
    output = _run(_OUTAGE_PATH)
    assert [line.split("  ")[0] for line in output[-2:]] == ["Wood stove", "No heat"]


def test_outage_agrees_with_the_heaters():
    rows = _OUTAGE["ride_out_outage"]()
    draws_kw, room_temps_f, hours = (
        dict(zip(rows, values, strict=True)) for values in zip(*rows.values(), strict=True)
    )
    # Burners draw a few hundred W and keep the house warm for days. Heat from electricity empties the battery in hours.
    for name in ("Oil boiler", "Natural gas boiler", "Propane furnace"):
        assert draws_kw[name] < 0.6 and room_temps_f[name] == 68 and hours[name] > 48
    for name in ("Ductless heat pumps", "Central heat pump", "Electric baseboards"):
        assert draws_kw[name] > 3 and hours[name] < 6
    assert room_temps_f["Electric baseboards"] < room_temps_f["Central heat pump"] < 68
    # The battery gives the baseboards all it can, and they turn it into heat.
    loss_btu_per_h_per_f = _OUTAGE["DESIGN_LOAD_BTU_PER_H"] / (_OUTAGE["BALANCE_TEMP_F"] - _OUTAGE["DESIGN_TEMP_F"])
    assert room_temps_f["Electric baseboards"] == pytest.approx(
        _OUTAGE["OUTDOOR_TEMP_F"] + _OUTAGE["BATTERY_KW"] * 3412 / loss_btu_per_h_per_f, abs=0.1
    )
    assert hours["Electric baseboards"] == pytest.approx(_OUTAGE["BATTERY_KWH"] / _OUTAGE["BATTERY_KW"], rel=0.001)
    assert room_temps_f["No heat"] == _OUTAGE["OUTDOOR_TEMP_F"] < room_temps_f["Wood stove"] < 68
