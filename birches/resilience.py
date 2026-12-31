"""Heating through a power outage.

Almost every heater needs electricity: a heat pump a few kW, a boiler or a furnace a few hundred W for its burner, pump
or fan. This module says what a heater can still do on a generator or a battery, how warm it then keeps the house, and
how long the supply and the house last.

  HeaterOnBackup         A heater whose electricity comes from a supply of limited power. It is a Heater too.
  compute_holding_temp   The temperature at which a house settles in a long outage.
  compute_supply_hours   How long a battery lasts.
  compute_hours_above    How long the rooms of a simulated house stay above a temperature.

Typical usage example:

  boiler = HeaterOnBackup(OilBoiler(85_000), max_power_kw=1.0)
  heat_pump = HeaterOnBackup(HeatPump(41_000), max_power_kw=1.0)
  for heater in (boiler, heat_pump):
      print(compute_holding_temp(heater, heat_loss_btu_per_h_per_f=467, outdoor_temp_f=5))

The electricity is what a heater draws while it runs. Motors draw several times more for a moment as they start, which
decides whether a generator or an inverter can start them at all, and which is not modeled. A wood stove needs no
electricity, so its heat is given to compute_holding_temp as a gain.

The holding temperature rests on the equipment models and on the heat loss alone. How fast a house cools on its way
there depends on the heat stored in it, which HouseSimulation computes and which no measurement has confirmed yet. See
docs/house-model.md.
"""

import dataclasses
from collections.abc import Callable

import numpy as np

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_finite, check_not_negative, check_positive
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, Heater, OperatingPoint

# The usual setting of a thermostat, as HELD_ROOM_TEMP_F of birches.house.zone_simulation, which needs OCHRE.
USUAL_SETTING_F = 68.0
# Water freezes at this temperature. Pipes in outside walls and basements are colder than the rooms, so they freeze
# sooner.
FREEZING_TEMP_F = 32.0

# A load or a temperature is searched for by dividing its range into this many parts, this many times over, which
# leaves a millionth of the range. Each division is one call of the model for all parts at once.
_SEARCH_PARTS = 16
_SEARCH_ROUNDS = 5


@dataclasses.dataclass(frozen=True)
class HeaterOnBackup:
    """A heater during a power outage, on a generator or a battery, or without any supply.

    It delivers as much heat as the supply can power, and none if the supply cannot run it.

    Attributes:
        heater: The heater.
        max_power_kw: The most electricity that the supply can give the heater, after whatever else it runs. Zero for
            no supply.

    Example:
        >>> from birches import ElectricHeater
        >>> baseboards = HeaterOnBackup(ElectricHeater(40_000), max_power_kw=2.0)
        >>> round(float(baseboards.compute_max_heat(outdoor_temp_f=5)))
        6824
    """

    heater: Heater
    max_power_kw: float

    def __post_init__(self) -> None:
        check_not_negative(max_power_kw=self.max_power_kw)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.heater.energy_source

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat that the heater can deliver on the supply.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h. Zero where the supply cannot run the heater.
        """
        outdoor_temp_f, room_temp_f = broadcast_floats(outdoor_temp_f, room_temp_f)
        most = self.heater.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)

        def compute_power(load_btu_per_h: np.ndarray) -> np.ndarray:
            return self.heater.compute_running_power(
                load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
            )

        # A gap in the weather stays a gap.
        is_known = np.isfinite(most)
        high = np.where(is_known, most, 0.0)
        if np.all(compute_power(high)[is_known] <= self.max_power_kw):
            return np.asarray(most)
        # The draw never falls as the load grows, so there is one largest load within the supply. It is zero for a
        # burner with one firing rate that the supply cannot run.
        heat = _search_highest(lambda load: compute_power(load) <= self.max_power_kw, np.zeros_like(high), high)
        return np.asarray(np.where(is_known, heat, np.nan))

    def run_at_load(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> OperatingPoint:
        """Computes average performance while meeting as much of a load as the supply allows.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            OperatingPoint: That of the heater at the heat it delivers. The rest of the load is unmet. A heater that
            the supply cannot keep ready is off, and uses nothing.

        Raises:
            ValueError: A load is negative.
        """
        load, outdoor_temp_f, room_temp_f = broadcast_floats(load_btu_per_h, outdoor_temp_f, room_temp_f)
        if np.any(load < 0):
            raise ValueError("Loads must not be negative.")
        most = self.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)
        heat = np.minimum(load, most)
        gap = np.where(np.isnan(heat), np.nan, 0.0)
        heat = np.where(np.isnan(heat), 0.0, heat)
        point = self.heater.run_at_load(heat, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        # Even a heater that gives no heat draws a little to stay ready, unless the supply cannot give that either.
        is_off = self.heater.compute_running_power(heat, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f) > (
            self.max_power_kw
        )
        delivered = np.where(is_off, 0.0, point.heat_btu_per_h) + gap
        return OperatingPoint.from_values(
            heat_btu_per_h=delivered,
            power_kw=np.where(is_off, 0.0, point.power_kw) + gap,
            fuel_btu_per_h=np.where(is_off, 0.0, point.fuel_btu_per_h) + gap,
            unmet_load_btu_per_h=load - delivered,
        )

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity drawn from the supply while the heater runs.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: Electricity in kW, at the heat that the heater delivers. Never more than the supply gives.

        Raises:
            ValueError: A load is negative.
        """
        point = self.run_at_load(load_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        running_kw = self.heater.compute_running_power(
            np.where(np.isnan(point.heat_btu_per_h), 0.0, point.heat_btu_per_h),
            outdoor_temp_f=outdoor_temp_f,
            room_temp_f=room_temp_f,
        )
        return np.asarray(np.where(running_kw > self.max_power_kw, 0.0, running_kw) + 0.0 * point.power_kw)


def compute_holding_temp(
    heater: Heater | None,
    *,
    heat_loss_btu_per_h_per_f: Numbers,
    outdoor_temp_f: Numbers,
    setting_f: Numbers = USUAL_SETTING_F,
    gains_btu_per_h: Numbers = 0.0,
) -> np.ndarray:
    """Computes the temperature at which the rooms settle when the weather and the heater stay as they are.

    There the house loses as much heat as it gets. It takes a house hours to days to cool that far, so this is where a
    long outage ends, and a short one stays warmer.

    Args:
        heater (Heater | None): The heater, such as a HeaterOnBackup. None for no heater.
        heat_loss_btu_per_h_per_f (float | np.ndarray): Heat that the house loses for each degree between the rooms and
            outdoors. A design load divided by its temperature difference will do.
        outdoor_temp_f (float | np.ndarray): Outdoor temperature.
        setting_f (float | np.ndarray): Setting of the thermostat, which the rooms do not exceed.
        gains_btu_per_h (float | np.ndarray): Other heat: people, sun, and a wood stove, which needs no electricity.

    Returns:
        np.ndarray: Room temperature in F. NaN where the weather is missing.

    Raises:
        ValueError: The heat loss is not positive, the gains are negative, or a setting is missing.

    Example:
        >>> from birches import ElectricHeater
        >>> baseboards = HeaterOnBackup(ElectricHeater(40_000), max_power_kw=2.0)
        >>> round(float(compute_holding_temp(baseboards, heat_loss_btu_per_h_per_f=400, outdoor_temp_f=5)), 1)
        22.1
    """
    check_positive(heat_loss_btu_per_h_per_f=heat_loss_btu_per_h_per_f)
    check_not_negative(gains_btu_per_h=gains_btu_per_h)
    check_finite(setting_f=setting_f)
    loss_per_f, outdoor_temp_f, setting_f, gains = broadcast_floats(
        heat_loss_btu_per_h_per_f, outdoor_temp_f, setting_f, gains_btu_per_h
    )
    is_known = np.isfinite(outdoor_temp_f)
    outdoors = np.where(is_known, outdoor_temp_f, 0.0)

    def compute_surplus(room_temp_f: np.ndarray) -> np.ndarray:
        heat = 0.0 if heater is None else heater.compute_max_heat(outdoors, room_temp_f=room_temp_f)
        return np.asarray(heat + gains - loss_per_f * (room_temp_f - outdoors))

    # Without a heater the rooms end up as warm as outdoors, or warmer by what the gains give.
    room_temp_f = _search_highest(
        lambda temp_f: compute_surplus(temp_f) >= 0, np.minimum(outdoors, setting_f), setting_f
    )
    return np.asarray(np.where(is_known, room_temp_f, np.nan))


def compute_supply_hours(power_kw: Numbers, energy_kwh: float) -> float:
    """Computes how long a battery, or the fuel of a generator turned into electricity, runs a heater.

    Args:
        power_kw (float | np.ndarray): Electricity that the heater uses: one number for a steady load, or one for each
            hour of the outage, such as OperatingPoint.power_kw.
        energy_kwh (float): Electricity that the supply holds for the heater.

    Returns:
        float: Hours until the supply is empty. Infinite if a steady load uses nothing, or if the supply outlasts the
        hours given.

    Raises:
        ValueError: A value is negative or missing, or the hours have more than one dimension.

    Example:
        >>> compute_supply_hours(0.25, energy_kwh=13.5)
        54.0
    """
    check_not_negative(power_kw=power_kw, energy_kwh=energy_kwh)
    power = np.asarray(power_kw, dtype=float)
    if power.ndim == 0:
        return float(energy_kwh / power) if power > 0 else float("inf")
    if power.ndim != 1:
        raise ValueError(f"power_kw needs one value for each hour, but its shape is {power.shape}.")
    used_kwh = np.cumsum(power)
    if not used_kwh.size or used_kwh[-1] <= energy_kwh:
        return float("inf")
    hour = int(np.argmax(used_kwh > energy_kwh))
    left_kwh = energy_kwh - (used_kwh[hour - 1] if hour else 0.0)
    return float(hour + left_kwh / power[hour])


def compute_hours_above(room_temp_f: Numbers, threshold_f: float = FREEZING_TEMP_F) -> np.ndarray:
    """Computes how long rooms stay warmer than a temperature, from their temperature at the end of each hour.

    Args:
        room_temp_f (float | np.ndarray): Temperature at the end of each hour, such as HouseResult.room_temp_f. Several
            zones have a row each.
        threshold_f (float): The temperature, such as one below which the house is no longer safe to stay in. Its
            default is that at which water freezes. Pipes in outside walls freeze while the rooms are still warmer.

    Returns:
        np.ndarray: Whole hours before the first one that ends at or below the threshold, for each row. Infinite for
        rooms that stay above it throughout.

    Raises:
        ValueError: A temperature is missing.

    Example:
        >>> float(compute_hours_above([60, 50, 41, 39, 42], threshold_f=40))
        3.0
    """
    check_finite(room_temp_f=room_temp_f, threshold_f=threshold_f)
    is_cold = np.atleast_1d(np.asarray(room_temp_f, dtype=float)) <= threshold_f
    return np.asarray(np.where(is_cold.any(axis=-1), is_cold.argmax(axis=-1), np.inf), dtype=float)


def _search_highest(is_within: Callable[[np.ndarray], np.ndarray], low: np.ndarray, high: np.ndarray) -> np.ndarray:
    """Finds the highest value between two bounds that passes a test, if all lower values pass and all higher ones fail.

    Args:
        is_within (Callable[[np.ndarray], np.ndarray]): The test. It gets an array with one more axis in front.
        low (np.ndarray): Lower bounds, which pass.
        high (np.ndarray): Upper bounds, of the same shape.

    Returns:
        np.ndarray: The values, each a little below the exact one, and the upper bound where that passes too.
    """
    low, top = np.array(low, dtype=float), high
    fractions = np.linspace(0, 1, _SEARCH_PARTS + 1).reshape(-1, *[1] * low.ndim)
    for _ in range(_SEARCH_ROUNDS):
        steps = low + (high - low) * fractions
        passes = is_within(steps)
        first_failure = np.where(passes.all(axis=0), _SEARCH_PARTS + 1, passes.argmin(axis=0))
        low = np.take_along_axis(steps, np.clip(first_failure - 1, 0, None)[None], axis=0)[0]
        high = np.take_along_axis(steps, np.clip(first_failure, None, _SEARCH_PARTS)[None], axis=0)[0]
    return np.where(is_within(top[None])[0], top, low)
