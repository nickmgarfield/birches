"""Performance of a heat pump as installed in a home.

Heat pumps in homes use more electricity than laboratory tests suggest. This module corrects the laboratory model with
factors measured in homes. See docs/installed-heat-pump-model.md.

Typical usage example:

  heat_pump = HeatPump(nominal_heat_btu_per_h=20_000)
  typical = InstalledHeatPump.from_system_type(heat_pump, HeatPumpSystemType.DUCTLESS_SINGLE_ZONE)
  typical.run_at_load(load_btu_per_h=10_000, outdoor_temp_f=23)

  # The range that covers the middle half of installations.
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
    """How the heat is delivered to the rooms."""

    DUCTLESS_SINGLE_ZONE = "ductless_single_zone"
    DUCTLESS_MULTI_ZONE = "ductless_multi_zone"
    DUCTED = "ducted"


_PERCENTILES = (25, 50, 75)
# COP in homes over laboratory COP, at the percentiles above. These and the temperature factors come from
# `python -m studies.validate_installed`. The spread for single-zone systems is that of 111 units in Maine, because the
# home-by-home data cover only eight.
FIELD_FACTORS = {
    HeatPumpSystemType.DUCTLESS_SINGLE_ZONE: (0.83, 1.03, 1.19),
    HeatPumpSystemType.DUCTLESS_MULTI_ZONE: (0.58, 0.74, 1.03),
    HeatPumpSystemType.DUCTED: (0.60, 0.75, 0.86),
}

# Change of the factor with outdoor temperature, relative to its value near 25 F.
FACTOR_TEMPS_F = (6.2, 16.2, 25.4, 34.2, 46.3)
TEMPERATURE_FACTORS = (1.10, 1.05, 1.0, 0.97, 0.83)


def compute_temperature_factor(outdoor_temp_f: Numbers) -> np.ndarray:
    """Computes how much better or worse the field factor is than at 25 F.

    Args:
        outdoor_temp_f (float | np.ndarray): Outdoor air temperature.

    Returns:
        np.ndarray: Multiplier on the field factor, held constant beyond the measured temperatures.
    """
    return np.interp(outdoor_temp_f, FACTOR_TEMPS_F, TEMPERATURE_FACTORS)


@dataclasses.dataclass(frozen=True)
class InstalledHeatPump:
    """A heat pump whose efficiency is corrected for operation in a home.

    Attributes:
        heat_pump: Laboratory model of the unit.
        field_factor: COP in the home over laboratory COP, at an outdoor temperature near 25 F.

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
        """Creates an installation of typical or chosen quality.

        Args:
            heat_pump (HeatPump): Laboratory model of the unit.
            system_type (HeatPumpSystemType): How the heat is delivered to the rooms.
            percentile (float): Share of measured installations that do worse, from 25 to 75.

        Returns:
            InstalledHeatPump: The installed unit.

        Raises:
            ValueError: The percentile is outside the range that the data support.
        """
        if not _PERCENTILES[0] <= percentile <= _PERCENTILES[-1]:
            raise ValueError("percentile must be between 25 and 75.")
        return cls(heat_pump, float(np.interp(percentile, _PERCENTILES, FIELD_FACTORS[system_type])))

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.heat_pump.energy_source

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat the unit can deliver, which is that of the laboratory model.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        return self.heat_pump.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes performance while meeting a heating load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat wanted from the indoor units.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            OperatingPoint: Performance including fans, defrosting and standby. Resistance heat is not included. Maximum
            heat output is that of the laboratory model.
        """
        laboratory = self.heat_pump.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        factor = self.field_factor * compute_temperature_factor(outdoor_temp_f)
        return laboratory._replace(power_kw=np.asarray(laboratory.power_kw / factor))

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity drawn while the compressor runs. See HeatPump.compute_running_power().

        Args:
            load_btu_per_h (float | np.ndarray): Heat wanted from the indoor units.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            np.ndarray: Electricity in kW, with the same correction as that of run_at_load().
        """
        laboratory = self.heat_pump.compute_running_power(
            load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        )
        return np.asarray(laboratory / (self.field_factor * compute_temperature_factor(outdoor_temp_f)))
