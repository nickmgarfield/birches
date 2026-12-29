"""Simulates a house and the equipment that heats it, hour by hour.

Each zone of a Building becomes a ZoneSimulation, which runs in OCHRE, the residential model of the National Renewable
Energy Laboratory. This module shares the heat of the equipment, or of a stove, among them.

Typical usage example:

  site = Site.from_weather(hours, latitude=44.32, longitude=-69.8)
  house = HouseSimulation(building, site, start, end, heaters=[ZoneHeater(HeatPump(24_000), [0])])
  result = house.run_hours(setting_f=np.full((1, 24), 68.0))

Zones exchange no heat with each other.
"""

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.common.arrays import Numbers
from birches.common.checks import check_finite, check_not_negative, check_positive, check_share
from birches.heater import OperatingPoint, ZoneHeater
from birches.house.building import Building
from birches.house.weather import Site
from birches.house.zone_simulation import HELD_ROOM_TEMP_F, ZoneSimulation

# Hours that the heat of the season needs to settle in the walls, before a simulation can be trusted.
WARMUP_H = 21 * 24

# Room temperatures at which the most heat of each heater is computed. Interpolating between them is off by about
# 0.1% and much faster than asking the heater anew in every hour.
_INLET_TEMPS_F = np.arange(40.0, 91.0, 10.0)


class HouseResult(NamedTuple):
    """What happened in the house. Arrays have one column for each hour, and one row for each zone or heater.

    Attributes:
        heat_btu_per_h: Heat that each zone received from the heaters.
        room_temp_f: Temperature of each zone at the end of each hour.
        unmet_load_btu_per_h: Heat that the thermostat of each zone asked for in vain.
        equipment: Performance of the heaters at the heat that each supplied, one row for each heater.
    """

    heat_btu_per_h: np.ndarray
    room_temp_f: np.ndarray
    unmet_load_btu_per_h: np.ndarray
    equipment: OperatingPoint


class HouseSimulation:
    """All zones of a house, heated by equipment that follows the thermostats.

    Attributes:
        index: Start of each hour.
    """

    def __init__(
        self,
        building: Building,
        site: Site,
        start: pd.Timestamp | str | None = None,
        end: pd.Timestamp | str | None = None,
        heaters: Sequence[ZoneHeater] | None = None,
        gains_btu_per_h: Numbers | None = None,
        sizes: Numbers | None = None,
    ) -> None:
        """Creates the house. Every attribute of the building must be known.

        Args:
            building: The house.
            site: Its weather.
            start: First hour, or None for that of the weather.
            end: Last hour, or None for that of the weather.
            heaters: Heaters, each with the zones it heats. Where several heat the same zone, the first
                in the list supplies what it can and the next ones the rest, as a heat pump and its backup do. A zone
                without a heater gets no heat. None delivers all the heat that the thermostats ask for.
            gains_btu_per_h: Heat from people and appliances in each zone.
            sizes: Heat loss of each zone relative to that of its description, such as a value derived from the meter. A
                zone of twice the size loses, stores and needs twice as much heat.

        Raises:
            ValueError: Something about the building is unknown, a heater names a zone that does not exist, or there is
                not one gain and one size for each zone.
        """
        if unknowns := building.list_unknowns():
            raise ValueError("These attributes are unknown: " + "; ".join(unknowns))
        count = len(building.zones)
        if not count:
            raise ValueError("The building has no zones.")
        self._gains = np.zeros(count) if gains_btu_per_h is None else np.asarray(gains_btu_per_h, dtype=float)
        self._sizes = np.ones(count) if sizes is None else np.asarray(sizes, dtype=float)
        if not self._gains.shape == self._sizes.shape == (count,):
            raise ValueError(f"gains_btu_per_h and sizes need one value for each of the {count} zones.")
        check_not_negative(gains_btu_per_h=self._gains)
        check_positive(sizes=self._sizes)
        self._heaters = None if heaters is None else [ZoneHeater(*heater) for heater in heaters]
        if any(not 0 <= zone < count for _, zones in self._heaters or [] for zone in zones):
            raise ValueError(f"Heaters must name zones from 0 to {count - 1}.")
        self._zones = [
            ZoneSimulation(zone, building.compute_air_changes(zone), site, start, end) for zone in building.zones
        ]
        self.index = self._zones[0].index
        self._outdoor_temp_f = site.outdoor_temp_f.loc[start:end].to_numpy()
        self._hour = 0

    def warm_up(self, hour_count: int, setting_f: float = HELD_ROOM_TEMP_F) -> None:
        """Holds all zones at one temperature with as much heat as it takes, without running the heaters.

        Args:
            hour_count (int): Hours to simulate.
            setting_f (float): Temperature of all zones.

        Raises:
            ValueError: The weather has fewer hours left.
        """
        self._check_hours(hour_count)
        check_finite(setting_f=setting_f)
        for zone, gain, size in zip(self._zones, self._gains, self._sizes, strict=True):
            for _ in range(hour_count):
                zone.run_hour(setting_f=setting_f, gain_btu_per_h=gain / size)
        self._hour += hour_count

    def run_hours(
        self, setting_f: np.ndarray, stove_btu_per_h: np.ndarray | None = None, radiant_share: float = 0.5
    ) -> HouseResult:
        """Runs the coming hours.

        Each heater works at the average temperature of its zones during the hour.

        Args:
            setting_f (np.ndarray): Setting of each thermostat in each hour, one row for each zone.
            stove_btu_per_h (np.ndarray | None): Heat from the stove in each zone and hour.
            radiant_share (float): Share of the stove heat that is radiated.

        Returns:
            HouseResult: Heat, temperatures and equipment performance in each hour.

        Raises:
            ValueError: There is not one row for each zone, a value is missing, or the weather has fewer hours left.
        """
        setting_f = np.asarray(setting_f, dtype=float)
        stove = np.zeros(setting_f.shape) if stove_btu_per_h is None else np.asarray(stove_btu_per_h, dtype=float)
        if setting_f.ndim != 2 or len(setting_f) != len(self._zones):
            raise ValueError(
                f"setting_f needs {len(self._zones)} rows, one for each zone, and a column for each hour. Its shape is "
                f"{setting_f.shape}."
            )
        if stove.shape != setting_f.shape:
            raise ValueError(f"stove_btu_per_h needs the shape of setting_f, {setting_f.shape}, not {stove.shape}.")
        check_finite(setting_f=setting_f)
        check_not_negative(stove_btu_per_h=stove)
        check_share(radiant_share=radiant_share)
        self._check_hours(setting_f.shape[1])
        heat, temps_f, unmet = np.zeros((3, *setting_f.shape))
        heaters = self._heaters or []
        supplied, inlet_temps_f = np.zeros((2, len(heaters), setting_f.shape[1]))
        outdoor_temp_f = self._outdoor_temp_f[self._hour : self._hour + setting_f.shape[1]]
        max_heats = [
            heater.compute_max_heat(outdoor_temp_f[:, None], room_temp_f=_INLET_TEMPS_F) for heater, _ in heaters
        ]
        for hour in range(setting_f.shape[1]):
            start_temps_f = np.array([zone.room_temp_f for zone in self._zones])
            wanted = np.array(
                [
                    size * zone.begin_hour(setting_f[i, hour], gain / size, stove[i, hour] / size, radiant_share)
                    for i, (zone, gain, size) in enumerate(zip(self._zones, self._gains, self._sizes, strict=True))
                ]
            )
            if self._heaters is not None:
                unmet[:, hour] = wanted
            for i, (_, zones) in enumerate(heaters):
                missing = unmet[zones, hour]
                # A heater that keeps up warms its zones to their settings during the hour. One that cannot leaves them
                # about where they are.
                inlet_temp_f = _average_temp(start_temps_f[zones], missing)
                if missing.sum() <= np.interp(inlet_temp_f, _INLET_TEMPS_F, max_heats[i][hour]):
                    inlet_temp_f = _average_temp((start_temps_f[zones] + setting_f[zones, hour]) / 2, missing)
                most = np.interp(inlet_temp_f, _INLET_TEMPS_F, max_heats[i][hour])
                inlet_temps_f[i, hour] = inlet_temp_f
                supplied[i, hour] = min(missing.sum(), most)
                # A heater that serves several zones gives each the same share of what it asks for.
                unmet[zones, hour] -= missing * min(1.0, most / max(missing.sum(), 1e-9))
            heat[:, hour] = wanted - unmet[:, hour]
            for i, zone in enumerate(self._zones):
                temps_f[i, hour] = zone.end_hour(heat[i, hour] / self._sizes[i])
        self._hour += setting_f.shape[1]
        points = [
            heater.run_at_load(load, outdoor_temp_f=outdoor_temp_f, room_temp_f=inlet_temp_f)
            for (heater, _), load, inlet_temp_f in zip(heaters, supplied, inlet_temps_f, strict=True)
        ]
        stacked = np.array(points).reshape(len(points), len(OperatingPoint._fields), setting_f.shape[1])
        return HouseResult(heat, temps_f, unmet, OperatingPoint(*stacked.swapaxes(0, 1)))

    def _check_hours(self, hour_count: int) -> None:
        """Makes sure that the weather lasts long enough, before any zone has moved."""
        left = len(self.index) - self._hour
        if hour_count > left:
            raise ValueError(f"The weather has {left} hours left, but {hour_count} are needed.")


def _average_temp(temps_f: np.ndarray, heat_wanted_btu_per_h: np.ndarray) -> float:
    """Averages the temperatures of the zones that share a heater, each counting as much as the heat it wants."""
    weights = heat_wanted_btu_per_h if heat_wanted_btu_per_h.sum() > 0 else None
    return float(np.average(temps_f, weights=weights))
