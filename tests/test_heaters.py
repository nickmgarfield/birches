"""Tests of what every heater promises, whatever its kind."""

import numpy as np
import pytest

from birches import (
    CondensingBoiler,
    DuctSystem,
    ElectricHeater,
    EnergySource,
    HeaterGroup,
    HeatPump,
    InstalledHeatPump,
    OilBoiler,
    PropaneFurnace,
)
from birches.heat_pump import refrigerant

HEATERS = {
    "heat pump": HeatPump(20_000),
    "installed heat pump": InstalledHeatPump(HeatPump(20_000), field_factor=0.8),
    "three heat pumps": HeaterGroup(HeatPump(20_000), count=3),
    "oil boiler": OilBoiler(100_000, hot_water_load_btu_per_h=2_000),
    "furnace": PropaneFurnace(60_000, 0.95),
    "ducted furnace": PropaneFurnace(60_000, 0.95, ducts=DuctSystem.from_house(1600)),
    "propane boiler": CondensingBoiler(85_000),
    "baseboards": ElectricHeater(30_000),
}
# Heaters whose performance depends on the weather.
WEATHER_DEPENDENT = ("heat pump", "installed heat pump", "three heat pumps", "ducted furnace")
TEMPS_F = np.array([[5.0], [40.0]])
LOADS_BTU_PER_H = np.array([0.0, 6_000.0, 15_000.0, 200_000.0])


@pytest.mark.parametrize("heater", HEATERS.values(), ids=HEATERS)
def test_heat_and_unmet_load_add_up_to_the_load(heater):
    result = heater.run_at_load(LOADS_BTU_PER_H, TEMPS_F, 68.0)
    max_heat = heater.compute_max_heat(TEMPS_F, 68.0)
    assert result.heat_btu_per_h.shape == (2, 4) and max_heat.shape == (2, 1)
    np.testing.assert_allclose(result.heat_btu_per_h + result.unmet_load_btu_per_h, np.tile(LOADS_BTU_PER_H, (2, 1)))
    np.testing.assert_allclose(result.heat_btu_per_h, np.minimum(LOADS_BTU_PER_H, max_heat))


@pytest.mark.parametrize("heater", HEATERS.values(), ids=HEATERS)
def test_more_heat_takes_more_energy(heater):
    result = heater.run_at_load([0.0, 3_000.0, 6_000.0, 12_000.0], TEMPS_F, 68.0)
    assert np.all(np.diff(result.energy_btu_per_h) > 0)
    assert np.all((result.fuel_btu_per_h[:, 1:] > 0) == (heater.energy_source is not EnergySource.ELECTRICITY))


@pytest.mark.parametrize("heater", HEATERS.values(), ids=HEATERS)
def test_negative_load_is_rejected(heater):
    with pytest.raises(ValueError, match="negative"):
        heater.run_at_load(-1.0, 32.0)


@pytest.mark.parametrize("heater", HEATERS.values(), ids=HEATERS)
def test_missing_load_gives_missing_results(heater):
    result = heater.run_at_load([np.nan, 6_000.0], 30.0)
    assert np.isnan([result.heat_btu_per_h[0], result.energy_btu_per_h[0], result.unmet_load_btu_per_h[0]]).all()
    assert result.energy_btu_per_h[1] == pytest.approx(float(heater.run_at_load(6_000.0, 30.0).energy_btu_per_h))


@pytest.mark.parametrize("name", WEATHER_DEPENDENT)
def test_missing_weather_gives_missing_results(name):
    heater = HEATERS[name]
    result = heater.run_at_load(6_000.0, [np.nan, 30.0])
    assert np.isnan([result.heat_btu_per_h[0], result.energy_btu_per_h[0], heater.compute_max_heat(np.nan)]).all()
    assert result.energy_btu_per_h[1] == pytest.approx(float(heater.run_at_load(6_000.0, 30.0).energy_btu_per_h))


def test_missing_hour_does_not_slow_the_others():
    # The solver would otherwise wait for the missing hour until its last step.
    steps = 0
    solve = refrigerant.compute_isentropic_work

    def count(*args):
        nonlocal steps
        steps += 1
        return solve(*args)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(refrigerant, "compute_isentropic_work", count)
        HeatPump(20_000).compute_steady_cop(6_000.0, np.array([10.0, 30.0]))
        without_gap, steps = steps, 0
        HeatPump(20_000).compute_steady_cop(6_000.0, np.array([10.0, np.nan]))
    assert steps <= without_gap


def test_group_shares_the_load():
    one, three = HeatPump(20_000), HEATERS["three heat pumps"]
    assert three.run_at_load(30_000, 20.0).power_kw == pytest.approx(3 * one.run_at_load(10_000, 20.0).power_kw)
    assert three.run_at_load(30_000, 20.0).cop == pytest.approx(one.run_at_load(10_000, 20.0).cop)
