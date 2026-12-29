"""How much heat a house needs in each hour of a year.

The house is held at one temperature all year in the simulator of birches/house.py. Which equipment delivers the heat
does not matter for that, so one simulation serves all of them.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

from heating.data import TZ
from heating.house import House

# Heating is off on days that are warmer than this on average.
_SEASON_BELOW_F = 60.0
# Equipment for homes is not made smaller than this, however warm the place.
_SMALLEST_DESIGN_HEAT_BTU_PER_H = 6_000.0
_HOURS_PER_YEAR = 8760


class Demand(NamedTuple):
    """Heat that a house needs in each hour of the heating season.

    Attributes:
        heat_btu_per_h: Heat needed by the whole house.
        outdoor_temp_f: Outdoor temperature.
    """

    heat_btu_per_h: np.ndarray
    outdoor_temp_f: np.ndarray

    @classmethod
    def from_house(cls, house: House, weather: pd.DataFrame) -> "Demand":
        """Simulates the latest whole year of the weather, with the house at its usual temperature.

        Args:
            house (House): The house.
            weather (pd.DataFrame): Hourly weather, as from heating.data.load_weather. It must begin some weeks before
                that year, because the walls need time to settle.

        Returns:
            Demand: Hourly heat for the house, in days that begin at midnight.

        Raises:
            ValueError: The weather is too short.
        """
        hours = weather.asfreq("h").interpolate()
        is_last_of_day = hours.index.tz_convert(TZ).hour == 23
        end = hours.index[is_last_of_day][-1]
        start = end - pd.Timedelta(hours=_HOURS_PER_YEAR - 1)
        if start <= hours.index[0]:
            raise ValueError("The weather must cover more than a year.")
        # The simulator accepts no more than a year, including the weeks before the start.
        quarter = pd.Timedelta(hours=_HOURS_PER_YEAR // 4)
        periods = [(start + i * quarter, start + (i + 1) * quarter - pd.Timedelta(hours=1)) for i in range(4)]
        heat = pd.concat([heat for heat, _ in house.hold(hours, periods)])
        temps_f = hours.loc[start:end, "temp"].to_numpy()
        is_season = np.repeat(temps_f.reshape(-1, 24).mean(axis=1) < _SEASON_BELOW_F, 24)
        return cls(heat.sum(axis=1).to_numpy() * is_season, temps_f)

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
