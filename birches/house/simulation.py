"""Simulates a house with OCHRE, the residential model of the National Renewable Energy Laboratory.

OCHRE (https://doi.org/10.1016/j.apenergy.2021.116732) divides every wall, floor and ceiling into layers that store
heat. It traces the sun through each window to the surfaces it strikes, exchanges radiation among the surfaces, and
models the attic and the basement or crawlspace as spaces of their own. This module builds such a model from each zone
of a Building, and heats it with the equipment models of this package or with a stove.

Typical usage example:

  site = Site.from_weather(hours, latitude=44.32, longitude=-69.8)
  house = HouseSimulation(building, site, start, end, heaters=[(HeatPump(24_000), [0])])
  result = house.run_hours(setting_f=np.full((1, 24), 68.0))

Zones exchange no heat with each other.
"""

import datetime
import pathlib
import tempfile
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.common.checks import check_finite, check_not_negative, check_positive, check_share
from birches.common.units import W_PER_BTU_PER_H, celsius_to_fahrenheit, fahrenheit_to_celsius
from birches.heater import Heater, OperatingPoint
from birches.house.building import Building, FoundationType, Zone
from birches.house.ochre_loader import Envelope, envelope_utils
from birches.house.ochre_model import (
    BASEMENT_HEAT_SHARE,
    OUTDOOR_SURFACES,
    create_boundaries,
    create_spaces,
    write_library,
)
from birches.house.weather import SUN_COLUMNS, Site

# Room temperature at which the heat loss is computed, and at which simulations begin.
HELD_ROOM_TEMP_F = 68.0

# Hours that the heat of the season needs to settle in the walls, before a simulation can be trusted.
WARMUP_H = 21 * 24

# Hours in which run_until_steady steps toward the balance.
SETTLING_STEPS = 12

# Room temperatures at which the most heat of each heater is computed. Interpolating between them is off by about
# 0.1% and much faster than asking the heater anew in every hour.
_INLET_TEMPS_F = np.arange(40.0, 91.0, 10.0)


class ZoneSimulation:
    """A zone that is stepped through the weather hour by hour.

    Each hour has two halves. begin_hour() takes the gains and says how much heat the thermostat asks for. end_hour()
    takes the heat that the equipment delivers. A single run_hour() does both for equipment of any size.

    Attributes:
        index: Start of each hour.
        room_temp_f: Current temperature of the rooms.
    """

    def __init__(self, zone: Zone, air_changes_at_50_pa: float, site: Site, start=None, end=None):
        """Creates the zone in balance with the weather at the start, at the usual room temperature.

        Args:
            zone: The zone.
            air_changes_at_50_pa: Its air leakage, such as from Building.compute_air_changes().
            site: Its weather.
            start: First hour, or None for that of the weather.
            end: Last hour, or None for that of the weather.

        Raises:
            ValueError: Something about the zone is unknown, or the weather has no hours or lacks values.
        """
        if unknowns := zone.list_unknowns():
            raise ValueError(f"These attributes of the {zone.name} are unknown: " + ", ".join(unknowns))
        boundaries = create_boundaries(zone)
        weather = site.weather.loc[start:end]
        self.index = weather.index
        if self.index.empty:
            raise ValueError("The weather has no hours between the start and the end.")
        check_finite(weather=weather)
        self._hours_left = len(self.index)
        weather = weather.tz_localize(None)
        if (weather[list(SUN_COLUMNS)] > 0).any(axis=None):
            weather = envelope_utils.calculate_solar_irradiance(weather, "UTC", site.location, boundaries, verbosity=1)
        else:
            dark = {f"{name} Irradiance (W)": 0.0 for name in boundaries if name in OUTDOOR_SURFACES}
            weather = weather.assign(**dark)
        # People are part of the gains given to begin_hour.
        weather["Occupancy (Persons)"] = 0.0
        # OCHRE leaves out the last hour that it is given.
        weather = pd.concat([weather, weather.iloc[-1:]])
        # OCHRE cannot simulate across New Year's Day, and once the sun is known, the date no longer matters.
        weather.index = pd.date_range("2001-01-01", periods=len(weather), freq="h")
        with tempfile.TemporaryDirectory() as folder:
            self._envelope = Envelope(
                zones=create_spaces(zone, air_changes_at_50_pa),
                boundaries=boundaries,
                location=site.location,
                schedule=weather,
                initial_schedule=weather.iloc[0].to_dict(),
                initial_temp_setpoint=fahrenheit_to_celsius(HELD_ROOM_TEMP_F),
                start_time=weather.index[0].to_pydatetime(),
                time_res=datetime.timedelta(hours=1),
                duration=datetime.timedelta(hours=len(weather) - 1),
                save_results=False,
                main_sim_name="house",
                verbosity=0,
                **write_library(boundaries, pathlib.Path(folder)),
            )
        self._rooms = self._envelope.indoor_zone
        self._rooms.open_window_area = None  # Nobody opens a window.
        self._basement = (
            self._envelope.zones.get("Foundation") if (zone.foundation.kind is FoundationType.HEATED_BASEMENT) else None
        )
        self.room_temp_f = HELD_ROOM_TEMP_F

    @property
    def has_heated_basement(self) -> bool:
        """Whether part of the heat goes to a basement."""
        return self._basement is not None

    def begin_hour(
        self,
        setting_f: float = HELD_ROOM_TEMP_F,
        gain_btu_per_h: float = 0.0,
        stove_btu_per_h: float = 0.0,
        radiant_share: float = 0.5,
    ) -> float:
        """Starts an hour, and computes the heat that a perfect thermostat asks for during it.

        Args:
            setting_f (float): Setting of the thermostat.
            gain_btu_per_h (float): Heat from people and appliances, given to the air.
            stove_btu_per_h (float): Heat from a stove.
            radiant_share (float): Share of the stove heat that is radiated to the walls, floor and furniture.

        Returns:
            float: Heat in Btu/h that brings the rooms to the setting by the end of the hour. Zero if they need none.

        Raises:
            ValueError: The weather has no more hours.
        """
        if not self._hours_left:
            raise ValueError(f"The weather ends after {len(self.index)} hours.")
        self._hours_left -= 1
        envelope, rooms = self._envelope, self._rooms
        envelope.update_inputs()
        inputs = envelope.inputs_init
        radiant_w = stove_btu_per_h * radiant_share * W_PER_BTU_PER_H
        inputs[rooms.h_idx] += (gain_btu_per_h + stove_btu_per_h) * W_PER_BTU_PER_H - radiant_w
        if radiant_w:
            # As OCHRE does for sunlight: each surface absorbs its share, and passes part of it on to the air.
            for surface in rooms.surfaces:
                absorbed_w = radiant_w * surface.window_view_factor
                if surface.h_idx is not None and surface.t_idx is not None:
                    inputs[surface.h_idx] += absorbed_w * surface.radiation_frac
                    absorbed_w *= 1 - surface.radiation_frac
                inputs[rooms.h_idx] += absorbed_w
        target_c = fahrenheit_to_celsius(setting_f)
        if self._basement:
            shares = {rooms.h_idx: 1 - BASEMENT_HEAT_SHARE, self._basement.h_idx: BASEMENT_HEAT_SHARE}
            needed_w = envelope.solve_for_inputs(rooms.t_idx, list(shares), target_c, u_ratios=list(shares.values()))
        else:
            needed_w = envelope.solve_for_inputs(rooms.t_idx, [rooms.h_idx], target_c)
        return max(0.0, float(needed_w) / W_PER_BTU_PER_H)

    def end_hour(self, heat_btu_per_h: float) -> float:
        """Ends the hour with the given heat.

        Args:
            heat_btu_per_h (float): Average heat from the equipment during the hour.

        Returns:
            float: Temperature of the rooms at the end of the hour, in F.
        """
        heat_w = heat_btu_per_h * W_PER_BTU_PER_H
        if self._basement:
            self._basement.hvac_sens_gain = BASEMENT_HEAT_SHARE * heat_w
            heat_w *= 1 - BASEMENT_HEAT_SHARE
        self._rooms.hvac_sens_gain = heat_w
        self._envelope.update_model()
        self._envelope.update_results()
        self.room_temp_f = celsius_to_fahrenheit(float(self._rooms.temperature))
        return self.room_temp_f

    def run_hour(
        self,
        heat_btu_per_h: float | None = None,
        *,
        setting_f: float = HELD_ROOM_TEMP_F,
        gain_btu_per_h: float = 0.0,
        stove_btu_per_h: float = 0.0,
        radiant_share: float = 0.5,
    ) -> float:
        """Advances one hour.

        Args:
            heat_btu_per_h (float | None): Heat to supply. None supplies all that the thermostat asks for.
            setting_f (float): Setting of the thermostat.
            gain_btu_per_h (float): Heat from people and appliances, given to the air.
            stove_btu_per_h (float): Heat from a stove.
            radiant_share (float): Share of the stove heat that is radiated to the walls, floor and furniture.

        Returns:
            float: Heat supplied, in Btu/h.
        """
        needed = self.begin_hour(setting_f, gain_btu_per_h, stove_btu_per_h, radiant_share)
        heat = needed if heat_btu_per_h is None else heat_btu_per_h
        self.end_hour(heat)
        return heat

    def run_until_steady(self) -> float:
        """Brings the zone at 68 F in balance with the current weather.

        Within an hour OCHRE's equations are linear, so its steady state can be solved for. Radiation and air leakage
        depend on that state, so the hour is repeated until nothing changes.

        Returns:
            float: Heat in Btu/h that holds the zone there.
        """
        envelope, rooms = self._envelope, self._rooms
        heat_share = np.zeros(envelope.nu)
        heat_share[rooms.h_idx] = 1.0
        if self._basement:
            heat_share[rooms.h_idx], heat_share[self._basement.h_idx] = 1 - BASEMENT_HEAT_SHARE, BASEMENT_HEAT_SHARE
        # states = A states + B (inputs + extra heat), with the room at 68 F
        count = len(envelope.states)
        system = np.zeros((count + 1, count + 1))
        system[:count, :count] = np.eye(count) - envelope.A
        system[:count, count] = -envelope.B @ heat_share
        system[count, :count] = envelope.C[rooms.t_idx]
        heat = 0.0
        for _ in range(SETTLING_STEPS):
            heat = self.run_hour()
            target = np.append(envelope.B @ envelope.inputs, fahrenheit_to_celsius(HELD_ROOM_TEMP_F))
            # Halfway, because the attic of a wide house without insulation would otherwise swing ever more.
            envelope.next_states = (envelope.states + np.linalg.solve(system, target)[:count]) / 2
            envelope.next_outputs = envelope.C @ envelope.next_states + envelope.D @ envelope.inputs
            envelope.update_results()
        for _ in range(2):
            heat = self.run_hour()
        return heat

    def compute_air_leakage(self) -> float:
        """Computes the heat lost with leaking air in the last hour.

        Returns:
            float: Heat loss in Btu/h.
        """
        return -float(self._rooms.inf_heat) / W_PER_BTU_PER_H

    def compute_conduction(self) -> dict[str, float]:
        """Computes the heat that flows from the rooms into the inner layers of each surface.

        Returns:
            dict[str, float]: Heat flow in Btu/h, by OCHRE's name of the surface.
        """
        states = self._envelope.get_states()
        flows = {}
        for surface in self._envelope.boundaries:
            if surface.int_zone_label == self._rooms.label and len(surface.all_nodes) > 1:
                inner, outer = surface.all_nodes[-1], surface.all_nodes[-2]
                if (outer, inner) in surface.resistors:
                    heat_w = (states[f"T_{inner}"] - states[f"T_{outer}"]) / surface.resistors[(outer, inner)]
                    flows[surface.name] = float(heat_w) / W_PER_BTU_PER_H
        return flows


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
        start=None,
        end=None,
        heaters: list[tuple[Heater, list[int]]] | None = None,
        gains_btu_per_h: list[float] | None = None,
        sizes: list[float] | None = None,
    ):
        """Creates the house. Every attribute of the building must be known.

        Args:
            building: The house.
            site: Its weather.
            start: First hour, or None for that of the weather.
            end: Last hour, or None for that of the weather.
            heaters: Heaters, each with the indices of the zones it heats. Where several heat the same zone, the first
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
        if any(not 0 <= zone < count for _, zones in heaters or [] for zone in zones):
            raise ValueError(f"Heaters must name zones from 0 to {count - 1}.")
        self._zones = [
            ZoneSimulation(zone, building.compute_air_changes(zone), site, start, end) for zone in building.zones
        ]
        self.index = self._zones[0].index
        self._outdoor_temp_f = site.outdoor_temp_f.loc[start:end].to_numpy()
        self._heaters = heaters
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
        max_heats = [heater.compute_max_heat(outdoor_temp_f[:, None], _INLET_TEMPS_F) for heater, _ in heaters]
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
            heater.run_at_load(load, outdoor_temp_f, inlet_temp_f)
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
