"""Fuels, and the heat lost up the flue when a gaseous one burns.

The loss follows from the temperature and oxygen content of the flue gas. The heat of the water vapor in it is included,
because efficiencies here use the higher heating value of the fuel, as US ratings do. See docs/duct-propane-model.md.

Typical usage example:

  efficiency = 1 - compute_flue_loss(PROPANE, flue_temp_f=350, oxygen_fraction=0.08)
  gallons = 2_000_000 / OIL.btu_per_unit
"""

import dataclasses

import numpy as np

from birches.common import psychrometrics
from birches.common.arrays import Numbers
from birches.common.checks import check_positive
from birches.common.units import ATMOSPHERE_PSI
from birches.heater import RATING_ROOM_TEMP_F, EnergySource

# Average heat capacities between room and flue temperature, and latent heat of water at 77 F, in Btu per lb-mol.
# From the NIST Chemistry WebBook, https://webbook.nist.gov/chemistry/.
_CARBON_DIOXIDE_CAPACITY = 9.79
_WATER_VAPOR_CAPACITY = 8.19
_NITROGEN_CAPACITY = 7.05
_OXYGEN_CAPACITY = 7.28
_WATER_LATENT_HEAT = 18_917

# Nitrogen and argon per mol of oxygen in air.
_NITROGEN_PER_OXYGEN = 3.773
# ASSUMED: relative humidity of the air that the burner takes in, in winter.
_ROOM_HUMIDITY = 0.35


@dataclasses.dataclass(frozen=True)
class GasComposition:
    """What a gaseous fuel consists of, which decides what leaves through the flue.

    Attributes:
        carbon: Carbon atoms per molecule.
        hydrogen: Hydrogen atoms per molecule.
        heating_value_btu_per_lb_mol: Higher heating value.
    """

    carbon: float
    hydrogen: float
    heating_value_btu_per_lb_mol: float

    def __post_init__(self) -> None:
        check_positive(
            carbon=self.carbon, hydrogen=self.hydrogen, heating_value_btu_per_lb_mol=self.heating_value_btu_per_lb_mol
        )


@dataclasses.dataclass(frozen=True)
class Fuel:
    """Something that burns, in the unit in which it is sold.

    Attributes:
        source: What the bill calls it.
        unit: What it is sold by.
        btu_per_unit: Energy in that unit, on the higher heating value.
        gas: Its composition, which the loss through the flue needs. None if it is not a gas.
    """

    source: EnergySource
    unit: str
    btu_per_unit: float
    gas: GasComposition | None = None

    def __post_init__(self) -> None:
        check_positive(btu_per_unit=self.btu_per_unit)


# Energy in a gallon and a therm from https://www.eia.gov/energyexplained/units-and-calculators/, and heats of
# combustion from the NIST Chemistry WebBook.
OIL = Fuel(EnergySource.OIL, "gallon", 138_500)
KEROSENE = Fuel(EnergySource.KEROSENE, "gallon", 135_000)
PROPANE = Fuel(EnergySource.PROPANE, "gallon", 91_452, GasComposition(3.0, 8.0, heating_value_btu_per_lb_mol=954_100))
# Mostly methane, with a little ethane.
NATURAL_GAS = Fuel(
    EnergySource.NATURAL_GAS, "therm", 100_000, GasComposition(1.03, 4.02, heating_value_btu_per_lb_mol=390_400)
)
# Mixed hardwood, as state energy offices count it.
WOOD = Fuel(EnergySource.WOOD, "cord", 22_000_000)


def _get_composition(fuel: Fuel) -> GasComposition:
    if fuel.gas is None:
        raise ValueError(f"The flue gas of {fuel.source.value} is not modeled, only that of gases such as propane.")
    return fuel.gas


def _compute_flue_moles(
    gas: GasComposition, oxygen_fraction: Numbers, room_temp_f: Numbers, room_humidity: Numbers
) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
    """Computes oxygen, nitrogen, water from combustion and water from the air, in mol per mol of fuel."""
    oxygen_fraction = np.asarray(oxygen_fraction, dtype=float)
    if np.any(oxygen_fraction < 0) or np.any(oxygen_fraction >= 0.2):
        raise ValueError("oxygen_fraction must be at least 0 and below 0.2.")
    oxygen_needed = gas.carbon + gas.hydrogen / 4
    oxygen_left = (
        oxygen_fraction
        * (gas.carbon + _NITROGEN_PER_OXYGEN * oxygen_needed)
        / (1 - oxygen_fraction * (1 + _NITROGEN_PER_OXYGEN))
    )
    oxygen_supplied = oxygen_needed + oxygen_left
    vapor_fraction = (
        np.asarray(room_humidity) * psychrometrics.compute_saturation_pressure(room_temp_f) / ATMOSPHERE_PSI
    )
    air_water = vapor_fraction * (1 + _NITROGEN_PER_OXYGEN) * oxygen_supplied
    return oxygen_left, _NITROGEN_PER_OXYGEN * oxygen_supplied, gas.hydrogen / 2, air_water


def compute_dew_point(
    fuel: Fuel,
    oxygen_fraction: Numbers,
    room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    room_humidity: Numbers = _ROOM_HUMIDITY,
) -> np.ndarray:
    """Computes the temperature in F below which water condenses from the flue gas.

    Args:
        fuel (Fuel): The gas burned.
        oxygen_fraction (float | np.ndarray): Oxygen in the dry flue gas, by volume.
        room_temp_f (float | np.ndarray): Temperature of the air supplied to the burner.
        room_humidity (float | np.ndarray): Relative humidity of that air, as a fraction.

    Returns:
        np.ndarray: Dew point in F.

    Raises:
        ValueError: The fuel is not a gas, or the oxygen fraction is negative or not below that of air.
    """
    gas = _get_composition(fuel)
    oxygen, nitrogen, fuel_water, air_water = _compute_flue_moles(gas, oxygen_fraction, room_temp_f, room_humidity)
    water = fuel_water + air_water
    vapor_share = water / (water + gas.carbon + oxygen + nitrogen)
    return psychrometrics.compute_dew_point(ATMOSPHERE_PSI * vapor_share)


def compute_flue_loss(
    fuel: Fuel,
    flue_temp_f: Numbers,
    oxygen_fraction: Numbers,
    room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    room_humidity: Numbers = _ROOM_HUMIDITY,
) -> np.ndarray:
    """Computes the fraction of the fuel's energy that leaves with the flue gas.

    Gas below its dew point is assumed to be saturated, with the rest of its water condensed.

    Args:
        fuel (Fuel): The gas burned.
        flue_temp_f (float | np.ndarray): Temperature of the gas as it leaves the heat exchanger.
        oxygen_fraction (float | np.ndarray): Oxygen in the dry flue gas, by volume. Service technicians measure this.
        room_temp_f (float | np.ndarray): Temperature of the air supplied to the burner.
        room_humidity (float | np.ndarray): Relative humidity of that air, as a fraction.

    Returns:
        np.ndarray: The loss as a fraction of the higher heating value.

    Raises:
        ValueError: The fuel is not a gas, or the oxygen fraction is negative or not below that of air.

    Example:
        >>> round(float(compute_flue_loss(PROPANE, flue_temp_f=350, oxygen_fraction=0.08)), 2)
        0.17
    """
    flue_temp_f = np.asarray(flue_temp_f, dtype=float)
    gas = _get_composition(fuel)
    oxygen, nitrogen, fuel_water, air_water = _compute_flue_moles(gas, oxygen_fraction, room_temp_f, room_humidity)
    dry_gas = gas.carbon + oxygen + nitrogen
    # Above 195 F the gas is always far from saturated.
    saturation_psi = psychrometrics.compute_saturation_pressure(np.minimum(flue_temp_f, 195.0))
    vapor = np.minimum(fuel_water + air_water, dry_gas * saturation_psi / (ATMOSPHERE_PSI - saturation_psi))
    capacity = (
        gas.carbon * _CARBON_DIOXIDE_CAPACITY
        + oxygen * _OXYGEN_CAPACITY
        + nitrogen * _NITROGEN_CAPACITY
        + vapor * _WATER_VAPOR_CAPACITY
    )
    heat_btu_per_lb_mol = capacity * (flue_temp_f - room_temp_f) + (vapor - air_water) * _WATER_LATENT_HEAT
    return heat_btu_per_lb_mol / gas.heating_value_btu_per_lb_mol
