"""What all heating equipment has in common.

Every heater can say how much heat it can deliver and what it uses to meet a load. Code that compares equipment,
such as examples/compare_heaters.py, therefore works with any kind of heater. Whatever belongs to an installation, such
as the ducts of a furnace, is an attribute of the heater.

Typical usage example:

  heaters = {"boiler": OilBoiler(100_000), "heat pumps": HeaterGroup(HeatPump(20_000), count=3)}
  for name, heater in heaters.items():
      result = heater.run_at_load(load_btu_per_h=25_000, outdoor_temp_f=20)
      print(name, heater.energy_source, result.energy_btu_per_h)

A wood stove is not a Heater, because it follows its fire instead of the load. See birches/stove.py.
"""

import dataclasses
import enum
from collections.abc import Sequence
from typing import NamedTuple, Protocol

import numpy as np

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_positive
from birches.common.units import BTU_PER_KWH

# The usual indoor temperature of laboratory ratings.
RATING_ROOM_TEMP_F = 70.0


class EnergySource(enum.Enum):
    """Where the heat comes from. Equipment that burns a fuel also uses some electricity."""

    ELECTRICITY = "electricity"
    OIL = "oil"
    KEROSENE = "kerosene"
    PROPANE = "propane"
    NATURAL_GAS = "natural_gas"
    WOOD = "wood"


class OperatingPoint(NamedTuple):
    """Performance under given conditions, averaged over on and off periods.

    Attributes:
        heat_btu_per_h: Heat delivered to the rooms.
        power_kw: Electricity used.
        fuel_btu_per_h: Energy content of the fuel used. Zero for a heat pump.
        unmet_load_btu_per_h: Load beyond what the heater can deliver.
    """

    heat_btu_per_h: np.ndarray
    power_kw: np.ndarray
    fuel_btu_per_h: np.ndarray
    unmet_load_btu_per_h: np.ndarray

    @classmethod
    def from_values(
        cls, *, heat_btu_per_h: Numbers, power_kw: Numbers, fuel_btu_per_h: Numbers, unmet_load_btu_per_h: Numbers
    ) -> "OperatingPoint":
        """Creates a result whose values are all arrays, also where they are single numbers.

        Args:
            heat_btu_per_h (float | np.ndarray): Heat delivered to the rooms.
            power_kw (float | np.ndarray): Electricity used.
            fuel_btu_per_h (float | np.ndarray): Energy content of the fuel used.
            unmet_load_btu_per_h (float | np.ndarray): Load beyond what the heater can deliver.

        Returns:
            OperatingPoint: The values as arrays of one shape.
        """
        return cls(*broadcast_floats(heat_btu_per_h, power_kw, fuel_btu_per_h, unmet_load_btu_per_h))

    @property
    def energy_btu_per_h(self) -> np.ndarray:
        """Electricity and fuel used, together."""
        return np.asarray(self.fuel_btu_per_h + self.power_kw * BTU_PER_KWH)

    @property
    def efficiency(self) -> np.ndarray:
        """Heat delivered divided by electricity and fuel together, which means the same for all equipment.

        Above 1 for a heat pump. NaN when no energy is used.
        """
        return _divide(self.heat_btu_per_h, self.energy_btu_per_h)

    @property
    def fuel_efficiency(self) -> np.ndarray:
        """Heat delivered divided by fuel energy, as ratings of boilers and furnaces have it. NaN without fuel."""
        return _divide(self.heat_btu_per_h, self.fuel_btu_per_h)

    @property
    def cop(self) -> np.ndarray:
        """Heat delivered divided by electricity used, in the same unit. NaN with fuel, or without electricity."""
        return _divide(self.heat_btu_per_h, np.where(self.fuel_btu_per_h > 0, np.nan, self.power_kw * BTU_PER_KWH))


class Heater(Protocol):
    """Equipment that follows a heating load.

    Arguments may be scalars or arrays, and are broadcast together. A result is NaN wherever an argument that it depends
    on is NaN, so a gap in the weather shows up as a gap and never as an hour without heating.
    """

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat that the heater can deliver to the rooms.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            OperatingPoint: Performance averaged over the times when the heater runs and rests. What it cannot supply is
            unmet load.

        Raises:
            ValueError: A load is negative.
        """

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity that the heater draws while it runs to meet a load.

        The power of run_at_load() is an average over the times when the heater runs and rests, which is what a meter
        counts. This is the draw while it runs, which a generator or a battery has to supply. A burner with one firing
        rate draws the same at any load, for more or less of the time.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW, without the surge of starting motors.

        Raises:
            ValueError: A load is negative.
        """


@dataclasses.dataclass(frozen=True)
class HeaterGroup:
    """Identical heaters that share a load equally. A group is a Heater too.

    Attributes:
        unit: One of the heaters.
        count: Number of heaters. It may be a fraction: 1.5 behaves like one heater of one and a half times the size,
            with that much more output and electricity at the same share of its load.

    Example:
        >>> from birches import ElectricHeater
        >>> pair = HeaterGroup(ElectricHeater(5_000), count=2)
        >>> float(pair.compute_max_heat(outdoor_temp_f=17))
        10000.0
    """

    unit: Heater
    count: float

    def __post_init__(self) -> None:
        check_positive(count=self.count)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.unit.energy_source

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat that the group can deliver. See Heater.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat of all heaters together, in Btu/h.
        """
        return np.asarray(self.count * self.unit.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f))

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes the performance of the whole group while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed from all heaters together.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            OperatingPoint: Sums over the heaters of the group.
        """
        one = self.unit.run_at_load(
            np.asarray(load_btu_per_h, dtype=float) / self.count, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        )
        return OperatingPoint(*(np.asarray(self.count * value) for value in one))

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity that the group draws while all its heaters run. See Heater.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed from all heaters together.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW.
        """
        one = self.unit.compute_running_power(
            np.asarray(load_btu_per_h, dtype=float) / self.count, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        )
        return np.asarray(self.count * one)


class ZoneHeater(NamedTuple):
    """A heater and the zones of a house that it heats, for HouseSimulation.

    Attributes:
        heater: The heater.
        zones: Indices of the zones, in the order of the building.
    """

    heater: Heater
    zones: Sequence[int]


def _divide(numerator: np.ndarray, denominator: np.ndarray) -> np.ndarray:
    """Divides where the denominator is positive, and returns NaN elsewhere."""
    numerator, denominator = broadcast_floats(numerator, denominator)
    return np.divide(numerator, denominator, out=np.full(numerator.shape, np.nan), where=denominator > 0)
