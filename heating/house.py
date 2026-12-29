"""Connects the planner to the simulated house of birches.house.

The planner tries hundreds of schedules, so it does not run the simulator for each. It needs only what the simulator
says about one day: the heat that holds the usual temperature, and how the rooms respond to more or less of it. Both go
into a Day. simulate_plan() then runs the chosen schedule through the simulator, with the real heaters and thermostats.

Typical usage example:

  house = House(Settings.load())
  day = house.create_constant_day(outdoor_temp_f=10)
  plan = Planner(house.settings, day).solve()
"""

import functools
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.common.parallel import run_in_parallel
from birches.heater import OperatingPoint
from birches.house import HouseResult, HouseSimulation, Site, ZoneSimulation, compute_zone_loss, compute_zone_response
from birches.house.simulation import WARMUP_H
from birches.house.zone_simulation import HELD_ROOM_TEMP_F
from heating.envelope import compute_zone_ua, fill_with_typical
from heating.settings import Settings

# Outdoor temperatures at which the steady heat loss is simulated. Between them it is interpolated.
_STEADY_TEMPS_F = (-30.0, 0.0, 30.0, 55.0)
# Simulations shorter than this in total are not worth another process.
_LONG_RUN_S = 2000 * 3600
# Our names for the weather, and those of birches.house.
_WEATHER_COLUMNS = {
    "temp": "outdoor_temp_f", "wspd": "wind_mph", "rhum": "relative_humidity_percent", "cloud": "cloud_share",
}  # fmt: skip


class Day(NamedTuple):
    """Consecutive hours, usually 24, and how the house behaves in them. Arrays with zones have one row for each.

    Attributes:
        outdoor_temp_f: Outdoor temperature.
        hours: Local hour of the day, from 0 to 23.
        held_heat_btu_per_h: Heat that holds each zone at the usual temperature.
        held_temp_f: Temperature of each zone with that heat, at the end of each hour. The sun can raise it.
        heat_response_f: Rise of each zone at the end of the first, second and later hours, per Btu/h supplied during
            the first hour alone.
        stove_response_f: The same for heat from the stove, part of which is radiated.
        heat_response_sum_f: Sum of the first response over all time, one value for each zone.
        stove_response_sum_f: The same for the stove.
    """

    outdoor_temp_f: np.ndarray
    hours: np.ndarray
    held_heat_btu_per_h: np.ndarray
    held_temp_f: np.ndarray
    heat_response_f: np.ndarray
    stove_response_f: np.ndarray
    heat_response_sum_f: np.ndarray
    stove_response_sum_f: np.ndarray


class PlanCheck(NamedTuple):
    """What the simulator makes of a schedule.

    Attributes:
        result: Heat, temperatures and energy hour by hour.
        cost: Cost of electricity and fuel in dollars, without the wood.
    """

    result: HouseResult
    cost: float


def _hold_zone(zone, air_changes: float, gain_btu_per_h: float, setting_f: float, site: Site, start, end) -> np.ndarray:
    """Holds a zone at one temperature. Returns its heat and temperature in every hour."""
    simulation = ZoneSimulation(zone, air_changes, site, start, end)
    rows = [
        (simulation.run_hour(setting_f=setting_f, gain_btu_per_h=gain_btu_per_h), simulation.room_temp_f)
        for _ in simulation.index
    ]
    return np.array(rows).T


class House:
    """The house of the settings, ready to be simulated.

    Where a zone has a metered heat loss, the simulated zone is scaled to it: it then loses, stores and needs
    proportionally more or less heat.

    Attributes:
        settings: The settings it was made from.
        building: The house, with typical values for whatever is unknown.
        ua_btu_per_h_per_f: Heat loss of each zone.
    """

    def __init__(self, settings: Settings):
        """Creates the house."""
        self.settings = settings
        self.building = fill_with_typical(settings.building)
        self.ua_btu_per_h_per_f = np.array(list(compute_zone_ua(settings.building).values()))
        self._air_changes = [self.building.compute_air_changes(zone) for zone in self.building.zones]
        described = compute_zone_ua(self.building, use_meter=False)
        self._sizes = self.ua_btu_per_h_per_f / np.array(list(described.values()))
        self._gains = settings.internal_gain_btu_per_h * self.ua_btu_per_h_per_f / self.ua_btu_per_h_per_f.sum()

    @functools.cached_property
    def _responses(self) -> tuple[np.ndarray, np.ndarray]:
        states = [
            compute_zone_response(zone, air_changes, self.settings.stove.radiant_share)
            for zone, air_changes in zip(self.building.zones, self._air_changes, strict=True)
        ]
        sizes = self._sizes[:, None]
        return (
            np.array([state.heat_response_f for state in states]) / sizes,
            np.array([state.stove_response_f for state in states]) / sizes,
        )

    @property
    def heat_response_f(self) -> np.ndarray:
        """Response of each zone to heat, as in Day but for three days."""
        return self._responses[0]

    def create_constant_day(self, outdoor_temp_f: float, first_hour: int = 6) -> Day:
        """Creates a sunless day at one temperature, after many others like it.

        Args:
            outdoor_temp_f (float): Outdoor temperature in every hour.
            first_hour (int): Hour of the day at which the plan begins.

        Returns:
            Day: The day, as the planner needs it.
        """
        ua = np.array(
            [
                np.interp(outdoor_temp_f, _STEADY_TEMPS_F, self._compute_steady_ua(index))
                for index in range(len(self.building.zones))
            ]
        )
        usual = self.settings.comfort.usual
        needed = ua * (usual - outdoor_temp_f) - self._gains
        heat = np.repeat(np.clip(needed, 0, None)[:, None], 24, axis=1)
        temps_f = np.repeat((usual + np.clip(-needed, 0, None) / ua)[:, None], 24, axis=1)
        return self._create_day(np.full(24, float(outdoor_temp_f)), (np.arange(24) + first_hour) % 24, heat, temps_f)

    def _compute_steady_ua(self, index: int) -> list[float]:
        zone, air_changes = self.building.zones[index], self._air_changes[index]
        return [
            self._sizes[index]
            * compute_zone_loss(zone, air_changes, temp_f).total_btu_per_h
            / (HELD_ROOM_TEMP_F - temp_f)
            for temp_f in _STEADY_TEMPS_F
        ]

    def _create_day(self, outdoor_temp_f, hours, held_heat, held_temps_f) -> Day:
        count = len(hours)
        heat_response, stove_response = (response[:, :count] for response in self._responses)
        # Heat that never stops raises a zone by one over its heat loss. The stove differs only while its heat is young.
        heat_sum = 1 / self.ua_btu_per_h_per_f
        stove_sum = heat_sum + self._responses[1].sum(axis=1) - self._responses[0].sum(axis=1)
        return Day(outdoor_temp_f, hours, held_heat, held_temps_f, heat_response, stove_response, heat_sum, stove_sum)

    def _create_site(self, hours: pd.DataFrame) -> Site:
        location = self.settings.location
        return Site.from_weather(
            hours[list(_WEATHER_COLUMNS)].rename(columns=_WEATHER_COLUMNS), location.latitude, location.longitude
        )

    def hold(self, hours: pd.DataFrame, periods: list[tuple]) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
        """Simulates the house at the usual temperature.

        Args:
            hours (pd.DataFrame): Hourly weather, as from data.load, that begins some weeks before the first period.
            periods (list[tuple]): First and last hour of each period.

        Returns:
            list[tuple[pd.DataFrame, pd.DataFrame]]: The heat and the temperature of each zone in each period, with the
            names of the zones as columns.
        """
        site, usual = self._create_site(hours), self.settings.comfort.usual
        starts = [_find_warmup(hours, start) for start, _ in periods]
        cases = [
            (zone, air_changes, gain / size, usual, site, start, end)
            for start, (_, end) in zip(starts, periods, strict=True)
            for zone, air_changes, gain, size in zip(
                self.building.zones, self._air_changes, self._gains, self._sizes, strict=True
            )
        ]
        is_short = sum((end - start).total_seconds() for *_, start, end in cases) < _LONG_RUN_S
        results = iter([_hold_zone(*case) for case in cases] if is_short else run_in_parallel(_hold_zone, cases))
        names, tables = [zone.name for zone in self.building.zones], []
        for first, (start, end) in zip(starts, periods, strict=True):
            rows = np.array([next(results) for _ in names])
            index = pd.date_range(first, end, freq="h")
            heat, temps_f = (pd.DataFrame(rows[:, i].T, index, names).loc[start:] for i in (0, 1))
            tables.append((heat * self._sizes, temps_f))
        return tables

    def create_days(self, hours: pd.DataFrame, starts, hour_count: int = 24) -> list[Day]:
        """Creates the days that begin at the given hours, with the weather that preceded them.

        Args:
            hours (pd.DataFrame): Rows of data.features.
            starts (list[pd.Timestamp]): First hour of each day, in UTC.
            hour_count (int): Hours in each day.

        Returns:
            list[Day]: The days, as the planner needs them.
        """
        length = pd.Timedelta(hours=hour_count - 1)
        ((heat, temps_f),) = self.hold(hours, [(min(starts), max(starts) + length)])
        days = []
        for start in starts:
            window = slice(start, start + length)
            days.append(
                self._create_day(
                    hours.loc[window, "temp"].to_numpy(),
                    hours.loc[window, "hour"].to_numpy(),
                    heat.loc[window].to_numpy().T,
                    temps_f.loc[window].to_numpy().T,
                )
            )
        return days

    def simulate_plan(
        self, hours: pd.DataFrame, start, setting_f: np.ndarray, stove_btu_per_h: np.ndarray | None = None
    ) -> PlanCheck:
        """Runs a schedule through the simulator, with heaters that follow the thermostats as far as they can.

        Args:
            hours (pd.DataFrame): Rows of data.features, beginning some weeks before the start.
            start (pd.Timestamp): First hour of the schedule, in UTC. The house is held at the usual temperature until
                then.
            setting_f (np.ndarray): Setting of each thermostat in each hour, one row for each zone.
            stove_btu_per_h (np.ndarray | None): Heat from the stove in each zone and hour.

        Returns:
            PlanCheck: Heat, temperatures and cost in the simulator.
        """
        first = _find_warmup(hours, start)
        heaters = self.settings.create_heaters()
        simulation = HouseSimulation(
            self.building, self._create_site(hours), first, start + pd.Timedelta(hours=setting_f.shape[1] - 1),
            heaters, list(self._gains), list(self._sizes),
        )  # fmt: skip
        warmup_h = int((start - first) / pd.Timedelta(hours=1))
        simulation.warm_up(warmup_h, self.settings.comfort.usual)
        result = simulation.run_hours(setting_f, stove_btu_per_h, self.settings.stove.radiant_share)
        cost = 0.0
        for index, (heater, _) in enumerate(heaters):
            point = OperatingPoint(*(values[index] for values in result.equipment))
            prices = self.settings.prices
            cost += float(np.sum(prices.compute_running_cost(heater.energy_source, point, self.settings.month)))
        return PlanCheck(result, cost)


def _find_warmup(hours: pd.DataFrame, start) -> pd.Timestamp:
    """Finds the hour at which a simulation should begin, up to WARMUP_H earlier but after any gap in the weather."""
    before = hours.loc[start - pd.Timedelta(hours=WARMUP_H) : start, "temp"]
    gaps = before.index[before.isna()]
    return before.index[0] if gaps.empty else gaps[-1] + pd.Timedelta(hours=1)
