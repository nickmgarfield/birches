"""Heat pumps as they perform in real homes.

Heat pumps in homes use more electricity than laboratory tests suggest. InstalledHeatPump corrects HeatPump with factors
measured in homes. See docs/installed-heat-pump-model.md.

Typical usage example:

  heat_pump = HeatPump(nominal_heat_btu_per_h=20_000)
  typical = InstalledHeatPump.from_system_type(heat_pump, HeatPumpSystemType.DUCTLESS_SINGLE_ZONE)
  typical.run_at_load(load_btu_per_h=10_000, outdoor_temp_f=23)

  # Half of all installations fall between these two.
  poor = InstalledHeatPump.from_system_type(heat_pump, HeatPumpSystemType.DUCTED, percentile=25)
  good = InstalledHeatPump.from_system_type(heat_pump, HeatPumpSystemType.DUCTED, percentile=75)
"""

import dataclasses
import enum

import numpy as np

from birches.common.arrays import Numbers
from birches.common.checks import check_positive
from birches.heat_pump.laboratory import HeatPump
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint


class HeatPumpSystemType(enum.Enum):
    """How a heat pump delivers heat: through ducts, or from one or more ductless indoor units."""

    DUCTLESS_SINGLE_ZONE = "ductless_single_zone"
    DUCTLESS_MULTI_ZONE = "ductless_multi_zone"
    DUCTED = "ducted"


_PERCENTILES = (25, 50, 75)
# COP in homes divided by laboratory COP, at the percentiles above. These and the temperature factors come from `python
# -m studies.validate_installed`. The spread for single-zone systems is from 111 units in Maine, because the
# home-by-home data include only eight.
FIELD_FACTORS = {
    HeatPumpSystemType.DUCTLESS_SINGLE_ZONE: (0.83, 1.03, 1.19),
    HeatPumpSystemType.DUCTLESS_MULTI_ZONE: (0.58, 0.74, 1.03),
    HeatPumpSystemType.DUCTED: (0.60, 0.75, 0.86),
}

# How the factor changes with outdoor temperature, relative to its value near 25 F.
FACTOR_TEMPS_F = (6.2, 16.2, 25.4, 34.2, 46.3)
TEMPERATURE_FACTORS = (1.10, 1.05, 1.0, 0.97, 0.83)


def compute_temperature_factor(outdoor_temp_f: Numbers) -> np.ndarray:
    """Computes how the field factor changes with outdoor temperature, relative to 25 F.

    Args:
        outdoor_temp_f (float | np.ndarray): Outdoor temperature.

    Returns:
        np.ndarray: Multiplier for the field factor. Constant beyond the range of measured temperatures.
    """
    return np.interp(outdoor_temp_f, FACTOR_TEMPS_F, TEMPERATURE_FACTORS)


@dataclasses.dataclass(frozen=True)
class InstalledHeatPump:
    """A heat pump with its efficiency corrected for real homes. Use this, and not HeatPump, to estimate energy bills.

    Attributes:
        heat_pump: The heat pump as tested in a laboratory.
        field_factor: COP in the home divided by laboratory COP, at about 25 F outdoors.

    Example:
        >>> heat_pump = HeatPump(nominal_heat_btu_per_h=24_000)
        >>> installed = InstalledHeatPump.from_system_type(heat_pump, HeatPumpSystemType.DUCTED)
        >>> round(float(installed.run_at_load(12_000, outdoor_temp_f=17).cop), 1)
        2.1
    """

    heat_pump: HeatPump
    field_factor: float

    def __post_init__(self) -> None:
        check_positive(field_factor=self.field_factor)

    @classmethod
    def from_system_type(
        cls, heat_pump: HeatPump, system_type: HeatPumpSystemType, percentile: float = 50
    ) -> "InstalledHeatPump":
        """Creates an installed heat pump of average quality, or of the quality you choose.

        Args:
            heat_pump (HeatPump): The heat pump as tested in a laboratory.
            system_type (HeatPumpSystemType): Ducted, ductless single-zone or ductless multi-zone.
            percentile (float): Quality of the installation compared with those measured, from 25 (worse than most) to
                75 (better than most).

        Returns:
            InstalledHeatPump: The installed heat pump.

        Raises:
            ValueError: percentile is not between 25 and 75.
        """
        if not _PERCENTILES[0] <= percentile <= _PERCENTILES[-1]:
            raise ValueError("percentile must be between 25 and 75.")
        return cls(heat_pump, float(np.interp(percentile, _PERCENTILES, FIELD_FACTORS[system_type])))

    @property
    def energy_source(self) -> EnergySource:
        """What the heat pump runs on."""
        return self.heat_pump.energy_source

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the heating capacity, which is the same as in the laboratory.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Room temperature.

        Returns:
            np.ndarray: Heating capacity in Btu/h.
        """
        return self.heat_pump.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes the heat output and electricity use at a given heating load.

        Args:
            load_btu_per_h (float | np.ndarray): Heating load on the heat pump.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            OperatingPoint: Averages that include fans, defrosting and standby power, but not backup resistance heat.
        """
        laboratory = self.heat_pump.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        factor = self.field_factor * compute_temperature_factor(outdoor_temp_f)
        return laboratory._replace(power_kw=np.asarray(laboratory.power_kw / factor))

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the power draw while the compressor is running. See HeatPump.compute_running_power().

        Args:
            load_btu_per_h (float | np.ndarray): Heating load on the heat pump.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            np.ndarray: Power draw in kW, with the same correction as run_at_load().
        """
        laboratory = self.heat_pump.compute_running_power(
            load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        )
        return np.asarray(laboratory / (self.field_factor * compute_temperature_factor(outdoor_temp_f)))
