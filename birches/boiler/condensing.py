"""Fuel use of condensing boilers, which burn propane or natural gas.

The efficiency depends on how cool the water returns from the house. See docs/duct-propane-model.md.

Typical usage example:

  boiler = CondensingBoiler(nominal_heat_btu_per_h=85_000, return_water_temp_f=130)
  result = boiler.run_at_load(load_btu_per_h=14_000)
"""

import dataclasses

import numpy as np

from birches.boiler.oil import TYPICAL_WATER_TEMP_DROP_F, OilBoiler, check_water_temp
from birches.common.checks import check_finite, check_not_negative, check_positive, check_share
from birches.fuel import PROPANE, Fuel, compute_flue_loss
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint

# Fitted by validate_ducts.fit_condensing_boiler to one condensing gas boiler.
_CONDENSING_OXYGEN = 0.05
_CONDENSING_APPROACH_F = -1.9
_CONDENSING_JACKET_LOSS = 0.011
# Idle loss of the same boiler, whose water reached 180 F (https://doi.org/10.2172/924431, test 11-9).
_CONDENSING_IDLE_LOSS = 0.0060

# Baseboards sized for 180 F water, on an average winter day.
_TYPICAL_RETURN_WATER_TEMP_F = 150.0


@dataclasses.dataclass(frozen=True)
class CondensingBoiler:
    """A condensing boiler that supplies baseboards, radiators or heated floors.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously.
        return_water_temp_f: Temperature of the water as it comes back from the house.
        fuel: Propane or natural gas.
        oxygen_fraction: Oxygen in the dry flue gas, by volume.
        approach_f: Flue gas temperature less return water temperature.
        jacket_loss: Heat lost through the cabinet while the burner is on, as a fraction of the fuel.
        idle_loss_fraction: Fuel needed to keep the boiler warm with no load, as a fraction of the fuel used with the
            burner on continuously. This is its value with water leaving at 180 F in a room at 70 F. It shrinks with
            cooler water.
        water_temp_drop_f: How much the water cools on its way through the house.
        baseboard_rating_btu_per_h: Rated heat output of all baseboards together with water at 180 F on average. It
            limits the heat that reaches the rooms, more so with cooler water. None assumes that the baseboards emit all
            that the boiler gives.

    Example:
        >>> boiler = CondensingBoiler(nominal_heat_btu_per_h=85_000)
        >>> boiler.compute_steady_efficiency([110, 150]).round(2).tolist()
        [0.93, 0.89]
    """

    nominal_heat_btu_per_h: float
    return_water_temp_f: float = _TYPICAL_RETURN_WATER_TEMP_F
    fuel: Fuel = PROPANE
    oxygen_fraction: float = _CONDENSING_OXYGEN
    approach_f: float = _CONDENSING_APPROACH_F
    jacket_loss: float = _CONDENSING_JACKET_LOSS
    idle_loss_fraction: float = _CONDENSING_IDLE_LOSS
    water_temp_drop_f: float = TYPICAL_WATER_TEMP_DROP_F
    baseboard_rating_btu_per_h: float | None = None

    def __post_init__(self):
        check_positive(
            nominal_heat_btu_per_h=self.nominal_heat_btu_per_h,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
        check_not_negative(water_temp_drop_f=self.water_temp_drop_f)
        check_water_temp(return_water_temp_f=self.return_water_temp_f, supply_water_temp_f=self.supply_water_temp_f)
        check_finite(approach_f=self.approach_f)
        check_share(jacket_loss=self.jacket_loss)
        if not 0 <= self.idle_loss_fraction < 1:
            raise ValueError("idle_loss_fraction must be at least 0 and below 1.")
        if not 0 < self.compute_steady_efficiency(self.return_water_temp_f) <= 1:
            raise ValueError(
                "The losses leave no heat, or more than the fuel holds. Check the flue gas and jacket_loss."
            )

    @property
    def supply_water_temp_f(self) -> float:
        """Temperature of the water as it leaves for the house, which is the hottest in the boiler."""
        return self.return_water_temp_f + self.water_temp_drop_f

    def compute_steady_efficiency(self, return_water_temp_f) -> np.ndarray:
        """Computes the efficiency with the burner on, for water returning at a given temperature.

        Args:
            return_water_temp_f (float | np.ndarray): Temperature of the water that enters the boiler.

        Returns:
            np.ndarray: Efficiency on the higher heating value, after the losses of the flue and the jacket.
        """
        flue_temp_f = np.asarray(return_water_temp_f, dtype=float) + self.approach_f
        return 1 - self.jacket_loss - compute_flue_loss(self.fuel, flue_temp_f, self.oxygen_fraction)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.fuel.source

    def compute_max_heat(self, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat for the rooms, which the baseboards may limit.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        return self._create_reference().compute_max_heat(outdoor_temp_f, room_temp_f)

    def run_at_load(self, load_btu_per_h, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the house.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms and around the boiler, which affects the
                baseboards and the idle loss.

        Returns:
            OperatingPoint: Performance averaged over the burner's on and off periods.
        """
        result = self._create_reference().run_at_load(load_btu_per_h, outdoor_temp_f, room_temp_f)
        steady_efficiency = self.compute_steady_efficiency(self.return_water_temp_f)
        return result._replace(fuel_btu_per_h=result.fuel_btu_per_h / steady_efficiency)

    def _create_reference(self) -> OilBoiler:
        """Creates a boiler without flue losses, whose treatment of idle losses and electricity applies unchanged."""
        return OilBoiler(
            self.nominal_heat_btu_per_h,
            steady_efficiency=1.0,
            idle_loss_fraction=self.idle_loss_fraction,
            # The idle loss was measured against the hottest water in the boiler, so it is scaled by it too.
            water_temp_f=self.supply_water_temp_f,
            water_temp_drop_f=self.water_temp_drop_f,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
