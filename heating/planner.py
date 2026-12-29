"""Finds the cheapest way to keep the house comfortable for a day.

The simulated house (heating/house.py) says how much heat holds each zone at the usual temperature, and how the rooms
respond to more or less. The temperature of a zone is then

  held temperature + responses to all heat added or left out so far + responses to the stove

The stove burns at a constant rate, whatever the temperature, and heats only its own zone. Heat pumps there stay off
until the zone cools to their setting. The planner minimizes the cost of electricity, fuel and wood within the comfort
limits. A plan cannot save money by handing over a cold house: heat missing from the rooms, walls and floors at the end
of the day is charged at the average price of the day, and heat left over is credited.

Typical usage example:

  settings = Settings.load()
  planner = Planner(settings, House(settings).create_constant_day(outdoor_temp_f=10))
  planner.hold().cost
  without_stove, best = planner.optimize()
"""

import functools
from typing import NamedTuple

import numpy as np
from scipy.optimize import linprog

from birches.common.units import BTU_PER_MMBTU
from heating.costs import CostTable, build_cost_tables
from heating.house import Day, House
from heating.settings import Settings, Stove

# Heat below which a heat pump counts as off.
OFF_BTU_PER_H = 170.0
# The solver works in thousands of Btu, because its tolerances suit numbers near 1.
_SOLVER_BTU = 1000.0
# Dollars per thousand Btu, just enough to keep the solver from heating a zone and venting the heat.
_VENTING_COST = 3e-5
# A stove overshoots a little, and nobody opens a window at bedtime to be rid of its heat.
_STOVE_OVERSHOOT_F = 2.0


class Fire(NamedTuple):
    """One fire in the stove, or none.

    Attributes:
        start: Index of the hour at which it is lit.
        duration_h: Hours until the last load has burned. Zero for no fire.
        heat_btu_per_h: Heat given to the room in each hour of the day.
        wood_btu: Energy in the wood.
    """

    start: int
    duration_h: int
    heat_btu_per_h: np.ndarray
    wood_btu: float

    @classmethod
    def light(cls, stove: Stove, hour_count: int, start: int, duration_h: int) -> "Fire":
        """Computes a fire: half output while warming up, then steady, then coals that taper off.

        The heat that the warm chimney draws from the house afterwards is taken from that of the coals.

        Args:
            stove (Stove): The stove and how it is used.
            hour_count (int): Hours in the plan.
            start (int): Number of the hour in which the fire is lit.
            duration_h (int): Hours for which it is fed. Zero gives no fire.

        Returns:
            Fire: The fire.
        """
        heat = np.zeros(hour_count)
        if duration_h == 0:
            return cls(start, 0, heat, 0.0)
        steady = stove.compute_steady_fire()
        flames = np.array([0.5] + [1.0] * (duration_h - 1))
        coals = 0.5 * (1 - np.arange(stove.coals_h) / max(stove.coals_h, 1))
        burned = flames.sum() + coals.sum()
        if len(coals):
            coals = coals * max(0, 1 - stove.chimney_loss_btu / (coals.sum() * steady.heat_btu_per_h))
        shape = np.concatenate([flames, coals])[: hour_count - start]
        heat[start : start + len(shape)] = shape * steady.heat_btu_per_h
        return cls(start, duration_h, heat, float(burned * steady.fuel_btu_per_h))


class Plan(NamedTuple):
    """What happens in the house during a day. Arrays with zones have one row for each.

    Attributes:
        heat_btu_per_h: Heat that the heating system gives each zone in each hour.
        vented_btu_per_h: Heat let out of each zone because it is too warm.
        room_temp_f: Temperature of each zone at the end of each hour.
        fire: The fire in the stove.
        energy_btu_per_h: Electricity and fuel that the heating system uses in each hour.
        leftover_btu: Heat that the day leaves in rooms, walls and floors, compared with a day at the usual setting.
        cost: Cost of electricity, fuel and wood in dollars, less the value of the leftover heat.
    """

    heat_btu_per_h: np.ndarray
    vented_btu_per_h: np.ndarray
    room_temp_f: np.ndarray
    fire: Fire
    energy_btu_per_h: np.ndarray
    leftover_btu: float
    cost: float


class Planner:
    """Plans one day for one house.

    Attributes:
        settings: The house, its equipment and prices.
        day: The weather, and what it does to the house.
        tables: What heat costs from each heater, with the zones that it heats.
    """

    def __init__(self, settings: Settings, day: Day, tables: list[tuple[CostTable, list[int]]] | None = None):
        """Creates a planner. The tables can be passed in if they are already known, which saves time."""
        self.settings, self.day = settings, day
        self.tables = tables or build_cost_tables(settings, day.outdoor_temp_f)
        zones = settings.building.zones
        hour_count = len(day.hours)
        lag = np.arange(hour_count)[:, None] - np.arange(hour_count)
        # For each zone, a matrix that turns the heat of all hours into a rise in temperature at the end of each hour.
        self._heat_effect, self._stove_effect = (
            np.where(lag >= 0, response[:, np.clip(lag, 0, None)], 0.0)
            for response in (day.heat_response_f, day.stove_response_f)
        )
        self._has_stove = np.array([zone.heating.has_stove for zone in zones])

    def light_fire(self, start: int, duration_h: int) -> Fire:
        """Computes a fire that is lit during the plan.

        Args:
            start (int): Number of the hour in which the fire is lit.
            duration_h (int): Hours for which it is fed. Zero gives no fire.

        Returns:
            Fire: The fire.
        """
        return Fire.light(self.settings.stove, len(self.day.hours), start, duration_h)

    def hold(self, fire: Fire | None = None) -> Plan:
        """Computes the comparison case, with the thermostats left at the usual setting.

        Heating runs only when a zone would otherwise fall below the setting. Stove and sun can carry it higher, up to
        the comfort limit, beyond which the surplus is vented. If the system is too small, the zone cools further.

        Args:
            fire (Fire | None): The fire. None means that the stove stays cold.

        Returns:
            Plan: The plan.
        """
        fire = fire or self.light_fire(0, 0)
        return self._create_plan(*self._simulate_hold(fire), fire)

    def _simulate_hold(self, fire: Fire) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Computes the heat, vented heat and temperatures of hold()."""
        usual, day = self.settings.comfort.usual, self.day
        unheated = self._compute_unheated_temp(fire)
        _, high = self._compute_limits(fire)
        heat, vented, indoor = np.zeros((3, *unheated.shape))
        zone_range = range(len(unheated))
        for hour in range(unheated.shape[1]):
            effect = self._heat_effect[:, hour]
            supplied = heat - vented
            temp = unheated[:, hour] + np.array([effect[zone] @ supplied[zone] for zone in zone_range])
            at_once = day.heat_response_f[:, 0]
            heat[:, hour] = np.clip(usual - temp, 0, None) / at_once
            for table, zones in self.tables:
                wanted = heat[zones, hour].sum()
                if wanted > 0:
                    heat[zones, hour] *= min(1, table.heat_btu_per_h[hour, -1] / wanted)
            warmed = temp + heat[:, hour] * at_once
            indoor[:, hour] = np.minimum(warmed, high[:, hour])
            vented[:, hour] = (warmed - indoor[:, hour]) / at_once
        return heat, vented, indoor

    def solve(self, fire: Fire | None = None) -> Plan | None:
        """Finds the cheapest plan with a given fire.

        In weather too cold for the system, the house may be as cool as with the thermostats left at the usual setting.

        This is a linear program. Its variables are the heat in each segment of each cost curve, and then for each zone
        and hour the heat it receives, the heat it vents and its temperature.

        Args:
            fire (Fire | None): The fire. None means that the stove stays cold.

        Returns:
            Plan | None: The plan, or None if the house cannot be kept comfortable.
        """
        fire = fire or self.light_fire(0, 0)
        usual = self.settings.comfort.usual
        zone_count, hour_count = self.day.held_temp_f.shape
        stove = self._compute_stove_heat(fire)
        unheated = self._compute_unheated_temp(fire)
        low, high = self._compute_limits(fire)
        held_heat, _, _ = self._simulate_hold(fire)

        # The segments of a cost curve get steeper, so they fill in order.
        row_of, slopes, segment_bounds = [], [], []
        for index, (table, _) in enumerate(self.tables):
            for hour in range(hour_count):
                widths, segment_slopes = table.compute_segments(hour)
                row_of += [index * hour_count + hour] * len(widths)
                slopes += list(segment_slopes * _SOLVER_BTU)
                segment_bounds += [(0, width) for width in widths / _SOLVER_BTU]
        segment_count, block_size = len(row_of), zone_count * hour_count
        output_rows = len(self.tables) * hour_count
        segments = np.zeros((output_rows, segment_count))
        segments[row_of, np.arange(segment_count)] = 1

        # The output of each heater is shared among the zones it heats.
        serves = np.array([[float(zone in zones) for zone in range(zone_count)] for _, zones in self.tables])
        now = np.eye(hour_count)
        matrices = [np.hstack([segments, -np.kron(serves, now), np.zeros((output_rows, 2 * block_size))])]
        totals = [np.zeros(output_rows)]
        cooled = self._held_temp_f
        heat_bounds, temp_bounds = [], []
        for zone in range(zone_count):
            # temperature - effect of heat + effect of venting = temperature without heat
            effect = self._heat_effect[zone] * _SOLVER_BTU
            row = np.zeros((hour_count, segment_count + 3 * block_size))
            for block, values in enumerate((-effect, effect, now)):
                first = segment_count + block * block_size + zone * hour_count
                row[:, first : first + hour_count] = values
            matrices.append(row)
            totals.append(unheated[zone])
            # The thermostat won't heat a room that the fire keeps warm, so only what the fire lacks is allowed.
            lacking = held_heat[zone] / _SOLVER_BTU + 1e-6
            at_start = np.concatenate([[usual], cooled[zone][:-1]])
            is_short = np.minimum(cooled[zone], at_start) < usual - 0.01
            is_limited = (stove[zone] > 0) & ~is_short
            heat_bounds += [(0, limit if limited else None) for limit, limited in zip(lacking, is_limited, strict=True)]
            temp_bounds += list(zip(np.minimum(low[zone], cooled[zone] - 1e-6), high[zone], strict=True))

        # Every Btu supplied is a Btu left over, unless a warmer room loses it.
        value = np.repeat(self._leftover_price, hour_count)
        cost_per_degree_hour = value / np.repeat(self.day.heat_response_sum_f, hour_count)
        result = linprog(
            np.concatenate([slopes, -value * _SOLVER_BTU, value * _SOLVER_BTU + _VENTING_COST, cost_per_degree_hour]),
            A_eq=np.vstack(matrices),
            b_eq=np.concatenate(totals),
            bounds=segment_bounds + heat_bounds + [(0, None)] * block_size + temp_bounds,
            method="highs",
        )
        if not result.success:
            return None
        heat, vented, indoor = result.x[segment_count:].reshape(3, zone_count, hour_count)
        return self._create_plan(heat * _SOLVER_BTU, vented * _SOLVER_BTU, indoor, fire)

    def optimize(self) -> tuple[Plan | None, Plan | None]:
        """Tries every fire that the owner is willing to tend.

        Returns:
            tuple[Plan | None, Plan | None]: The best plan without a fire, and the best of all. None if no plan keeps
            the house comfortable.
        """
        stove, bedtime = self.settings.stove, self.settings.comfort.bedtime
        without = best = self.solve()
        hours = self.day.hours
        for start, hour in enumerate(hours):
            if not stove.earliest_start <= hour < bedtime:
                continue
            longest = min(bedtime - hour, len(hours) - start)
            for duration_h in range(stove.min_hours, longest + 1):
                plan = self.solve(self.light_fire(start, duration_h))
                if plan and (best is None or plan.cost < best.cost - 0.01):
                    best = plan
        return without, best

    def compute_thermostat(self, plan: Plan, zone: int = 0) -> np.ndarray:
        """Turns the temperatures of one zone into settings to dial in, in whole F.

        Stove and sun can hold a room above the thermostat, so a drifting temperature is not a setting. The setting goes
        above the usual one only to preheat.

        Args:
            plan (Plan): The plan.
            zone (int): Number of the zone.

        Returns:
            np.ndarray: Setting in each hour.
        """
        usual = self.settings.comfort.usual
        low, _ = self.settings.comfort.compute_limits(self.day.hours)
        indoor = plan.room_temp_f[zone]
        has_fire = (plan.fire.heat_btu_per_h > 0) & self._has_stove[zone]
        is_rising = np.diff(indoor, prepend=usual) > 0.05
        setting = np.where(is_rising, np.round(indoor), np.minimum(np.round(indoor), usual))
        is_idle = (plan.heat_btu_per_h[zone] < OFF_BTU_PER_H) & (indoor <= usual)
        return np.where(is_idle | has_fire, low, setting).astype(int)

    @functools.cached_property
    def _held_temp_f(self) -> np.ndarray:
        """Temperature of each zone without a fire, with the thermostats left at the usual setting."""
        return self._simulate_hold(self.light_fire(0, 0))[2]

    @functools.cached_property
    def _leftover_price(self) -> np.ndarray:
        """Value of heat left in each zone in dollars per Btu, which is the average price at the usual setting."""
        heat, _, _ = self._simulate_hold(self.light_fire(0, 0))
        prices = np.zeros(len(heat))
        for table, zones in self.tables:
            output = heat[zones].sum(axis=0)
            if output.sum() > 0:
                prices[zones] = table.interpolate("cost", output).sum() / output.sum()
        return prices

    def _compute_leftover(self, supplied: np.ndarray, room_temp_f: np.ndarray, fire: Fire) -> np.ndarray:
        """Computes the heat that the day leaves in each zone, compared with a day at the usual setting, in Btu.

        All heat causes a known number of degree-hours over time. Those that have not occurred by the end of the day are
        still to come, and spare the heating system as much heat as it takes to cause them.
        """
        day = self.day
        caused = day.heat_response_sum_f * (supplied - day.held_heat_btu_per_h).sum(axis=1)
        caused += day.stove_response_sum_f * self._compute_stove_heat(fire).sum(axis=1)
        occurred = (room_temp_f - day.held_temp_f).sum(axis=1)
        return (caused - occurred) / day.heat_response_sum_f

    def _compute_stove_heat(self, fire: Fire) -> np.ndarray:
        """Computes the stove heat that each zone receives."""
        return np.outer(self._has_stove, fire.heat_btu_per_h)

    def _compute_unheated_temp(self, fire: Fire) -> np.ndarray:
        """Computes the temperature of each zone at the end of each hour with the fire alone."""
        day = self.day
        lost = np.einsum("zij,zj->zi", self._heat_effect, day.held_heat_btu_per_h)
        gained = np.einsum("zij,zj->zi", self._stove_effect, self._compute_stove_heat(fire))
        return day.held_temp_f - lost + gained

    def _compute_limits(self, fire: Fire) -> tuple[np.ndarray, np.ndarray]:
        """Computes the lowest and highest temperature of each zone at the end of each hour."""
        comfort = self.settings.comfort
        low, high = comfort.compute_limits(self.day.hours)
        low[-1] = max(low[-1], low[0])  # The next day begins like this one.
        since_lit = np.cumsum(self._compute_stove_heat(fire), axis=1) > 0
        return np.tile(low, (len(self._has_stove), 1)), np.where(since_lit, comfort.awake[1] + _STOVE_OVERSHOOT_F, high)

    def _create_plan(self, heat, vented, indoor, fire: Fire) -> Plan:
        """Prices a plan on the true cost curves."""
        outputs = [(table, heat[zones].sum(axis=0)) for table, zones in self.tables]
        energy = sum(table.interpolate("energy_btu_per_h", output) for table, output in outputs)
        cost = sum(float(table.interpolate("cost", output).sum()) for table, output in outputs)
        cost += self.settings.prices.compute_wood_cost(fire.wood_btu)
        leftover = self._compute_leftover(heat - vented, indoor, fire)
        return Plan(
            heat, vented, indoor, fire, energy, float(leftover.sum()), cost - float(leftover @ self._leftover_price)
        )


def compute_wood_heat_price(settings: Settings, duration_h: int = 6) -> float:
    """Computes the price of stove heat that reaches the room.

    Args:
        settings (Settings): Settings of the house.
        duration_h (int): Hours for which the fire is fed.

    Returns:
        float: Price in dollars per million Btu.
    """
    fire = Fire.light(settings.stove, 48, 0, duration_h)
    return settings.prices.compute_wood_cost(fire.wood_btu) / fire.heat_btu_per_h.sum() * BTU_PER_MMBTU


def find_breakeven_temp(house: House) -> float | None:
    """Finds the warmest outdoor temperature at which a fire from 4 to 10 pm pays for its wood.

    Assumes a sunless day at a constant temperature.

    Args:
        house (House): The house.

    Returns:
        float | None: Temperature in F, or None if a fire never pays.
    """
    settings = house.settings
    temps_f = np.arange(60.0, -12.0, -2.0)
    tables = build_cost_tables(settings, temps_f)
    for row, temp_f in enumerate(temps_f):
        day_tables = [(table.select_hours([row] * 24), zones) for table, zones in tables]
        planner = Planner(settings, house.create_constant_day(temp_f), day_tables)
        without, with_fire = planner.solve(), planner.solve(planner.light_fire(10, 6))
        if without and with_fire and with_fire.cost < without.cost:
            return float(temp_f)
    return None
