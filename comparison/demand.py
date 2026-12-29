"""How much heat a house needs in each hour of a typical year.

The house is held at one temperature all year in the simulator of birches/house.py. Which equipment delivers the heat
does not matter for that, so one simulation serves all of them.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd
import pvlib

from birches import house
from birches.building import Building
from birches.parallel import run_in_parallel

# ASSUMED: heat from people and appliances in the whole house.
INTERNAL_GAIN_BTU_PER_H = 1_700.0
# Heating is off on days that are warmer than this on average.
_SEASON_BELOW_F = 60.0
# Equipment for homes is not made smaller than this, however warm the place.
_SMALLEST_DESIGN_HEAT_BTU_PER_H = 6_000.0


class Demand(NamedTuple):
    """Heat that a house needs in each hour of the heating season.

    Attributes:
        heat_btu_per_h: Heat needed by the whole house.
        outdoor_temp_f: Outdoor temperature.
    """

    heat_btu_per_h: np.ndarray
    outdoor_temp_f: np.ndarray

    @property
    def total_btu(self) -> float:
        """Heat needed in a year."""
        return float(self.heat_btu_per_h.sum())

    @property
    def design_temp_f(self) -> float:
        """Temperature of a very cold day: 99% of the hours of a year are warmer."""
        return float(np.sort(self.outdoor_temp_f)[87])

    @property
    def design_heat_btu_per_h(self) -> float:
        """Heat that equipment should be able to deliver: all but the 1% of hours that need the most."""
        return max(float(np.sort(self.heat_btu_per_h)[-88]), _SMALLEST_DESIGN_HEAT_BTU_PER_H)


def convert_typical_year(table: pd.DataFrame, latitude: float, longitude: float) -> pd.DataFrame:
    """Converts a typical year from ResStock to the columns that birches.house.Site.from_weather expects.

    The files give the local standard time at the end of each hour, but not the time zone. The right zone is the one in
    which the sun shines when it is up.

    Args:
        table (pd.DataFrame): Weather file of ResStock for a county.
        latitude (float): Latitude in degrees.
        longitude (float): Longitude in degrees.

    Returns:
        pd.DataFrame: Hourly weather with its times in UTC.
    """
    temp_c, humidity, wind_m_per_s, _, global_w, direct_w, diffuse_w = (
        table.iloc[:, i].to_numpy(float) for i in range(1, 8)
    )
    local = pd.date_range("2001-01-01", periods=len(table), freq="h", tz="UTC")
    scores = {}
    for offset_h in range(4, 12):
        middles = local + pd.Timedelta(hours=offset_h, minutes=30)
        elevation = pvlib.solarposition.get_solarposition(middles, latitude, longitude)["apparent_elevation"]
        clear_w = np.clip(910 * np.sin(np.radians(elevation.to_numpy())) - 30, 0, None)
        scores[offset_h] = np.corrcoef(clear_w, global_w)[0, 1], clear_w
    offset_h = max(scores, key=lambda key: scores[key][0])
    # The sky's cover during a day follows from the share of its sunshine that got through.
    by_day = [values.reshape(-1, 24).sum(axis=1) for values in (global_w, scores[offset_h][1])]
    dimming = np.clip((1 - by_day[0] / np.maximum(by_day[1], 1)) / 0.75, 0, 1)
    return pd.DataFrame(
        {
            "outdoor_temp_f": temp_c * 1.8 + 32,
            "wind_mph": wind_m_per_s * 2.237,
            "relative_humidity_percent": humidity,
            "cloud_share": np.repeat(dimming ** (1 / 3.4), 24),
            "sun_global_w_per_m2": global_w,
            "sun_direct_w_per_m2": direct_w,
            "sun_diffuse_w_per_m2": diffuse_w,
        },
        index=local + pd.Timedelta(hours=offset_h),
    )


def _simulate_zone(zone, air_changes_at_50_pa: float, site: house.Site, gain_btu_per_h: float) -> np.ndarray:
    simulation = house.ZoneSimulation(zone, air_changes_at_50_pa, site)
    return np.array([simulation.run_hour(gain_btu_per_h=gain_btu_per_h) for _ in simulation.index])


def compute_demands(
    buildings: list[Building], weather: pd.DataFrame, latitude: float, longitude: float
) -> list[Demand]:
    """Simulates a year of heating to 68 F for each building.

    Args:
        buildings (list[Building]): Houses of which everything is known.
        weather (pd.DataFrame): A typical year, from convert_typical_year.
        latitude (float): Latitude in degrees.
        longitude (float): Longitude in degrees.

    Returns:
        list[Demand]: Hourly heat for each building, in the same order.
    """
    site = house.Site.from_weather(weather, latitude, longitude)
    cases = [
        (zone, building.compute_air_changes(zone), site,
         INTERNAL_GAIN_BTU_PER_H * zone.floor_area_ft2 / sum(other.floor_area_ft2 for other in building.zones))
        for building in buildings
        for zone in building.zones
    ]  # fmt: skip
    heats = iter(run_in_parallel(_simulate_zone, cases))
    temps_f = weather["outdoor_temp_f"].to_numpy()
    is_season = np.repeat(temps_f.reshape(-1, 24).mean(axis=1) < _SEASON_BELOW_F, 24)
    return [Demand(sum(next(heats) for _ in building.zones) * is_season, temps_f) for building in buildings]
