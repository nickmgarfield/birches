"""Electric baseboards and other resistance heaters, which turn all their electricity into heat."""

import dataclasses

import numpy as np

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_positive
from birches.common.units import BTU_PER_KWH
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint


@dataclasses.dataclass(frozen=True)
class ElectricHeater:
    """Resistance heaters in the rooms.

    Attributes:
        max_heat_btu_per_h: Heat output of all of them together.

    Example:
        >>> heater = ElectricHeater(max_heat_btu_per_h=20_000)
        >>> round(float(heater.run_at_load(6_824, outdoor_temp_f=17).power_kw), 1)
        2.0
    """

    max_heat_btu_per_h: float

    def __post_init__(self) -> None:
        check_positive(max_heat_btu_per_h=self.max_heat_btu_per_h)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return EnergySource.ELECTRICITY

    def compute_max_heat(
        self, outdoor_temp_f: Numbers | None = None, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the most heat the heaters can deliver. The temperatures do not matter.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h, in the shape of the temperatures.
        """
        return np.full(
            np.broadcast_shapes(np.shape(0.0 if outdoor_temp_f is None else outdoor_temp_f), np.shape(room_temp_f)),
            float(self.max_heat_btu_per_h),
        )

    def run_at_load(
        self,
        load_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers | None = None,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> OperatingPoint:
        """Computes performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            OperatingPoint: Heat delivered, electricity used and load left unmet.

        Raises:
            ValueError: A load is negative.
        """
        # The temperatures only give the result its shape.
        load, *_ = broadcast_floats(load_btu_per_h, 0.0 if outdoor_temp_f is None else outdoor_temp_f, room_temp_f)
        if np.any(load < 0):
            raise ValueError("Loads must not be negative.")
        heat = np.minimum(load, self.max_heat_btu_per_h)
        return OperatingPoint.from_values(
            heat_btu_per_h=heat, power_kw=heat / BTU_PER_KWH, fuel_btu_per_h=0.0, unmet_load_btu_per_h=load - heat
        )

    def compute_running_power(
        self,
        load_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers | None = None,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> np.ndarray:
        """Computes the electricity drawn while meeting a load, which is the average, because thermostats share it out.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW.

        Raises:
            ValueError: A load is negative.
        """
        return self.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f).power_kw
