"""What boilers of all kinds have in common, whatever they burn.

A boiler loses heat for as long as it is kept hot, whether or not the house needs heat, and its water must be hot enough
for the baseboards to emit what the rooms need. Boilers differ in how much of the fuel reaches the water while the
burner is on, which each kind computes in its own module.
"""

import abc
import dataclasses

import numpy as np

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_not_negative, check_positive
from birches.fuel import Fuel
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint

# The usual high limit setting.
DESIGN_WATER_TEMP_F = 180.0

# Idle loss grows with the difference between water and room temperature raised to this power. From two boilers
# tested at two temperatures each, so it is less certain than the rest of the model.
_IDLE_LOSS_TEMP_EXPONENT = 2.0

# Medians of three units (https://doi.org/10.2172/924431). For a condensing boiler of 85,000 Btu/h, the burner uses 2.0
# kWh per million Btu of fuel. Meters on condensing boilers in three homes imply 1.8 to 5.5 without standby, but one gas
# meter was suspect and one home's totals disagree (https://docs.nlr.gov/docs/fy14osti/60200.pdf, tables 12 to 22).
_TYPICAL_BURNER_POWER_KW = 0.20
_TYPICAL_CIRCULATOR_POWER_KW = 0.10

# Water of house boilers is liquid, under a pressure that keeps it so up to about 250 F.
_WATER_TEMP_RANGE_F = (32.0, 250.0)

# The usual design of baseboard loops (https://docs.nlr.gov/docs/fy13osti/57826.pdf).
_TYPICAL_WATER_TEMP_DROP_F = 20.0

# Conditions of the ratings of baseboards: the average of the water that enters and leaves, and the air that enters.
# Ratings also include 15% for the "heating effect" of warm air near the floor, which is no heat from the water. From a
# maker's catalog (https://slantfin.com/images/stories/Technical-Literature/ratings_fineline15_r.pdf).
_BASEBOARD_RATING_WATER_TEMP_F = 180.0
_BASEBOARD_RATING_AIR_TEMP_F = 65.0
_BASEBOARD_HEATING_EFFECT = 1.15
# Baseboards emit heat in proportion to the temperature difference between water and air raised to this power. Median of
# four published rating tables, from `python -m studies.validate_boiler`.
_BASEBOARD_TEMP_EXPONENT = 1.33


@dataclasses.dataclass(frozen=True, kw_only=True)
class Boiler(abc.ABC):
    """A boiler of any kind that supplies baseboards, radiators or heated floors. Use one of its subclasses.

    A subclass states the fuel, the steady efficiency and the temperature of the water. The rest is computed here.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously. Labels call this the DOE capacity.
        idle_loss_fraction: Fuel needed to keep the boiler ready with no load, as a fraction of the fuel used with the
            burner on continuously. This is its value with water leaving at 180 F in a room at 70 F. It shrinks with
            cooler water.
        burner_power_kw: Electricity used while the burner is on.
        circulator_power_kw: Electricity used while water circulates through the baseboards.
        baseboard_rating_btu_per_h: Rated heat output of all baseboards together with water at 180 F on average, which
            is about 550 to 730 Btu/h per foot. It limits the heat that reaches the rooms, more so with cooler water.
            None assumes that the baseboards emit all that the boiler gives.
        hot_water_load_btu_per_h: Average heat needed for domestic hot water, if the boiler supplies it. It comes before
            the rooms, and counts toward the fuel but not toward the heat delivered to them.
        water_temp_drop_f: How much the water cools on its way through the house.
    """

    nominal_heat_btu_per_h: float = dataclasses.field(kw_only=False)
    idle_loss_fraction: float
    burner_power_kw: float = _TYPICAL_BURNER_POWER_KW
    circulator_power_kw: float = _TYPICAL_CIRCULATOR_POWER_KW
    baseboard_rating_btu_per_h: float | None = None
    hot_water_load_btu_per_h: float = 0.0
    water_temp_drop_f: float = _TYPICAL_WATER_TEMP_DROP_F

    def __post_init__(self) -> None:
        check_positive(
            nominal_heat_btu_per_h=self.nominal_heat_btu_per_h,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
        check_not_negative(
            burner_power_kw=self.burner_power_kw,
            circulator_power_kw=self.circulator_power_kw,
            water_temp_drop_f=self.water_temp_drop_f,
        )
        if not 0 <= self.idle_loss_fraction < 1:
            raise ValueError("idle_loss_fraction must be at least 0 and below 1.")
        if not 0 <= self.hot_water_load_btu_per_h < self.nominal_heat_btu_per_h:
            raise ValueError("hot_water_load_btu_per_h must be at least 0 and below the nominal heat.")

    @property
    @abc.abstractmethod
    def fuel(self) -> Fuel:
        """What the boiler burns."""

    @property
    @abc.abstractmethod
    def steady_efficiency(self) -> float:
        """Efficiency with the burner on continuously, including heat lost through the jacket."""

    @property
    @abc.abstractmethod
    def supply_water_temp_f(self) -> float:
        """Temperature of the water as it leaves for the house, which is the hottest in the boiler."""

    @property
    def nominal_fuel_btu_per_h(self) -> float:
        """Fuel energy used with the burner on continuously."""
        return self.nominal_heat_btu_per_h / self.steady_efficiency

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.fuel.source

    def compute_max_heat(
        self, outdoor_temp_f: Numbers | None = None, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the most heat for the rooms, which hot water or the baseboards may limit.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms, which affects the baseboards.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        room_temps_f, _ = broadcast_floats(room_temp_f, 0.0 if outdoor_temp_f is None else outdoor_temp_f)
        spare_heat_btu_per_h = self.nominal_heat_btu_per_h - self.hot_water_load_btu_per_h
        return np.asarray(np.minimum(spare_heat_btu_per_h, self._compute_emitted_heat(room_temps_f)))

    def run_at_load(
        self,
        load_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers | None = None,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms and around the boiler, which affects the
                baseboards and the idle loss.

        Returns:
            OperatingPoint: Performance averaged over the burner's on and off periods. With no load, the fuel is the
            idle loss.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, room_temp_f, _ = broadcast_floats(
            load_btu_per_h, room_temp_f, 0.0 if outdoor_temp_f is None else outdoor_temp_f
        )
        if np.any(load_btu_per_h < 0):
            raise ValueError("Loads must not be negative.")
        heat_btu_per_h = np.minimum(load_btu_per_h, self.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f))
        heat_fraction = (heat_btu_per_h + self.hot_water_load_btu_per_h) / self.nominal_heat_btu_per_h
        fuel_fraction = self._compute_fuel_fraction(heat_fraction, room_temp_f)

        # A pump that cannot satisfy the thermostat runs all the time.
        emitted_btu_per_h = self._compute_emitted_heat(room_temp_f)
        circulator_on_fraction = np.where(load_btu_per_h > 0, 1.0, 0.0)
        can_satisfy = load_btu_per_h < emitted_btu_per_h
        np.divide(load_btu_per_h, emitted_btu_per_h, out=circulator_on_fraction, where=can_satisfy)
        return OperatingPoint.from_values(
            heat_btu_per_h=heat_btu_per_h,
            power_kw=fuel_fraction * self.burner_power_kw + circulator_on_fraction * self.circulator_power_kw,
            fuel_btu_per_h=fuel_fraction * self.nominal_fuel_btu_per_h,
            unmet_load_btu_per_h=load_btu_per_h - heat_btu_per_h,
        )

    def compute_running_power(
        self,
        load_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers | None = None,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
    ) -> np.ndarray:
        """Computes the electricity drawn while the burner fires and the water circulates.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW: that of the burner whenever the boiler burns fuel, even only to stay hot,
            and that of the circulator whenever the rooms need heat.

        Raises:
            ValueError: A load is negative.
        """
        point = self.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        load_btu_per_h = point.heat_btu_per_h + point.unmet_load_btu_per_h
        return np.asarray(
            np.where(point.fuel_btu_per_h > 0, self.burner_power_kw, 0.0)
            + np.where(load_btu_per_h > 0, self.circulator_power_kw, 0.0)
            + 0.0 * point.power_kw  # A missing value stays missing.
        )

    def _compute_emitted_heat(self, room_temp_f: np.ndarray) -> np.ndarray:
        """Computes the heat that the baseboards emit while water circulates."""
        if self.baseboard_rating_btu_per_h is None:
            return np.full(np.shape(room_temp_f), self.nominal_heat_btu_per_h)
        average_water_temp_f = self.supply_water_temp_f - self.water_temp_drop_f / 2
        rating_difference_f = _BASEBOARD_RATING_WATER_TEMP_F - _BASEBOARD_RATING_AIR_TEMP_F
        relative_difference = np.maximum(average_water_temp_f - room_temp_f, 0) / rating_difference_f
        rated_heat_btu_per_h = self.baseboard_rating_btu_per_h / _BASEBOARD_HEATING_EFFECT
        return rated_heat_btu_per_h * relative_difference**_BASEBOARD_TEMP_EXPONENT

    def _compute_fuel_fraction(self, heat_fraction: np.ndarray, room_temp_f: np.ndarray | float) -> np.ndarray:
        """Computes fuel use from heat output, both as fractions of their values with the burner on continuously."""
        # The idle loss was measured against the hottest water in the boiler, so it is scaled by it too.
        temp_factor = (
            np.maximum(self.supply_water_temp_f - room_temp_f, 0) / (DESIGN_WATER_TEMP_F - RATING_ROOM_TEMP_F)
        ) ** _IDLE_LOSS_TEMP_EXPONENT
        # The loss while the burner is on is already part of the steady efficiency, so the idle loss applies only to
        # the rest of the time.
        return heat_fraction + self.idle_loss_fraction * temp_factor * (1 - heat_fraction)


def check_water_temp(**temps_f: float) -> None:
    """Checks that the water of a boiler neither freezes nor boils.

    Args:
        **temps_f (float): Temperatures of the water, by the names of the arguments that hold them.

    Raises:
        ValueError: A temperature is outside the range of house boilers.
    """
    lowest_f, highest_f = _WATER_TEMP_RANGE_F
    for name, temp_f in temps_f.items():
        if not lowest_f <= temp_f <= highest_f:
            raise ValueError(f"{name} must be between {lowest_f:.0f} and {highest_f:.0f} F, not {temp_f!r}.")
