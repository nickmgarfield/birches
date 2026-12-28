"""Tests of flue gas losses and of the propane furnace and boiler models."""

import dataclasses

import numpy as np
import pytest

from model.combustion import NATURAL_GAS, PROPANE, compute_dew_point, compute_flue_loss
from model.ducts import DuctLocation, DuctSystem
from model.propane import CondensingBoiler, PropaneFurnace
from model.units import BTU_PER_KWH
from studies import validate_ducts

FURNACE = PropaneFurnace(nominal_heat_btu_per_h=60_000, rated_efficiency=0.95)


def test_cold_flue_gas_loses_almost_nothing():
    assert abs(float(compute_flue_loss(PROPANE, 70.0, 0.05, room_temp_f=70.0))) < 0.02


def test_flue_loss_grows_with_temperature_and_excess_air():
    assert np.all(np.diff(compute_flue_loss(PROPANE, np.linspace(77, 570, 50), 0.05)) > 0)
    assert np.all(np.diff(compute_flue_loss(PROPANE, 400.0, np.linspace(0, 0.15, 20))) > 0)


def test_uncondensed_water_accounts_for_the_latent_loss():
    # Dry room air at room temperature leaves only the latent heat of the fuel's own water.
    latent_loss = NATURAL_GAS.hydrogen / 2 * 18_917 / NATURAL_GAS.heating_value_btu_per_lb_mol
    just_above_dew_point_f = float(compute_dew_point(NATURAL_GAS, 0.0, room_humidity=0.0)) + 0.01
    loss = compute_flue_loss(NATURAL_GAS, just_above_dew_point_f, 0.0, just_above_dew_point_f, room_humidity=0.0)
    assert float(loss) == pytest.approx(latent_loss, rel=1e-3)


def test_propane_condenses_at_a_lower_temperature_than_gas():
    assert compute_dew_point(PROPANE, 0.05) < compute_dew_point(NATURAL_GAS, 0.05) - 5


def test_impossible_oxygen_is_rejected():
    with pytest.raises(ValueError, match="oxygen_fraction"):
        compute_flue_loss(PROPANE, 400.0, 0.21)


def test_flue_formula_reproduces_field_efficiencies():
    errors = validate_ducts.evaluate_furnaces(validate_ducts.load_furnace_tests())["error"].drop(9)
    assert errors.abs().max() < 0.4


def test_boiler_defaults_match_the_fit():
    fitted = validate_ducts.fit_condensing_boiler(validate_ducts.load_condensing_tests())
    default = CondensingBoiler(85_000)
    assert fitted.approach_f == pytest.approx(default.approach_f, abs=0.2)
    assert fitted.jacket_loss == pytest.approx(default.jacket_loss, abs=0.001)


def test_boiler_in_another_home_is_predicted():
    predicted = validate_ducts.predict_ithaca(CondensingBoiler(85_000, fuel=NATURAL_GAS))
    assert predicted == pytest.approx(validate_ducts.ITHACA_COMBUSTION_EFFICIENCY, abs=0.015)


@pytest.mark.parametrize("location", DuctLocation)
@pytest.mark.parametrize("nominal_heat_btu_per_h", [30_000, 60_000, 100_000])
def test_furnace_never_gives_negative_results(location, nominal_heat_btu_per_h):
    ducts = DuctSystem.from_house(2_400, location)
    furnace = PropaneFurnace(nominal_heat_btu_per_h, 0.95, ducts=ducts)
    loads_btu_per_h = np.array([0.0, 5_000.0, 40_000.0])
    result = furnace.run_at_load(loads_btu_per_h, np.arange(-20.0, 61.0, 10.0)[:, np.newaxis])
    assert np.all(np.array(result) >= 0)
    np.testing.assert_allclose(result.heat_btu_per_h + result.unmet_load_btu_per_h - loads_btu_per_h, 0, atol=1e-6)


def test_furnace_runs_nonstop_when_its_ducts_lose_everything():
    furnace = PropaneFurnace(40_000, 0.95, ducts=DuctSystem.from_house(2_000, DuctLocation.ATTIC))
    result = furnace.run_at_load([0.0, 10_000.0], -10.0)
    assert furnace.compute_max_heat(-10.0) == 0
    np.testing.assert_array_equal(result.heat_btu_per_h, 0)
    np.testing.assert_array_equal(result.unmet_load_btu_per_h, [0, 10_000])
    assert result.fuel_btu_per_h[0] == 0 and result.fuel_btu_per_h[1] > 40_000


def test_boiler_prefers_cool_water():
    efficiencies = [
        float(CondensingBoiler(85_000, temp).run_at_load(17_000).efficiency) for temp in (90, 110, 140, 170)
    ]
    assert np.all(np.diff(efficiencies) < 0)


def test_furnace_energy_balance():
    point = FURNACE.run_at_load(17_000, 32.0)
    assert float(point.fuel_btu_per_h) * (0.95 - FURNACE.installed_loss) + float(
        point.power_kw
    ) * BTU_PER_KWH == pytest.approx(17_000)


def test_ducts_raise_fuel_use():
    ducted = dataclasses.replace(FURNACE, ducts=DuctSystem.from_house(1600.0))
    assert ducted.run_at_load(17_000, 23.0).fuel_btu_per_h > 1.15 * FURNACE.run_at_load(17_000, 23.0).fuel_btu_per_h
    assert ducted.compute_max_heat(23.0) < 0.9 * FURNACE.compute_max_heat(23.0)


def test_unmet_load_is_reported():
    assert float(FURNACE.run_at_load(70_000, 32.0).unmet_load_btu_per_h) == pytest.approx(10_000)


def test_no_load_uses_no_fuel():
    point = FURNACE.run_at_load(0.0, 32.0)
    assert point.fuel_btu_per_h == 0 and point.efficiency == 0


def test_negative_load_is_rejected():
    with pytest.raises(ValueError, match="negative"):
        FURNACE.run_at_load(-1.0, 32.0)
