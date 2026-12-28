"""Tests of the comparison of heating systems."""

import numpy as np
import pandas as pd
import pytest

from birches.building import Building
from comparison import compare
from comparison.demand import Demand, compute_demands, convert_typical_year
from comparison.systems import SYSTEMS
from studies import EXAMPLE_DIR

_LATITUDE, _LONGITUDE = 44.3, -69.8


def _make_typical_year():
    """Creates a weather file in the style of ResStock, in Eastern Standard Time, with half of the clear-sky sun."""
    hours = np.arange(8760)
    temp_c = 7 - 14 * np.cos(2 * np.pi * (hours / 8760 - 0.05)) - 4 * np.cos(2 * np.pi * (hours % 24 - 3) / 24)
    elevation = np.sin(np.radians(45)) * np.sin(np.radians(-23) * np.cos(2 * np.pi * hours / 8760)) + np.cos(
        np.radians(45)
    ) * -np.cos(2 * np.pi * (hours % 24 + 0.75) / 24)
    sun = np.clip(450 * elevation, 0, None)
    return pd.DataFrame(
        {
            "time": hours,
            "temp": temp_c,
            "humidity": 70.0,
            "wind": 3.0,
            "direction": 0,
            "ghi": sun,
            "dni": sun,
            "dhi": sun / 2,
        }
    )


@pytest.fixture(scope="module")
def cold_demand():
    """A steady need for heat that grows with the cold."""
    temps_f = np.linspace(-14, 70, 8760)
    return Demand(np.maximum(0, 60 - temps_f) * 500, temps_f)


def _run(key, demand, percentile=50):
    return next(system for system in SYSTEMS if system.key == key).run(demand, percentile)


def test_time_zone_is_found_from_the_sun():
    weather = convert_typical_year(_make_typical_year(), _LATITUDE, _LONGITUDE)
    assert weather.index[0].hour == 5
    assert 0 < weather["cloud_share"].mean() < 1


def test_each_system_delivers_the_heat(cold_demand):
    needed_kwh = cold_demand.total_btu / 3412
    baseboard = _run("baseboard", cold_demand).amounts["electricity_kwh"]
    assert baseboard == pytest.approx(needed_kwh, rel=0.001)
    assert 2 < baseboard / _run("ductless", cold_demand).amounts["electricity_kwh"] < 4
    assert 0.6 < cold_demand.total_btu / (_run("oil", cold_demand).amounts["oil_gallon"] * 138_500) < 0.85
    # Both boilers are the same but for the fuel.
    gas, propane = _run("gas", cold_demand).amounts["gas_therm"], _run("propane", cold_demand).amounts["propane_gallon"]
    assert gas * 100_000 == pytest.approx(propane * 91_452, rel=0.05)


def test_baseboards_help_heat_pumps_only_in_the_worst_cold(cold_demand):
    assert 0 < _run("ductless", cold_demand).backup_share < 0.1


def test_good_installation_uses_less(cold_demand):
    good, poor = (_run("ducted", cold_demand, percentile).amounts["electricity_kwh"] for percentile in (75, 25))
    assert good < poor


def test_place_without_winter_needs_almost_nothing():
    demand = Demand(np.zeros(8760), np.full(8760, 80.0))
    for system in SYSTEMS:
        assert sum(system.run(demand, 50).amounts.values()) == 0


def test_prices_say_where_they_come_from():
    maine, illinois = compare.load_prices("ME"), compare.load_prices("IL")
    assert set(maine.dollars) == set(compare.FUELS)
    assert maine.areas == {} and illinois.areas["oil_gallon"] == "Midwest"
    with pytest.raises(ValueError, match="no prices for PR"):
        compare.load_prices("PR")


def test_house_needs_heat_mostly_in_winter():
    building = Building.from_toml(EXAMPLE_DIR / "house.toml")
    weather = convert_typical_year(_make_typical_year(), _LATITUDE, _LONGITUDE)
    (demand,) = compute_demands([building], weather, _LATITUDE, _LONGITUDE)
    by_month = demand.heat_btu_per_h[:8736].reshape(12, -1).sum(axis=1)
    assert by_month[0] == by_month.max() and by_month[6] < 0.05 * by_month[0]
    assert 40e6 < demand.total_btu < 160e6
