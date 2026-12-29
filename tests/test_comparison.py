"""Tests of the comparison of heating systems."""

import numpy as np
import pytest

from comparison import compare
from comparison.demand import Demand
from comparison.systems import SYSTEMS
from heating.data import load_weather
from heating.house import House
from heating.settings import Settings
from studies import EXAMPLE_DIR


@pytest.fixture(scope="module")
def cold_demand():
    """A steady need for heat that grows with the cold."""
    temps_f = np.linspace(-14, 70, 8760)
    return Demand(np.maximum(0, 60 - temps_f) * 500, temps_f)


def _run(key, demand, percentile=50):
    return next(system for system in SYSTEMS if system.key == key).run(demand, percentile)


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
    assert set(maine.dollars) == set(compare.ENERGY_NAMES)
    assert maine.areas == {} and illinois.areas["oil_gallon"] == "Midwest"
    with pytest.raises(ValueError, match="no prices for PR"):
        compare.load_prices("PR")


def test_only_heat_pumps_depend_on_the_installation(cold_demand):
    years = compare.compare_systems(cold_demand)
    assert len(years) == len(SYSTEMS)
    assert {year.name for year in years if year.good_install} == {"Ductless heat pumps", "Central heat pump"}


def test_house_needs_heat_mostly_in_winter():
    house = House(Settings.load(EXAMPLE_DIR / "house.toml"))
    demand = Demand.from_house(house, load_weather())
    assert len(demand.heat_btu_per_h) == 8760
    # The example weather ends in the summer, so the middle of the year is the winter.
    by_quarter = demand.heat_btu_per_h.reshape(4, -1).sum(axis=1)
    assert by_quarter[2] == by_quarter.max() and by_quarter[0] < 0.1 * by_quarter[2]
    assert 40e6 < demand.total_btu < 160e6


def test_short_weather_is_rejected():
    house = House(Settings.load(EXAMPLE_DIR / "house.toml"))
    with pytest.raises(ValueError, match="more than a year"):
        Demand.from_house(house, load_weather().iloc[:5000])
