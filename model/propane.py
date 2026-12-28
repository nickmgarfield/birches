"""Fuel use of propane furnaces, room heaters and condensing boilers.

A furnace heats air, which ducts carry to the rooms. A room heater is a furnace without ducts. A condensing boiler heats
water, and its efficiency depends on how cool that water returns. The method, its accuracy and its limits are described
in docs/ducts-and-propane.md.

Typical usage example:

  ducts = DuctSystem.from_house(floor_area_ft2=1600, location=DuctLocation.BASEMENT)
  furnace = PropaneFurnace(nominal_heat_btu_per_h=60_000, rated_efficiency=0.95, ducts=ducts)
  result = furnace.run_at_load(load_btu_per_h=17_000, outdoor_temp_f=25)
  gallons_per_hour = result.fuel_btu_per_h / BTU_PER_GALLON_PROPANE

Numeric arguments may be scalars or arrays, and are broadcast together. Efficiencies use the higher heating value.
"""

import dataclasses

import numpy as np

from model.boiler import OilBoiler
from model.combustion import PROPANE, Fuel, compute_flue_loss
from model.ducts import DuctSystem
from model.equipment import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint
from model.units import AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM, BTU_PER_KWH

# Loss of steady efficiency as installed, from nine furnaces tested in homes and then in a laboratory
# (https://doi.org/10.2172/1220425). The midpoint of two estimates, 0.012 and 0.064.
TYPICAL_INSTALLED_LOSS = 0.038

# The middle of the temperature rise that most of the same furnaces were designed for or exceeded.
_TYPICAL_TEMP_RISE_F = 60.0
# 510 W per 1,000 cfm, a typical value from field studies (LBNL, https://doi.org/10.2172/860385).
_FAN_POWER_KW_PER_CFM = 0.510 / 1000

# Fitted by validate_ducts.fit_condensing_boiler to one condensing gas boiler.
_CONDENSING_OXYGEN = 0.05
_CONDENSING_APPROACH_F = -1.9
_CONDENSING_JACKET_LOSS = 0.011
# Same boiler (https://doi.org/10.2172/924431).
_CONDENSING_IDLE_LOSS = 0.0060

# Baseboards sized for 180 F water, on an average winter day.
_TYPICAL_RETURN_WATER_TEMP_F = 150.0


@dataclasses.dataclass(frozen=True)
class PropaneFurnace:
    """A propane furnace or room heater with one firing rate.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously.
        rated_efficiency: Annual fuel utilization efficiency (AFUE) from the label, as a fraction.
        installed_loss: Efficiency lost to poor adjustment and undersized ducts. Zero for a perfect installation.
        temp_rise_f: How much the furnace warms the air. Sets the airflow.
        fan_power_kw_per_cfm: Electricity used by the fan per unit of airflow.
        ducts: Ducts outside the heated space. None for a room heater, or for ducts inside the heated space.
    """

    nominal_heat_btu_per_h: float
    rated_efficiency: float
    installed_loss: float = TYPICAL_INSTALLED_LOSS
    temp_rise_f: float = _TYPICAL_TEMP_RISE_F
    fan_power_kw_per_cfm: float = _FAN_POWER_KW_PER_CFM
    ducts: DuctSystem | None = None

    def __post_init__(self):
        if self.nominal_heat_btu_per_h <= 0 or self.temp_rise_f <= 0:
            raise ValueError("nominal_heat_btu_per_h and temp_rise_f must be positive.")
        if not 0 < self.rated_efficiency - self.installed_loss <= 1:
            raise ValueError("rated_efficiency less installed_loss must be above 0 and at most 1.")

    @property
    def airflow_cfm(self) -> float:
        """Airflow while the furnace runs."""
        return self.nominal_heat_btu_per_h / (AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM * self.temp_rise_f)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return EnergySource.PROPANE

    def compute_max_heat(self, outdoor_temp_f, room_temp_f=RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat that reaches the rooms, after the losses of the ducts.

        Zero where the ducts lose more than the furnace gives, as long bare ducts in a cold attic can.
        """
        if self.ducts is None:
            return np.full(
                np.broadcast_shapes(np.shape(outdoor_temp_f), np.shape(room_temp_f)), float(self.nominal_heat_btu_per_h)
            )
        ducts = self.ducts.run_at_heat(self.nominal_heat_btu_per_h, self.airflow_cfm, outdoor_temp_f, room_temp_f)
        return self.nominal_heat_btu_per_h * np.maximum(ducts.distribution_efficiency, 0.0)

    def run_at_load(self, load_btu_per_h, outdoor_temp_f, room_temp_f=RATING_ROOM_TEMP_F) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h: Heat needed by the house.
            outdoor_temp_f: Outdoor temperature, which affects only the ducts.
            room_temp_f: Room temperature, which affects only the ducts.

        Returns:
            Performance averaged over the burner's on and off periods. The heat is what benefits the house. If the ducts
            lose all of it, the furnace runs without a break and the whole load is unmet.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, max_heat_btu_per_h = np.broadcast_arrays(
            np.asarray(load_btu_per_h, dtype=float), self.compute_max_heat(outdoor_temp_f, room_temp_f)
        )
        if np.any(load_btu_per_h < 0):
            raise ValueError("Loads must not be negative.")
        on_fraction = np.minimum(
            np.divide(
                load_btu_per_h,
                max_heat_btu_per_h,
                out=np.where(load_btu_per_h > 0, 1.0, 0.0),
                where=max_heat_btu_per_h != 0,
            ),
            1.0,
        )
        heat_btu_per_h = np.minimum(load_btu_per_h, max_heat_btu_per_h)
        power_kw = on_fraction * self.fan_power_kw_per_cfm * self.airflow_cfm
        # The fan's electricity also ends up as heat in the air, so the burner supplies a little less.
        fuel_btu_per_h = (on_fraction * self.nominal_heat_btu_per_h - power_kw * BTU_PER_KWH) / (
            self.rated_efficiency - self.installed_loss
        )
        return OperatingPoint(heat_btu_per_h, power_kw, fuel_btu_per_h, load_btu_per_h - heat_btu_per_h)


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
            burner on continuously.
    """

    nominal_heat_btu_per_h: float
    return_water_temp_f: float = _TYPICAL_RETURN_WATER_TEMP_F
    fuel: Fuel = PROPANE
    oxygen_fraction: float = _CONDENSING_OXYGEN
    approach_f: float = _CONDENSING_APPROACH_F
    jacket_loss: float = _CONDENSING_JACKET_LOSS
    idle_loss_fraction: float = _CONDENSING_IDLE_LOSS

    def compute_steady_efficiency(self, return_water_temp_f) -> np.ndarray:
        """Computes the efficiency with the burner on, for water returning at a given temperature."""
        flue_temp_f = np.asarray(return_water_temp_f, dtype=float) + self.approach_f
        return 1 - self.jacket_loss - compute_flue_loss(self.fuel, flue_temp_f, self.oxygen_fraction)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.fuel.source

    def compute_max_heat(self, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat the boiler can deliver. The temperatures do not matter."""
        return self._create_reference().compute_max_heat(outdoor_temp_f, room_temp_f)

    def run_at_load(self, load_btu_per_h, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h: Heat needed by the house.
            outdoor_temp_f: Outdoor temperature, which does not affect a boiler.
            room_temp_f: Temperature around the boiler, which affects its idle loss.

        Returns:
            Performance averaged over the burner's on and off periods.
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
            water_temp_f=self.return_water_temp_f,
        )
