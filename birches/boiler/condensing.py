"""Fuel use of condensing boilers, which burn propane or natural gas.

The efficiency depends on how cool the water returns from the house. See docs/duct-propane-model.md.

Typical usage example:

  boiler = CondensingBoiler(nominal_heat_btu_per_h=85_000, return_water_temp_f=130)
  result = boiler.run_at_load(load_btu_per_h=14_000)
  gallons_per_hour = result.fuel_btu_per_h / PROPANE.btu_per_unit
"""

import dataclasses

import numpy as np

from birches.boiler.base import Boiler, check_water_temp
from birches.common.arrays import Numbers
from birches.common.checks import check_finite, check_share
from birches.fuel import PROPANE, Fuel, compute_flue_loss

# Fitted by validate_ducts.fit_condensing_boiler to one condensing gas boiler.
_CONDENSING_OXYGEN = 0.05
_CONDENSING_APPROACH_F = -1.9
_CONDENSING_JACKET_LOSS = 0.011
# Idle loss of the same boiler, whose water reached 180 F (https://doi.org/10.2172/924431, test 11-9).
_CONDENSING_IDLE_LOSS = 0.0060

# Baseboards sized for 180 F water, on an average winter day.
_TYPICAL_RETURN_WATER_TEMP_F = 150.0


@dataclasses.dataclass(frozen=True, kw_only=True)
class CondensingBoiler(Boiler):
    """A condensing boiler that supplies baseboards, radiators or heated floors.

    The constants were measured on one boiler that burned natural gas. For propane, only the chemistry of the flue gas
    changes.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously.
        return_water_temp_f: Temperature of the water as it comes back from the house.
        fuel: Propane or natural gas.
        oxygen_fraction: Oxygen in the dry flue gas, by volume.
        approach_f: Flue gas temperature less return water temperature.
        jacket_loss: Heat lost through the cabinet while the burner is on, as a fraction of the fuel.
        idle_loss_fraction: Fuel needed to keep the boiler warm with no load, as in Boiler. The other attributes are
            those of Boiler too.

    Example:
        >>> boiler = CondensingBoiler(nominal_heat_btu_per_h=85_000)
        >>> boiler.compute_steady_efficiency([110, 150]).round(2).tolist()
        [0.93, 0.89]
    """

    return_water_temp_f: float = _TYPICAL_RETURN_WATER_TEMP_F
    fuel: Fuel = PROPANE
    oxygen_fraction: float = _CONDENSING_OXYGEN
    approach_f: float = _CONDENSING_APPROACH_F
    jacket_loss: float = _CONDENSING_JACKET_LOSS
    idle_loss_fraction: float = _CONDENSING_IDLE_LOSS

    def __post_init__(self) -> None:
        super().__post_init__()
        check_water_temp(return_water_temp_f=self.return_water_temp_f, supply_water_temp_f=self.supply_water_temp_f)
        check_finite(approach_f=self.approach_f)
        check_share(jacket_loss=self.jacket_loss)
        if not 0 < self.steady_efficiency <= 1:
            raise ValueError(
                "The losses leave no heat, or more than the fuel holds. Check the flue gas and jacket_loss."
            )

    @property
    def supply_water_temp_f(self) -> float:
        """Temperature of the water as it leaves for the house, which is the hottest in the boiler."""
        return self.return_water_temp_f + self.water_temp_drop_f

    @property
    def steady_efficiency(self) -> float:
        """Efficiency with the burner on continuously, for water returning at return_water_temp_f."""
        return float(self.compute_steady_efficiency(self.return_water_temp_f))

    def compute_steady_efficiency(self, return_water_temp_f: Numbers) -> np.ndarray:
        """Computes the efficiency with the burner on, for water returning at any temperature.

        Args:
            return_water_temp_f (float | np.ndarray): Temperature of the water that enters the boiler.

        Returns:
            np.ndarray: Efficiency on the higher heating value, after the losses of the flue and the jacket.
        """
        flue_temp_f = np.asarray(return_water_temp_f, dtype=float) + self.approach_f
        return 1 - self.jacket_loss - compute_flue_loss(self.fuel, flue_temp_f, self.oxygen_fraction)
