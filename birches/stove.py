"""Performance model of a wood stove.

The model follows the energy in the wood: some leaves unburned, some as water vapor, some as hot flue gas, and the rest
heats the room. See docs/wood-stove-model.md. Efficiencies use the higher heating value of the wood.

A stove follows its fire instead of a load, so it is not a Heater. The rest works like the other equipment:
InstalledWoodStove corrects a WoodStove for use in a home, as InstalledHeatPump does for a HeatPump.

Typical usage example:

  stove = InstalledWoodStove.from_type(StoveType.NONCATALYTIC)
  stove.run_at_burn_rate(dry_burn_rate_lb_per_h=3.0, wood_moisture=0.20)

  # A particular stove, from the test runs in its certification report.
  stove = WoodStove.from_certification(
      dry_burn_rates_lb_per_h=[1.8, 2.1, 8.4],
      air_fuel_ratios=[12.79, 12.63, 6.66],
      combustion_efficiencies=[0.960, 0.944, 0.938],
  )
"""

import dataclasses
import enum
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from scipy import optimize

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_finite, check_not_negative, check_positive, check_share
from birches.common.units import FAHRENHEIT_TO_RANKINE
from birches.heater import RATING_ROOM_TEMP_F, EnergySource

WOOD_HEATING_VALUE_BTU_PER_LB = 8_510  # Higher heating value of dry wood.
WATER_FROM_HYDROGEN_LB_PER_LB = 0.54  # Burning the 6% of dry wood that is hydrogen.
_LATENT_HEAT_BTU_PER_LB = 1_049
_DRY_FLUE_GAS_CAPACITY_BTU_PER_LB_F = 0.251
_WATER_VAPOR_CAPACITY_BTU_PER_LB_F = 0.454

# Heat transfer from fire to room, Btu/h per F = coefficient * (flue gas flow in lb/h) ** exponent. One curve fits all
# stoves tested. This constant and those of the stove types come from `python -m studies.validate_stove`.
CONDUCTANCE_COEFFICIENT = 4.409
CONDUCTANCE_EXPONENT = 0.476

# Burn rate over which the smoldering loss falls by a factor of e. The tests of a single type do not determine it well,
# so all types share it.
SMOLDER_BURN_RATE_LB_PER_H = 2.2

# Heat radiated and convected by the outside of a stove.
_SURFACE_EMISSIVITY = 0.9
_STEFAN_BOLTZMANN_BTU_PER_H_PER_FT2_R4 = 1.714e-9
# Natural convection from large surfaces, Btu/h per ft2 = coefficient * (temperature difference in F) ** (4/3).
_CONVECTION_COEFFICIENT = 0.217


class StoveType(enum.Enum):
    """How the stove burns its smoke."""

    CONVENTIONAL = "conventional"  # Airtight stove from before emission limits.
    NONCATALYTIC = "noncatalytic"
    CATALYTIC = "catalytic"
    OPEN_FIREPLACE = "open_fireplace"  # Fireplace stove burning with its doors open.


class StoveOperatingPoint(NamedTuple):
    """Performance at a steady burn rate. Losses are shares of the energy in the wood.

    In a laboratory the efficiency and the losses add up to 1. In a home some heat is missing, because the measurements
    do not say where it went.

    Attributes:
        heat_btu_per_h: Heat that reaches the room.
        fuel_btu_per_h: Energy in the wood burned, on the higher heating value.
        chemical_loss: Loss with smoke and gases that did not burn.
        latent_loss: Loss with the water vapor from the wood and its combustion.
        sensible_loss: Loss with the hot flue gas.
        flue_temp_f: Temperature of the gas as it enters the flue.
        flue_flow_lb_per_h: Flow of dry gas up the flue.
    """

    heat_btu_per_h: np.ndarray
    fuel_btu_per_h: np.ndarray
    chemical_loss: np.ndarray
    latent_loss: np.ndarray
    sensible_loss: np.ndarray
    flue_temp_f: np.ndarray
    flue_flow_lb_per_h: np.ndarray

    @property
    def efficiency(self) -> np.ndarray:
        """Heat that reaches the room divided by the energy in the wood."""
        return np.asarray(self.heat_btu_per_h / self.fuel_btu_per_h)


@dataclasses.dataclass(frozen=True)
class WoodStove:
    """A wood stove burning at a steady rate.

    Attributes:
        flue_leak_lb_per_h: Flue gas flow that does not depend on the burn rate.
        flue_gas_lb_per_lb: Flue gas added per lb of dry wood.
        clean_chemical_loss: Unburned share of the wood's energy at a high burn rate.
        smolder_chemical_loss: Additional unburned share as the burn rate approaches zero.

    Example:
        >>> stove = WoodStove.from_type(StoveType.NONCATALYTIC)
        >>> round(float(stove.run_at_burn_rate(4, wood_moisture=0.2).efficiency), 2)
        0.7
    """

    flue_leak_lb_per_h: float
    flue_gas_lb_per_lb: float
    clean_chemical_loss: float
    smolder_chemical_loss: float

    def __post_init__(self) -> None:
        check_not_negative(flue_leak_lb_per_h=self.flue_leak_lb_per_h, flue_gas_lb_per_lb=self.flue_gas_lb_per_lb)
        if self.flue_leak_lb_per_h + self.flue_gas_lb_per_lb == 0:
            raise ValueError("A stove needs some flue gas.")
        check_share(clean_chemical_loss=self.clean_chemical_loss, smolder_chemical_loss=self.smolder_chemical_loss)
        if self.clean_chemical_loss + self.smolder_chemical_loss >= 1:
            raise ValueError("The chemical losses together must be below 1.")

    @classmethod
    def from_type(cls, stove_type: StoveType) -> "WoodStove":
        """Creates a typical stove of the given type.

        Args:
            stove_type (StoveType): Kind of stove.

        Returns:
            WoodStove: The average stove of that kind in laboratory tests.
        """
        return TYPICAL_STOVES[stove_type]

    @classmethod
    def from_certification(
        cls,
        dry_burn_rates_lb_per_h: Sequence[float],
        air_fuel_ratios: Sequence[float],
        combustion_efficiencies: Sequence[float],
    ) -> "WoodStove":
        """Creates a stove from its certification report, which US manufacturers must publish.

        Args:
            dry_burn_rates_lb_per_h (Sequence[float]): Burn rate of each test run. At least two must differ.
            air_fuel_ratios (Sequence[float]): Mass of air per mass of dry wood in each run.
            combustion_efficiencies (Sequence[float]): Combustion efficiency of each run as a fraction, on the higher
                heating value.

        Returns:
            WoodStove: A stove whose airflow is a straight line through the runs and whose chemical loss is their
            average. Neither the leak nor the slope of the line is negative, because less air than none cannot flow.

        Raises:
            ValueError: The runs do not match, have impossible values or all have the same burn rate.
        """
        burn_rates, air_ratios, efficiencies = (
            np.asarray(values, dtype=float)
            for values in (dry_burn_rates_lb_per_h, air_fuel_ratios, combustion_efficiencies)
        )
        if not burn_rates.shape == air_ratios.shape == efficiencies.shape or burn_rates.ndim != 1:
            raise ValueError("Each run needs a burn rate, an air-fuel ratio and a combustion efficiency.")
        check_positive(dry_burn_rates_lb_per_h=burn_rates, air_fuel_ratios=air_ratios)
        if not np.all((efficiencies > 0) & (efficiencies <= 1)):
            raise ValueError("combustion_efficiencies must be fractions above 0 and at most 1, such as 0.95.")
        if len(set(burn_rates)) < 2:
            raise ValueError("At least two runs with different burn rates are needed.")
        flue_flows_lb_per_h = (air_ratios + 1) * burn_rates  # The wood itself becomes gas.
        line = np.column_stack([np.ones_like(burn_rates), burn_rates])
        leak, slope = optimize.nnls(line, flue_flows_lb_per_h)[0]
        return cls(float(leak), float(slope), 1 - float(np.mean(efficiencies)), 0.0)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return EnergySource.WOOD

    def run_at_burn_rate(
        self,
        dry_burn_rate_lb_per_h: Numbers,
        *,
        wood_moisture: Numbers = 0.18,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> StoveOperatingPoint:
        """Computes performance at a steady burn rate.

        Args:
            dry_burn_rate_lb_per_h (float | np.ndarray): Wood burned per hour, without its water. Must be positive.
            wood_moisture (float | np.ndarray): Share of the wood's total weight that is water.
            room_temp_f (float | np.ndarray): Room temperature.

        Returns:
            StoveOperatingPoint: Performance averaged over a load of wood.

        Raises:
            ValueError: A burn rate is not positive, or the wood is too wet to burn.
        """
        check_finite(room_temp_f=room_temp_f)
        burn_rate, moisture, room_temp_f = broadcast_floats(dry_burn_rate_lb_per_h, wood_moisture, room_temp_f)
        if np.any(burn_rate <= 0):
            raise ValueError("dry_burn_rate_lb_per_h must be positive.")
        if not np.all((moisture >= 0) & (moisture < 1)):
            raise ValueError("wood_moisture must be at least 0 and below 1.")
        chemical_loss = self.clean_chemical_loss + self.smolder_chemical_loss * np.exp(
            -burn_rate / SMOLDER_BURN_RATE_LB_PER_H
        )
        latent_loss = compute_latent_loss(moisture)
        if np.any(is_too_wet := chemical_loss + latent_loss >= 1):
            raise ValueError(f"Wood with a moisture of {moisture[is_too_wet].min():.0%} has no heat to spare.")
        flue_flow_lb_per_h = self.flue_leak_lb_per_h + self.flue_gas_lb_per_lb * burn_rate
        flue_capacity_btu_per_h_per_f = compute_flue_capacity(burn_rate, flue_flow_lb_per_h, moisture)

        # The stove acts as a heat exchanger between the flue gas and a room at constant temperature.
        transfer_units = compute_conductance(flue_flow_lb_per_h) / flue_capacity_btu_per_h_per_f
        sensible_heat = 1 - chemical_loss - latent_loss
        sensible_loss = sensible_heat * np.exp(-transfer_units)
        efficiency = sensible_heat - sensible_loss
        fuel_btu_per_h = burn_rate * WOOD_HEATING_VALUE_BTU_PER_LB
        flue_temp_f = room_temp_f + sensible_loss * fuel_btu_per_h / flue_capacity_btu_per_h_per_f
        return StoveOperatingPoint(
            heat_btu_per_h=np.asarray(efficiency * fuel_btu_per_h),
            fuel_btu_per_h=np.asarray(fuel_btu_per_h),
            chemical_loss=np.asarray(chemical_loss),
            latent_loss=np.asarray(latent_loss),
            sensible_loss=np.asarray(sensible_loss),
            flue_temp_f=np.asarray(flue_temp_f),
            flue_flow_lb_per_h=np.asarray(flue_flow_lb_per_h),
        )


# Typical stoves, from `python -m studies.validate_stove`.
TYPICAL_STOVES = {
    StoveType.CONVENTIONAL: WoodStove(
        flue_leak_lb_per_h=19.46, flue_gas_lb_per_lb=4.71, clean_chemical_loss=0.119, smolder_chemical_loss=0.311
    ),
    StoveType.NONCATALYTIC: WoodStove(
        flue_leak_lb_per_h=0.0, flue_gas_lb_per_lb=12.33, clean_chemical_loss=0.037, smolder_chemical_loss=0.403
    ),
    StoveType.CATALYTIC: WoodStove(
        flue_leak_lb_per_h=19.00, flue_gas_lb_per_lb=4.10, clean_chemical_loss=0.058, smolder_chemical_loss=0.0
    ),
    StoveType.OPEN_FIREPLACE: WoodStove(
        flue_leak_lb_per_h=231.5, flue_gas_lb_per_lb=6.65, clean_chemical_loss=0.090, smolder_chemical_loss=0.0
    ),
}

# Efficiency measured in occupied homes over that of this model at the same burn rate, from four conventional and five
# certified (noncatalytic and catalytic) stoves. See `python -m studies.validate_stove`.
CONVENTIONAL_HOME_FACTOR = 0.84
CERTIFIED_HOME_FACTOR = 0.91
_HOME_FACTORS = {
    StoveType.CONVENTIONAL: CONVENTIONAL_HOME_FACTOR,
    StoveType.NONCATALYTIC: CERTIFIED_HOME_FACTOR,
    StoveType.CATALYTIC: CERTIFIED_HOME_FACTOR,
    # ASSUMED: like a conventional stove. No fireplace was measured in a home.
    StoveType.OPEN_FIREPLACE: CONVENTIONAL_HOME_FACTOR,
}

# Room heat drawn up the chimney after a fire dies, with the stove's air inlet left open or closed. Midpoints for three
# modern stoves measured in Germany. See docs/wood-stove-model.md.
CHIMNEY_LOSS_AIR_OPEN_BTU = 14_300
CHIMNEY_LOSS_AIR_CLOSED_BTU = 8_200


@dataclasses.dataclass(frozen=True)
class InstalledWoodStove:
    """A wood stove whose efficiency is corrected for use in a home.

    Attributes:
        stove: Laboratory model of the stove.
        home_factor: Efficiency in the home over that in the laboratory, at the same burn rate.

    Example:
        >>> stove = InstalledWoodStove.from_type(StoveType.NONCATALYTIC)
        >>> round(float(stove.run_at_burn_rate(4, wood_moisture=0.2).efficiency), 2)
        0.63
    """

    stove: WoodStove
    home_factor: float

    def __post_init__(self) -> None:
        check_positive(home_factor=self.home_factor)

    @classmethod
    def from_type(cls, stove_type: StoveType, stove: WoodStove | None = None) -> "InstalledWoodStove":
        """Creates a stove with the average correction for its type.

        Args:
            stove_type (StoveType): Kind of stove.
            stove (WoodStove | None): Laboratory model, such as one from a certification report. None uses the typical
                stove of that kind.

        Returns:
            InstalledWoodStove: The stove in a home.
        """
        return cls(stove or WoodStove.from_type(stove_type), _HOME_FACTORS[stove_type])

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.stove.energy_source

    def run_at_burn_rate(
        self,
        dry_burn_rate_lb_per_h: Numbers,
        *,
        wood_moisture: Numbers = 0.18,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> StoveOperatingPoint:
        """Computes performance at a steady burn rate. See WoodStove.run_at_burn_rate().

        Args:
            dry_burn_rate_lb_per_h (float | np.ndarray): Wood burned per hour, without its water. Must be positive.
            wood_moisture (float | np.ndarray): Share of the wood's total weight that is water.
            room_temp_f (float | np.ndarray): Room temperature.

        Returns:
            StoveOperatingPoint: That of the laboratory model, with less heat for the room.
        """
        laboratory = self.stove.run_at_burn_rate(
            dry_burn_rate_lb_per_h, wood_moisture=wood_moisture, room_temp_f=room_temp_f
        )
        return laboratory._replace(heat_btu_per_h=np.asarray(self.home_factor * laboratory.heat_btu_per_h))


def _compute_flue_water(wood_moisture: Numbers) -> np.ndarray:
    """Computes the water in the flue gas in lb per lb of dry wood: that in the wood and that from its hydrogen."""
    return WATER_FROM_HYDROGEN_LB_PER_LB + np.divide(wood_moisture, 1 - np.asarray(wood_moisture))


def compute_latent_loss(wood_moisture: Numbers) -> np.ndarray:
    """Computes the share of the wood's energy that leaves as water vapor.

    Args:
        wood_moisture (float | np.ndarray): Share of the wood's total weight that is water.

    Returns:
        np.ndarray: The loss as a fraction of the higher heating value.
    """
    return _compute_flue_water(wood_moisture) * _LATENT_HEAT_BTU_PER_LB / WOOD_HEATING_VALUE_BTU_PER_LB


def compute_flue_capacity(
    dry_burn_rate_lb_per_h: Numbers, flue_flow_lb_per_h: Numbers, wood_moisture: Numbers
) -> np.ndarray:
    """Computes the heat capacity flow of the flue gas and its water vapor, in Btu/h per F.

    Args:
        dry_burn_rate_lb_per_h (float | np.ndarray): Dry wood burned.
        flue_flow_lb_per_h (float | np.ndarray): Flow of dry gas up the flue.
        wood_moisture (float | np.ndarray): Share of the wood's total weight that is water.

    Returns:
        np.ndarray: Heat capacity flow in Btu/h per F.
    """
    return (
        np.asarray(flue_flow_lb_per_h) * _DRY_FLUE_GAS_CAPACITY_BTU_PER_LB_F
        + np.asarray(dry_burn_rate_lb_per_h) * _compute_flue_water(wood_moisture) * _WATER_VAPOR_CAPACITY_BTU_PER_LB_F
    )


def compute_conductance(flue_flow_lb_per_h: Numbers) -> np.ndarray:
    """Computes the heat transfer from the fire to the room per degree, in Btu/h per F.

    Args:
        flue_flow_lb_per_h (float | np.ndarray): Flow of dry gas up the flue.

    Returns:
        np.ndarray: Conductance in Btu/h per F.
    """
    return CONDUCTANCE_COEFFICIENT * np.power(flue_flow_lb_per_h, CONDUCTANCE_EXPONENT)


def compute_surface_heat_flux(surface_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
    """Computes the heat that a hot surface gives a room, by radiation and natural convection.

    Args:
        surface_temp_f (float | np.ndarray): Average surface temperature.
        room_temp_f (float | np.ndarray): Room temperature.

    Returns:
        np.ndarray: Heat per area, in Btu/h per ft2.
    """
    surface_r = np.asarray(surface_temp_f, dtype=float) + FAHRENHEIT_TO_RANKINE
    room_r = np.asarray(room_temp_f, dtype=float) + FAHRENHEIT_TO_RANKINE
    radiation = _SURFACE_EMISSIVITY * _STEFAN_BOLTZMANN_BTU_PER_H_PER_FT2_R4 * (surface_r**4 - room_r**4)
    return radiation + _CONVECTION_COEFFICIENT * np.maximum(surface_r - room_r, 0.0) ** (4 / 3)
