"""Fuel use of furnaces and room heaters.

A furnace heats air, which ducts carry to the rooms. A room heater is a furnace without ducts. The method, its accuracy
and its limits are described in docs/duct-propane-model.md.

Typical usage example:

  ducts = DuctSystem.from_house(floor_area_ft2=1600, location=DuctLocation.BASEMENT)
  furnace = Furnace(nominal_heat_btu_per_h=60_000, rated_efficiency=0.95, ducts=ducts)
  result = furnace.run_at_load(load_btu_per_h=17_000, outdoor_temp_f=25)
  gallons_per_hour = result.fuel_btu_per_h / furnace.fuel.btu_per_unit

Numeric arguments may be scalars or arrays, and are broadcast together. Efficiencies use the higher heating value.
"""

import dataclasses

import numpy as np

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_not_negative, check_positive, check_share
from birches.common.units import AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM, BTU_PER_KWH
from birches.fuel import PROPANE, Fuel
from birches.furnace.ducts import DuctSystem
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint

# Loss of steady efficiency as installed, from nine furnaces tested in homes and then in a laboratory
# (https://doi.org/10.2172/1220425). The midpoint of two estimates, 0.012 and 0.064.
TYPICAL_INSTALLED_LOSS = 0.038

# The middle of the temperature rise that most of the same furnaces were designed for or exceeded.
_TYPICAL_TEMP_RISE_F = 60.0
# 510 W per 1,000 cfm, a typical value from field studies (LBNL, https://doi.org/10.2172/860385).
_FAN_POWER_KW_PER_CFM = 0.510 / 1000


@dataclasses.dataclass(frozen=True)
class Furnace:
    """A furnace or room heater with one firing rate.

    The efficiency comes from the label, so any fuel will do. The loss of installation was measured on furnaces that
    burned natural gas, and is assumed to hold for other fuels.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously.
        rated_efficiency: Annual fuel utilization efficiency (AFUE) from the label, as a fraction.
        fuel: What the furnace burns.
        installed_loss: Efficiency lost to poor adjustment and undersized ducts. Zero for a perfect installation.
        temp_rise_f: How much the furnace warms the air. Sets the airflow.
        fan_power_kw_per_cfm: Electricity used by the fan per unit of airflow.
        ducts: Ducts outside the heated space. None for a room heater, or for ducts inside the heated space.

    Example:
        >>> ducts = DuctSystem.from_house(floor_area_ft2=1600)
        >>> furnace = Furnace(nominal_heat_btu_per_h=60_000, rated_efficiency=0.95, ducts=ducts)
        >>> result = furnace.run_at_load(17_000, outdoor_temp_f=25)
        >>> round(float(result.fuel_efficiency), 2)
        0.74
    """

    nominal_heat_btu_per_h: float
    rated_efficiency: float
    _: dataclasses.KW_ONLY
    fuel: Fuel = PROPANE
    installed_loss: float = TYPICAL_INSTALLED_LOSS
    temp_rise_f: float = _TYPICAL_TEMP_RISE_F
    fan_power_kw_per_cfm: float = _FAN_POWER_KW_PER_CFM
    ducts: DuctSystem | None = None

    def __post_init__(self) -> None:
        check_positive(nominal_heat_btu_per_h=self.nominal_heat_btu_per_h, temp_rise_f=self.temp_rise_f)
        check_share(rated_efficiency=self.rated_efficiency, installed_loss=self.installed_loss)
        check_not_negative(fan_power_kw_per_cfm=self.fan_power_kw_per_cfm)
        if not 0 < self.rated_efficiency - self.installed_loss <= 1:
            raise ValueError("rated_efficiency less installed_loss must be above 0 and at most 1.")

    @property
    def airflow_cfm(self) -> float:
        """Airflow while the furnace runs."""
        return self.nominal_heat_btu_per_h / (AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM * self.temp_rise_f)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.fuel.source

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat that reaches the rooms, after the losses of the ducts.

        Zero where the ducts lose more than the furnace gives, as long bare ducts in a cold attic can.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        if self.ducts is None:
            return np.full(
                np.broadcast_shapes(np.shape(outdoor_temp_f), np.shape(room_temp_f)), float(self.nominal_heat_btu_per_h)
            )
        ducts = self.ducts.run_at_heat(
            self.nominal_heat_btu_per_h,
            airflow_cfm=self.airflow_cfm,
            outdoor_temp_f=outdoor_temp_f,
            room_temp_f=room_temp_f,
        )
        return np.asarray(self.nominal_heat_btu_per_h * np.maximum(ducts.distribution_efficiency, 0.0))

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the house.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which affects only the ducts.
            room_temp_f (float | np.ndarray): Room temperature, which affects only the ducts.

        Returns:
            OperatingPoint: Performance averaged over the burner's on and off periods. The heat is what is left after
            the losses of the ducts. If the ducts lose all of it, the furnace runs without a break and the whole load
            is unmet.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, max_heat_btu_per_h = broadcast_floats(
            load_btu_per_h, self.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)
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
        return OperatingPoint.from_values(
            heat_btu_per_h=heat_btu_per_h,
            power_kw=power_kw,
            fuel_btu_per_h=fuel_btu_per_h,
            unmet_load_btu_per_h=load_btu_per_h - heat_btu_per_h,
        )

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity that the fan draws while the furnace runs.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW, which is the same at any load. Zero without a load.

        Raises:
            ValueError: A load is negative.
        """
        point = self.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        fan_power_kw = self.fan_power_kw_per_cfm * self.airflow_cfm
        # A missing value stays missing.
        return np.asarray(np.where(point.power_kw > 0, fan_power_kw, 0.0) + 0.0 * point.power_kw)
