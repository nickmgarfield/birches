"""Loads the meter and weather readings on one hourly UTC index, and computes what the forecast learns from.

Weather times are UTC, as in the files of Meteostat, and meter times are local. A meter label marks the end of its hour,
as the changes to and from daylight saving time show, so it is moved back to the start.

Both kinds of file are in the folder of the house: meter*.csv and weather*.csv. The weather files are metric, like those
of Meteostat. Temperatures are converted to F and wind to mph on loading.
"""

import numpy as np
import pandas as pd

from birches.common.units import celsius_to_fahrenheit
from heating.settings import HOUSE_DIR

TZ = "America/New_York"
KM_PER_MILE = 1.609344
HOUR = pd.Timedelta(hours=1)
# Forecasting any 24 h window touches tomorrow, so only use meter data from
# two or more calendar days before the hour being predicted.
LAG_DAYS = 2

WEATHER = ["temp", "t6", "t24", "wspd", "rhum", "sun", "sun6", "hour", "dow", "month"]
HISTORY = ["kwh_day", "hdh_day", "kwh_week", "hdh_week", "kwh_hour", "kwh_hour_week"]


def _read_files(pattern: str, **options) -> list[pd.DataFrame]:
    files = sorted(HOUSE_DIR.glob(pattern))
    if not files:
        raise FileNotFoundError(f"There is no {pattern} in {HOUSE_DIR}.")
    return [pd.read_csv(file, comment="#", **options) for file in files]


def load_meter() -> pd.Series:
    """Loads every meter*.csv, so a new export only has to be put in the folder.

    Returns:
        pd.Series: Electricity use in kWh, by the UTC hour in which it began.
    """
    parts = []
    for d in _read_files("meter*.csv"):
        if d["timestamp"].str.contains(r"[+-]\d\d:\d\d$").all():  # has a UTC offset
            i = pd.to_datetime(d["timestamp"], utc=True) - HOUR
        else:  # plain local time
            i = (
                (pd.to_datetime(d["timestamp"]) - HOUR)
                .dt.tz_localize(TZ, ambiguous="infer", nonexistent="shift_backward")
                .dt.tz_convert("UTC")
            )
        parts.append(pd.Series(d["kwh"].to_numpy(), pd.DatetimeIndex(i)))
    s = pd.concat(parts)
    return s[~s.index.duplicated()].sort_index().rename("kwh")


def load_weather() -> pd.DataFrame:
    """Loads every weather*.csv.

    Returns:
        pd.DataFrame: Hourly temperature in F, wind in mph, relative humidity in percent and cloud cover from 0 to 1, in
        UTC.
    """
    m = pd.concat(_read_files("weather*.csv", parse_dates=["time"])).set_index("time")
    m = m.tz_localize("UTC")
    m = m[~m.index.duplicated()].sort_index()
    m["temp"] = celsius_to_fahrenheit(m["temp"])
    m["wspd"] = m["wspd"] / KM_PER_MILE
    m["cloud"] = m["cldc"].clip(0, 8) / 8
    return m[["temp", "wspd", "rhum", "cloud"]]


def load() -> pd.DataFrame:
    """Joins meter and weather readings on one hourly UTC index.

    Returns:
        pd.DataFrame: The columns of load_weather, with gaps of up to six hours filled, and kwh.
    """
    k = load_meter()
    idx = pd.date_range(k.index[0], k.index[-1], freq="h")
    d = load_weather().reindex(idx).interpolate(limit=6)
    d["kwh"] = k.reindex(idx)
    return d


def sunshine(index, cloud, lat, lon):
    """Computes the strength of the sun from its height and the clouds that dim it (Kasten and Czeplak).

    Args:
        index (pd.DatetimeIndex): Hours in UTC.
        cloud (np.ndarray): Cloud cover from 0 to 1. Missing values count as 0.5.
        lat (float): Latitude in degrees.
        lon (float): Longitude in degrees.

    Returns:
        np.ndarray: Strength from 0 to 1.
    """
    hour = index.hour + 0.5
    dec = np.radians(23.44) * np.sin(2 * np.pi * (index.day_of_year - 81) / 365.25)
    ha = np.radians(15 * (hour - 12) + lon)
    lat = np.radians(lat)
    elev = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(ha)
    return np.clip(elev, 0, 1) * (1 - 0.75 * np.nan_to_num(cloud, nan=0.5) ** 3.4)


def features(d: pd.DataFrame, lat=44.32, lon=-69.8) -> pd.DataFrame:
    """Computes what the forecast learns from: the time, the sun, recent weather and past electricity use.

    Args:
        d (pd.DataFrame): Hourly temp (F), wspd (mph), rhum, cloud (0 to 1) and kwh in UTC. kwh is NaN where unknown.
        lat (float): Latitude in degrees.
        lon (float): Longitude in degrees.

    Returns:
        pd.DataFrame: A copy with the new columns.
    """
    x = d.copy()
    local = x.index.tz_convert(TZ)
    x["hour"], x["dow"], x["month"] = local.hour, local.day_of_week, local.month
    x["date"] = local.normalize().tz_localize(None)
    x["sun"] = sunshine(x.index, x["cloud"].to_numpy(), lat, lon)
    x["t6"], x["t24"] = x["temp"].rolling(6).mean(), x["temp"].rolling(24).mean()
    x["sun6"] = x["sun"].rolling(6).mean()

    hdh = (60 - x["temp"]).clip(lower=0).where(x["kwh"].notna())
    day = pd.DataFrame({"k": x["kwh"], "h": hdh}).groupby(x["date"]).mean()
    day = day.asfreq("D").shift(LAG_DAYS)
    week = day.rolling(7, min_periods=4).mean()
    x["kwh_day"], x["hdh_day"] = x["date"].map(day["k"]), x["date"].map(day["h"])
    x["kwh_week"], x["hdh_week"] = x["date"].map(week["k"]), x["date"].map(week["h"])

    grid = x.pivot_table(index="date", columns="hour", values="kwh", dropna=False).asfreq("D").shift(LAG_DAYS)
    key = pd.MultiIndex.from_arrays([x["date"], x["hour"]])
    x["kwh_hour"] = grid.stack().reindex(key).to_numpy()
    x["kwh_hour_week"] = grid.rolling(7, min_periods=4).mean().stack().reindex(key).to_numpy()
    return x
