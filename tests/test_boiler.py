"""Tests of the oil boiler model, its calibration and its published accuracy."""

import dataclasses

import numpy as np
import pytest

from birches.boiler import BoilerControl, CondensingBoiler, OilBoiler
from birches.fuel import NATURAL_GAS
from studies import validate_boiler, validate_ducts

BOILER = OilBoiler(nominal_heat_btu_per_h=100_000, steady_efficiency=0.80, idle_loss_fraction=0.02)


@pytest.fixture(scope="module")
def tests():
    return validate_boiler.load_boiler_tests()


@pytest.fixture(scope="module")
def units():
    return validate_boiler.load_boiler_units()


def test_transcribed_efficiencies_match_the_source():
    tests = validate_boiler.load_boiler_tests(representative_only=False)
    calculated = 100 * tests["heat_btu_per_h"] / tests["fuel_btu_per_h"]
    np.testing.assert_allclose(calculated, tests["reported_efficiency_pct"], atol=0.3)


def test_efficiency_at_full_load_is_steady_efficiency():
    assert BOILER.run_at_load(100_000).fuel_efficiency == pytest.approx(0.80)


def test_idle_fuel_use_is_idle_loss():
    result = BOILER.run_at_load(0.0)
    assert result.fuel_btu_per_h == pytest.approx(0.02 * 100_000 / 0.80)
    assert result.fuel_efficiency == 0


def test_efficiency_rises_with_load():
    assert np.all(np.diff(BOILER.run_at_load(np.linspace(0, 100_000, 50)).fuel_efficiency) > 0)


def test_heating_and_hot_water_loads_add():
    with_hot_water = dataclasses.replace(BOILER, hot_water_load_btu_per_h=3_000)
    assert with_hot_water.run_at_load(17_000).fuel_btu_per_h == pytest.approx(BOILER.run_at_load(20_000).fuel_btu_per_h)
    assert with_hot_water.compute_max_heat() == pytest.approx(97_000)


def test_excess_load_is_unmet():
    result = BOILER.run_at_load(120_000)
    assert result.heat_btu_per_h == pytest.approx(100_000)
    assert result.unmet_load_btu_per_h == pytest.approx(20_000)


def test_cooler_water_reduces_idle_loss():
    hot = BOILER.run_at_load(0.0).fuel_btu_per_h
    cool = dataclasses.replace(BOILER, water_temp_f=130.0).run_at_load(0.0).fuel_btu_per_h
    assert 0 < cool < hot / 2


def test_circulator_runs_only_for_heating():
    heating = BOILER.run_at_load(17_000).power_kw
    hot_water = dataclasses.replace(BOILER, hot_water_load_btu_per_h=17_000).run_at_load(0.0).power_kw
    assert heating - hot_water == pytest.approx(17_000 / 100_000 * BOILER.circulator_power_kw)


def test_baseboards_limit_the_heat():
    boiler = dataclasses.replace(BOILER, baseboard_rating_btu_per_h=60_000)
    result = boiler.run_at_load([20_000, 80_000])
    # Real output is below the rating, which counts water at 180 F, air at 65 F and a bonus of 15%.
    assert 40_000 < boiler.compute_max_heat() < 60_000 / 1.15
    assert result.heat_btu_per_h == pytest.approx([20_000, float(boiler.compute_max_heat())])
    assert result.unmet_load_btu_per_h[1] == pytest.approx(80_000 - boiler.compute_max_heat())
    assert result.fuel_btu_per_h[1] < BOILER.run_at_load(80_000).fuel_btu_per_h
    # The pump runs all the time if the baseboards are too small.
    assert result.power_kw[1] == pytest.approx(
        result.fuel_btu_per_h[1] / boiler.nominal_fuel_btu_per_h * boiler.burner_power_kw + boiler.circulator_power_kw
    )


def test_cooler_water_lowers_what_baseboards_emit():
    boiler = CondensingBoiler(100_000, baseboard_rating_btu_per_h=60_000)
    heats = [
        float(dataclasses.replace(boiler, return_water_temp_f=temp_f).compute_max_heat()) for temp_f in (160, 120, 50)
    ]
    assert heats[1] / heats[0] == pytest.approx((60 / 100) ** 1.33)
    assert heats[2] == 0
    cold = dataclasses.replace(boiler, return_water_temp_f=50).run_at_load([0, 10_000])
    assert cold.unmet_load_btu_per_h.tolist() == [0, 10_000]


def test_warm_rooms_get_less_heat_from_baseboards():
    boiler = dataclasses.replace(BOILER, baseboard_rating_btu_per_h=60_000)
    assert np.all(np.diff(boiler.compute_max_heat(room_temp_f=[60, 70, 80])) < 0)
    assert boiler.compute_max_heat(np.zeros((3, 1)), room_temp_f=[60, 70]).shape == (3, 2)


def test_large_baseboards_leave_the_boiler_as_the_limit():
    boiler = dataclasses.replace(BOILER, baseboard_rating_btu_per_h=300_000, hot_water_load_btu_per_h=5_000)
    assert boiler.compute_max_heat() == BOILER.nominal_heat_btu_per_h - 5_000


def test_baseboard_exponent_matches_the_ratings():
    exponents = validate_boiler.fit_baseboard_exponents()
    assert exponents.between(1.2, 1.5).all()
    assert exponents.median() == pytest.approx(1.33, abs=0.005)


def test_negative_load_is_rejected():
    with pytest.raises(ValueError, match="negative"):
        BOILER.run_at_load(-1.0)


def test_invalid_efficiency_is_rejected():
    with pytest.raises(ValueError, match="steady_efficiency"):
        OilBoiler(nominal_heat_btu_per_h=100_000, steady_efficiency=84.0)


def test_calibration_recovers_a_known_boiler():
    heat_btu_per_h = np.array([0.0, 10_000, 33_000, 100_000])
    fitted = OilBoiler(100_000).calibrate_to_tests(
        heat_btu_per_h=heat_btu_per_h, fuel_btu_per_h=BOILER.run_at_load(heat_btu_per_h).fuel_btu_per_h
    )
    assert fitted.steady_efficiency == pytest.approx(0.80, abs=1e-3)
    assert fitted.idle_loss_fraction == pytest.approx(0.02, abs=1e-4)


def test_calibration_needs_two_tests():
    with pytest.raises(ValueError, match="two tests"):
        BOILER.calibrate_to_tests(heat_btu_per_h=[10.0], fuel_btu_per_h=[12.0])


def test_typical_constants_match_a_fresh_calibration(tests, units):
    fitted = validate_boiler.fit_units(tests, units)
    combustion_gap = (fitted["combustion_pct"] / 100 - fitted["steady_efficiency"]).median()
    for control in BoilerControl:
        boiler = OilBoiler.from_inspection(100_000, combustion_efficiency=0.84, control=control)
        typical_idle_loss = fitted.loc[fitted["control"] == control.value, "idle_loss_fraction"].median()
        assert boiler.idle_loss_fraction == pytest.approx(typical_idle_loss, abs=2e-4)
        assert boiler.steady_efficiency == pytest.approx(0.84 - combustion_gap, abs=2e-3)
    oil = fitted[fitted["fuel"] == "oil"]
    assert OilBoiler(100_000).steady_efficiency == pytest.approx(oil["steady_efficiency"].median(), abs=2e-3)


def test_part_load_errors_meet_published_accuracy(tests, units):
    results = validate_boiler.evaluate_part_load(tests, units)
    assert results["calibrated"].abs().median() < 0.03
    assert results["two_test"].abs().median() < 0.04
    assert results["label"].abs().median() > 0.15


def test_annual_efficiency_matches_the_source(units):
    hours = validate_boiler.compute_source_full_load_hours(units, 3)
    predicted = validate_boiler.compute_annual_efficiency(units["steady_pct"] / 100, units["idle_pct"] / 100, hours)
    differences = (100 * predicted - units["annual_3x_pct"]).dropna()
    assert differences.abs().max() < 1.0


def test_annual_efficiency_agrees_with_hourly_simulation():
    hourly_load_btu_per_h = np.maximum(40_000 * np.cos(np.linspace(0, 2 * np.pi, 8760)), 0) + 1_700
    simulated = hourly_load_btu_per_h.sum() / BOILER.run_at_load(hourly_load_btu_per_h).fuel_btu_per_h.sum()
    annual = validate_boiler.compute_annual_efficiency(0.80, 0.02, hourly_load_btu_per_h.sum() / 100_000)
    assert annual == pytest.approx(simulated)


def test_older_boilers_follow_the_model():
    assert validate_boiler.evaluate_older_boilers().abs().max().max() < 0.03


def test_condensing_boiler_defaults_match_the_fit():
    fitted = validate_ducts.fit_condensing_boiler(validate_ducts.load_condensing_tests())
    default = CondensingBoiler(85_000)
    assert fitted.approach_f == pytest.approx(default.approach_f, abs=0.2)
    assert fitted.jacket_loss == pytest.approx(default.jacket_loss, abs=0.001)


def test_condensing_boiler_in_another_home_is_predicted():
    predicted = validate_ducts.predict_ithaca(CondensingBoiler(85_000, fuel=NATURAL_GAS))
    assert predicted == pytest.approx(validate_ducts.ITHACA_COMBUSTION_EFFICIENCY, abs=0.015)


def test_condensing_boiler_prefers_cool_water():
    efficiencies = [
        float(CondensingBoiler(85_000, return_water_temp_f=temp).run_at_load(17_000).fuel_efficiency)
        for temp in (90, 110, 140, 170)
    ]
    assert np.all(np.diff(efficiencies) < 0)


def test_condensing_boiler_idles_as_in_the_test():
    # Test 11-9: the water reached 180 F, and keeping it there took 0.60% of full fuel use.
    boiler = CondensingBoiler(85_000, return_water_temp_f=160, water_temp_drop_f=20)
    full_fuel_btu_per_h = boiler.run_at_load(85_000).fuel_btu_per_h
    assert boiler.run_at_load(0).fuel_btu_per_h / full_fuel_btu_per_h == pytest.approx(0.0060)


def test_condensing_boiler_idle_loss_follows_its_hottest_water():
    warm = CondensingBoiler(85_000, return_water_temp_f=150, water_temp_drop_f=20)
    same_supply = CondensingBoiler(85_000, return_water_temp_f=130, water_temp_drop_f=40)
    assert warm.supply_water_temp_f == same_supply.supply_water_temp_f == 170

    def compute_idle_fraction(boiler):
        return boiler.run_at_load(0).fuel_btu_per_h / boiler.run_at_load(85_000).fuel_btu_per_h

    assert compute_idle_fraction(warm) == pytest.approx(compute_idle_fraction(same_supply))
    assert compute_idle_fraction(warm) == pytest.approx(0.0060 * (100 / 110) ** 2)
