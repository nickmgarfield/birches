"""Heat lost up the flue when a gaseous fuel burns, from the temperature and oxygen content of the flue gas.

The heat of the water vapor in the flue gas is included, because efficiencies here use the higher heating value of the
fuel, as US ratings do. See docs/duct-propane-model.md.

Typical usage example:

  efficiency = 1 - compute_flue_loss(PROPANE, flue_temp_f=350, oxygen_fraction=0.08)
"""

import dataclasses

import numpy as np

from birches.common.checks import check_positive
from birches.heater import EnergySource

# Average heat capacities between room and flue temperature, and latent heat of water at 77 F, in Btu per lb-mol.
# From the NIST Chemistry WebBook, https://webbook.nist.gov/chemistry/.
_CARBON_DIOXIDE_CAPACITY = 9.79
_WATER_VAPOR_CAPACITY = 8.19
_NITROGEN_CAPACITY = 7.05
_OXYGEN_CAPACITY = 7.28
_WATER_LATENT_HEAT = 18_917

# Nitrogen and argon per mol of oxygen in air.
_NITROGEN_PER_OXYGEN = 3.773
_ATMOSPHERE_PSI = 14.696

# Magnus formula for the vapor pressure of water, converted to psi and F.
_MAGNUS_PRESSURE_PSI = 0.08861
_MAGNUS_EXPONENT = 17.625
_MAGNUS_TEMP_F = 437.47


@dataclasses.dataclass(frozen=True)
class Fuel:
    """A gaseous fuel.

    Attributes:
        source: What the bill calls it.
        carbon: Carbon atoms per molecule.
        hydrogen: Hydrogen atoms per molecule.
        heating_value_btu_per_lb_mol: Higher heating value.
    """

    source: EnergySource
    carbon: float
    hydrogen: float
    heating_value_btu_per_lb_mol: float

    def __post_init__(self):
        check_positive(
            carbon=self.carbon, hydrogen=self.hydrogen, heating_value_btu_per_lb_mol=self.heating_value_btu_per_lb_mol
        )


# Heat of combustion from the NIST Chemistry WebBook.
PROPANE = Fuel(EnergySource.PROPANE, carbon=3.0, hydrogen=8.0, heating_value_btu_per_lb_mol=954_100)
# Mostly methane, with a little ethane.
NATURAL_GAS = Fuel(EnergySource.NATURAL_GAS, carbon=1.03, hydrogen=4.02, heating_value_btu_per_lb_mol=390_400)

# Heat in a US gallon (https://www.eia.gov/energyexplained/units-and-calculators/).
BTU_PER_GALLON_OIL = 138_500
BTU_PER_GALLON_PROPANE = 91_452


def _compute_saturation_pressure(temp_f) -> np.ndarray:
    """Computes the vapor pressure of water in psi with the Magnus formula."""
    temp_f = np.asarray(temp_f, dtype=float)
    above_freezing_f = temp_f - 32
    return _MAGNUS_PRESSURE_PSI * np.exp(_MAGNUS_EXPONENT * above_freezing_f / (above_freezing_f + _MAGNUS_TEMP_F))


def _compute_flue_moles(fuel: Fuel, oxygen_fraction, room_temp_f, room_humidity) -> tuple:
    """Computes oxygen, nitrogen, water from combustion and water from the air, in mol per mol of fuel."""
    oxygen_fraction = np.asarray(oxygen_fraction, dtype=float)
    if np.any(oxygen_fraction < 0) or np.any(oxygen_fraction >= 0.2):
        raise ValueError("oxygen_fraction must be at least 0 and below 0.2.")
    oxygen_needed = fuel.carbon + fuel.hydrogen / 4
    oxygen_left = (
        oxygen_fraction
        * (fuel.carbon + _NITROGEN_PER_OXYGEN * oxygen_needed)
        / (1 - oxygen_fraction * (1 + _NITROGEN_PER_OXYGEN))
    )
    oxygen_supplied = oxygen_needed + oxygen_left
    vapor_fraction = room_humidity * _compute_saturation_pressure(room_temp_f) / _ATMOSPHERE_PSI
    air_water = vapor_fraction * (1 + _NITROGEN_PER_OXYGEN) * oxygen_supplied
    return oxygen_left, _NITROGEN_PER_OXYGEN * oxygen_supplied, fuel.hydrogen / 2, air_water


def compute_dew_point(fuel: Fuel, oxygen_fraction, room_temp_f=70.0, room_humidity=0.35) -> np.ndarray:
    """Computes the temperature in F below which water condenses from the flue gas.

    Args:
        fuel (Fuel): The fuel burned.
        oxygen_fraction (float | np.ndarray): Oxygen in the dry flue gas, by volume.
        room_temp_f (float | np.ndarray): Temperature of the air supplied to the burner.
        room_humidity (float | np.ndarray): Relative humidity of that air, as a fraction.

    Returns:
        np.ndarray: Dew point in F.

    Raises:
        ValueError: The oxygen fraction is negative or not below that of air.
    """
    oxygen, nitrogen, fuel_water, air_water = _compute_flue_moles(fuel, oxygen_fraction, room_temp_f, room_humidity)
    water = fuel_water + air_water
    pressure_psi = _ATMOSPHERE_PSI * water / (water + fuel.carbon + oxygen + nitrogen)
    exponent = np.log(pressure_psi / _MAGNUS_PRESSURE_PSI)
    return 32 + _MAGNUS_TEMP_F * exponent / (_MAGNUS_EXPONENT - exponent)


def compute_flue_loss(fuel: Fuel, flue_temp_f, oxygen_fraction, room_temp_f=70.0, room_humidity=0.35) -> np.ndarray:
    """Computes the fraction of the fuel's energy that leaves with the flue gas.

    Gas below its dew point is assumed to be saturated, with the rest of its water condensed.

    Args:
        fuel (Fuel): The fuel burned.
        flue_temp_f (float | np.ndarray): Temperature of the gas as it leaves the heat exchanger.
        oxygen_fraction (float | np.ndarray): Oxygen in the dry flue gas, by volume. Service technicians measure this.
        room_temp_f (float | np.ndarray): Temperature of the air supplied to the burner.
        room_humidity (float | np.ndarray): Relative humidity of that air, as a fraction.

    Returns:
        np.ndarray: The loss as a fraction of the higher heating value.

    Raises:
        ValueError: The oxygen fraction is negative or not below that of air.

    Example:
        >>> round(float(compute_flue_loss(PROPANE, flue_temp_f=350, oxygen_fraction=0.08)), 2)
        0.17
    """
    flue_temp_f = np.asarray(flue_temp_f, dtype=float)
    oxygen, nitrogen, fuel_water, air_water = _compute_flue_moles(fuel, oxygen_fraction, room_temp_f, room_humidity)
    dry_gas = fuel.carbon + oxygen + nitrogen
    # Above 195 F the gas is always far from saturated.
    saturation_psi = _compute_saturation_pressure(np.minimum(flue_temp_f, 195.0))
    vapor = np.minimum(fuel_water + air_water, dry_gas * saturation_psi / (_ATMOSPHERE_PSI - saturation_psi))
    capacity = (
        fuel.carbon * _CARBON_DIOXIDE_CAPACITY
        + oxygen * _OXYGEN_CAPACITY
        + nitrogen * _NITROGEN_CAPACITY
        + vapor * _WATER_VAPOR_CAPACITY
    )
    heat_btu_per_lb_mol = capacity * (flue_temp_f - room_temp_f) + (vapor - air_water) * _WATER_LATENT_HEAT
    return heat_btu_per_lb_mol / fuel.heating_value_btu_per_lb_mol
