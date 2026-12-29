"""Tests of the conversions and of the humidity of air."""

import numpy as np
import pytest

from birches.common import units
from birches.common.psychrometrics import compute_dew_point, compute_saturation_pressure


def test_temperature_conversions():
    assert units.fahrenheit_to_celsius(-40.0) == pytest.approx(-40)
    assert units.celsius_to_fahrenheit(20.0) == pytest.approx(68)
    assert units.fahrenheit_to_kelvin(32.0) == pytest.approx(units.CELSIUS_TO_KELVIN)


def test_derived_conversions():
    # Values from NIST Special Publication 811.
    assert units.W_PER_BTU_PER_H == pytest.approx(0.2930711, rel=1e-5)
    assert units.CFM_PER_M3_PER_S == pytest.approx(1 / 4.719474e-4, rel=1e-6)
    assert units.FT2_PER_M2 == pytest.approx(1 / 9.290304e-2, rel=1e-6)
    assert pytest.approx(5.678263, rel=1e-4) == units.W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F


def test_saturation_pressure_matches_steam_tables():
    # The boiling point is outside the range of the formula, which still holds within 3%.
    np.testing.assert_allclose(compute_saturation_pressure([32, 70, 100]), [0.0887, 0.3633, 0.9503], rtol=0.004)
    assert compute_saturation_pressure(212) == pytest.approx(units.ATMOSPHERE_PSI, rel=0.03)


def test_dew_point_inverts_the_saturation_pressure():
    temps_f = np.array([-20.0, 32.0, 75.0, 140.0])
    np.testing.assert_allclose(compute_dew_point(compute_saturation_pressure(temps_f)), temps_f)
