"""Weather and position of a house, in the form that OCHRE expects.

Typical usage example:

  site = Site.from_weather(hours, latitude=44.32, longitude=-69.8)
"""

import math
from typing import NamedTuple

import numpy as np
import pandas as pd
import pvlib

# Conditions of a typical winter day in Maine, for the steady heat loss.
OUTDOOR_TEMP_F = 25.0
WIND_MPH = 7.0
_M_PER_S_PER_MPH = 0.44704

# Columns that Site.from_weather needs.
WEATHER_COLUMNS = ("outdoor_temp_f", "wind_mph", "relative_humidity_percent", "cloud_share")
SUN_COLUMNS = ("GHI (W/m^2)", "DNI (W/m^2)", "DHI (W/m^2)")


class Site(NamedTuple):
    """Weather and position of the house.

    Attributes:
        weather: Hourly metric weather with the names that OCHRE expects. The index is in UTC.
        location: Latitude, longitude and the averages that OCHRE uses for the films of air on surfaces.
    """

    weather: pd.DataFrame
    location: dict

    @classmethod
    def from_weather(cls, hours: pd.DataFrame, latitude: float, longitude: float) -> "Site":
        """Turns hourly observations into weather for OCHRE.

        The sun and the sky are estimated from the cloud cover, because weather stations rarely measure them. The
        clear-sky strength and its dimming by clouds are those of Kasten and Czeplak, and the split into direct and
        diffuse light is that of Erbs. The sky temperature is that of EnergyPlus.

        Args:
            hours (pd.DataFrame): Hourly weather with the columns outdoor_temp_f, wind_mph, relative_humidity_percent
                and cloud_share, the share of the sky that is covered. The soil temperature follows from the seasons in
                it, so a year or more is best. If the sun was measured, sun_global_w_per_m2, sun_direct_w_per_m2 and
                sun_diffuse_w_per_m2 replace the estimate.
            latitude (float): Latitude in degrees.
            longitude (float): Longitude in degrees.

        Returns:
            Site: Weather in the form that OCHRE reads.
        """
        table = hours[list(WEATHER_COLUMNS)].interpolate(limit_direction="both")
        temp_c = (table["outdoor_temp_f"] - 32) / 1.8
        sun = pvlib.solarposition.get_solarposition(table.index + pd.Timedelta(minutes=30), latitude, longitude)
        sun.index = table.index
        clear = np.clip(910 * np.sin(np.radians(sun["apparent_elevation"])) - 30, 0, None)
        if "sun_global_w_per_m2" in hours:
            global_w = hours["sun_global_w_per_m2"]
            split = {"dni": hours["sun_direct_w_per_m2"], "dhi": hours["sun_diffuse_w_per_m2"]}
        else:
            global_w = clear * (1 - 0.75 * table["cloud_share"] ** 3.4)
            split = pvlib.irradiance.erbs(global_w, sun["zenith"], table.index)

        # Magnus formula for the pressure of water vapor.
        vapor_pa = table["relative_humidity_percent"] / 100 * 610.94 * np.exp(17.625 * temp_c / (temp_c + 243.04))
        ratio = np.log(vapor_pa.clip(lower=1) / 610.94)
        dew_point_k = 243.04 * ratio / (17.625 - ratio) + 273.15
        tenths = 10 * table["cloud_share"]
        cloudiness = 1 + 0.0224 * tenths - 0.0035 * tenths**2 + 0.00028 * tenths**3
        emissivity = (0.787 + 0.764 * np.log(dew_point_k / 273.15)) * cloudiness

        weather = pd.DataFrame(
            {
                "Ambient Dry Bulb (C)": temp_c,
                "Ambient Humidity Ratio (-)": 0.622 * vapor_pa / (101325 - vapor_pa),
                "Ambient Pressure (kPa)": 101.325,
                "Wind Speed (m/s)": table["wind_mph"] * _M_PER_S_PER_MPH,
                "Sky Temperature (C)": emissivity.clip(upper=1) ** 0.25 * (temp_c + 273.15) - 273.15,
                "GHI (W/m^2)": global_w,
                "DNI (W/m^2)": split["dni"],
                "DHI (W/m^2)": split["dhi"],
                "Ground Temperature (C)": (_compute_ground_temp_f(table["outdoor_temp_f"]) - 32) / 1.8,
            }
        )
        return cls(weather, _create_location(weather, latitude, longitude))

    @classmethod
    def from_constant_weather(cls, outdoor_temp_f: float, wind_mph: float = WIND_MPH, hour_count: int = 500) -> "Site":
        """Creates unchanging weather without sun, with the soil and the sky as warm as the air.

        Args:
            outdoor_temp_f (float): Outdoor temperature.
            wind_mph (float): Wind speed.
            hour_count (int): Hours of weather to create.

        Returns:
            Site: Weather in the form that OCHRE reads.
        """
        temp_c = (outdoor_temp_f - 32) / 1.8
        values = {
            "Ambient Dry Bulb (C)": temp_c,
            "Ambient Humidity Ratio (-)": 0.002,
            "Ambient Pressure (kPa)": 101.325,
            "Wind Speed (m/s)": wind_mph * _M_PER_S_PER_MPH,
            "Sky Temperature (C)": temp_c,
            "Ground Temperature (C)": temp_c,
        } | dict.fromkeys(SUN_COLUMNS, 0.0)
        weather = pd.DataFrame(values, index=pd.date_range("2025-01-01", periods=hour_count, freq="h", tz="UTC"))
        return cls(weather, _create_location(weather, 45.0, -70.0))


def _create_location(weather: pd.DataFrame, latitude: float, longitude: float) -> dict:
    means = weather.mean()
    return {
        "latitude": latitude,
        "longitude": longitude,
        "Average Wind Speed (m/s)": float(means["Wind Speed (m/s)"]),
        "Average Ambient Temperature (C)": float(means["Ambient Dry Bulb (C)"]),
        "Average Ground Temperature (C)": float(means["Ground Temperature (C)"]),
    }


def _compute_ground_temp_f(temps_f: pd.Series) -> np.ndarray:
    """Computes the temperature of the soil with the correlation of DOE-2 that OCHRE uses, but without monthly steps."""
    monthly = temps_f.groupby(temps_f.index.month).mean()
    swing_f = (monthly.max() - monthly.min()) / 2
    beta = math.sqrt(math.pi / (8760 * 0.025)) * 10
    x = math.exp(-beta)
    damping = math.sqrt((x**2 - 2 * x * math.cos(beta) + 1) / (2 * beta**2))
    z = (1 - x * (math.cos(beta) + math.sin(beta))) / (1 - x * (math.cos(beta) - math.sin(beta)))
    phase = 2 * np.pi / 365 * temps_f.index.day_of_year.to_numpy() - 0.6 - math.atan(z)
    return monthly.mean() - swing_f * damping * np.cos(phase)
