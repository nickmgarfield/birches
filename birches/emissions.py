"""Greenhouse gases from heating: carbon dioxide, methane and nitrous oxide, as lb of equivalent CO2 over 100 years.

Emissions are those of burning the fuel and of generating the electricity. Leaks and energy use before the fuel reaches
the house are not included. Scientists disagree about how to count the CO2 from wood, so WoodCarbon offers three
published answers. The sources are compared in docs/emissions-model.md.

Typical usage example:

  point = OilBoiler(100_000).run_at_load(load_btu_per_h=25_000, outdoor_temp_f=20)
  lb_per_h = compute_emissions(EnergySource.OIL, point.fuel_btu_per_h, point.power_kw)
"""

import enum
from typing import NamedTuple

import numpy as np

from birches.common.arrays import Numbers
from birches.common.checks import check_not_negative
from birches.common.units import BTU_PER_MMBTU, LB_PER_KG
from birches.heater import EnergySource

_G_PER_KG = 1000

# Warming by a gas over 100 years, relative to the same mass of CO2. From the Fifth Assessment Report of the IPCC, as
# used in the Emission Factors Hub of EPA (2025),
# https://www.epa.gov/system/files/documents/2025-01/ghg-emission-factors-hub-2025.pdf.
_METHANE_WARMING = 28
_NITROUS_OXIDE_WARMING = 265


class _FuelGases(NamedTuple):
    """Gases from burning a million Btu of fuel, on the higher heating value."""

    carbon_dioxide_kg: float
    methane_g: float
    nitrous_oxide_g: float


# CO2 is from the Emission Factors Hub, Table 1. The other gases are the residential values in Table A-66 of the
# Inventory of US Greenhouse Gas Emissions and Sinks 1990-2022, Annex 3,
# https://www.epa.gov/system/files/documents/2024-04/us-ghg-inventory-2024-annex-3-additional-source-or-sink-categories-part-a.pdf,
# in g per GJ of lower heating value. They are converted as that report does: 1.0551 GJ per million Btu, and a lower
# heating value of 0.95 of the higher for oil, kerosene and propane, and 0.90 for gas and wood.
_FUEL_GASES = {
    EnergySource.OIL: _FuelGases(73.96, methane_g=10.0, nitrous_oxide_g=0.60),
    EnergySource.KEROSENE: _FuelGases(75.20, methane_g=10.0, nitrous_oxide_g=0.60),
    EnergySource.PROPANE: _FuelGases(62.87, methane_g=10.0, nitrous_oxide_g=0.60),
    EnergySource.NATURAL_GAS: _FuelGases(53.06, methane_g=4.75, nitrous_oxide_g=0.095),
    EnergySource.WOOD: _FuelGases(93.80, methane_g=285.0, nitrous_oxide_g=3.8),
}

# Emissions per kWh at the outlet, from the New England rows of the Emission Factors Hub, Table 6 (eGRID2023), with its
# 4.2% loss in the wires. The average suits a yearly footprint. The marginal value is for plants that follow demand, and
# suits the question of what one more or one less kWh changes this year.
NEW_ENGLAND_GRID_LB_PER_KWH = 0.565
NEW_ENGLAND_MARGINAL_GRID_LB_PER_KWH = 0.928

# Warming over 100 years by a pulse of CO2 from wood, relative to fossil CO2, if the forest takes the years below to
# grow back. Cherubini et al. (2011), https://doi.org/10.1111/j.1757-1707.2011.01102.x.
_REGROWTH_YEARS = (1, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
_REGROWTH_WARMING = (0.00, 0.04, 0.08, 0.12, 0.16, 0.21, 0.25, 0.30, 0.34, 0.39, 0.43)

# Harvests in Massachusetts are commonly delayed until a stand is 70 years old. Manomet Center for Conservation Sciences
# (2010), Biomass Sustainability and Carbon Policy Study.
TYPICAL_REGROWTH_YEARS = 70


class WoodCarbon(enum.Enum):
    """Ways to count the CO2 from burning wood. Methane and nitrous oxide count in all of them.

    Attributes:
        NEUTRAL: None of it counts here, because national inventories count it as a loss of forest. From the IPCC
            guidelines (2006).
        REGROWTH: The share counts that warms the climate before the forest has grown back. Cherubini et al. (2011).
        STACK: All of it counts, as for a fossil fuel, unless the wood is known to be extra growth. Searchinger et al.
            (2009), https://doi.org/10.1126/science.1178797.
    """

    NEUTRAL = "neutral"
    REGROWTH = "regrowth"
    STACK = "stack"


def compute_wood_carbon_share(wood_carbon: WoodCarbon, regrowth_years: float = TYPICAL_REGROWTH_YEARS) -> float:
    """Computes the share of the CO2 from wood that counts.

    Args:
        wood_carbon (WoodCarbon): How to count it.
        regrowth_years (float): Years until the forest has grown back, from 1 to 100. Matters for WoodCarbon.REGROWTH
            only.

    Returns:
        float: Share of the CO2 to count, from 0 to 1.

    Raises:
        ValueError: The regrowth time lies outside the 1 to 100 years that the study covers.
    """
    if not _REGROWTH_YEARS[0] <= regrowth_years <= _REGROWTH_YEARS[-1]:
        raise ValueError("regrowth_years must be between 1 and 100.")
    return {
        WoodCarbon.NEUTRAL: 0.0,
        WoodCarbon.REGROWTH: float(np.interp(regrowth_years, _REGROWTH_YEARS, _REGROWTH_WARMING)),
        WoodCarbon.STACK: 1.0,
    }[wood_carbon]


def compute_emissions(
    energy_source: EnergySource,
    fuel_btu: Numbers,
    electricity_kwh: Numbers = 0.0,
    *,
    grid_lb_per_kwh: float = NEW_ENGLAND_GRID_LB_PER_KWH,
    wood_carbon: WoodCarbon = WoodCarbon.REGROWTH,
    regrowth_years: float = TYPICAL_REGROWTH_YEARS,
) -> np.ndarray:
    """Computes the greenhouse gases from a heater, in lb of equivalent CO2.

    Rates work like amounts: Btu/h and kW give lb per hour.

    Args:
        energy_source (EnergySource): Main source of energy of the heater.
        fuel_btu (float | np.ndarray): Energy in the fuel burned, on the higher heating value. Zero for electric heat.
        electricity_kwh (float | np.ndarray): Electricity used by the heater, including pumps and fans.
        grid_lb_per_kwh (float): Emissions from the electricity, per kWh at the outlet.
        wood_carbon (WoodCarbon): How to count the CO2 from wood.
        regrowth_years (float): Years until the forest has grown back, for WoodCarbon.REGROWTH.

    Returns:
        np.ndarray: Emissions in lb of equivalent CO2 over 100 years.

    Raises:
        ValueError: An amount is negative, or an electric heater burns fuel.

    Example:
        >>> round(float(compute_emissions(EnergySource.OIL, fuel_btu=1_000_000)))
        164
    """
    fuel_btu, electricity_kwh = np.asarray(fuel_btu, dtype=float), np.asarray(electricity_kwh, dtype=float)
    if np.any(fuel_btu < 0) or np.any(electricity_kwh < 0):
        raise ValueError("Amounts of energy must not be negative.")
    check_not_negative(grid_lb_per_kwh=grid_lb_per_kwh)
    from_electricity = electricity_kwh * grid_lb_per_kwh
    if energy_source is EnergySource.ELECTRICITY:
        if np.any(fuel_btu > 0):
            raise ValueError("An electric heater burns no fuel.")
        return fuel_btu + from_electricity
    gases = _FUEL_GASES[energy_source]
    is_wood = energy_source is EnergySource.WOOD
    carbon_share = compute_wood_carbon_share(wood_carbon, regrowth_years) if is_wood else 1.0
    other_gases_kg = (gases.methane_g * _METHANE_WARMING + gases.nitrous_oxide_g * _NITROUS_OXIDE_WARMING) / _G_PER_KG
    lb_per_mmbtu = (gases.carbon_dioxide_kg * carbon_share + other_gases_kg) * LB_PER_KG
    return fuel_btu / BTU_PER_MMBTU * lb_per_mmbtu + from_electricity
