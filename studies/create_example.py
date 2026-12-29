"""Creates the weather and the meter readings of the example house.

Usage: python -m studies.create_example path/to/noaa_folder

The folder holds the hourly observations of Augusta State Airport, Maine, for 2022 to 2025, from the Global Hourly
dataset of the National Oceanic and Atmospheric Administration: 2022.csv from
https://noaa-global-hourly-pds.s3.amazonaws.com/2022/72618514605.csv, and so on.

The meter is invented. The simulator heats the example house through those winters with its heat pumps and with fires on
some cold evenings, and random use by everything else is added. It takes about a minute.
"""

import dataclasses
import pathlib
import sys

import numpy as np
import pandas as pd

from birches.common.parallel import run_in_parallel
from birches.common.psychrometrics import compute_saturation_pressure
from birches.common.units import celsius_to_fahrenheit
from heating.data import TZ, features, load_weather
from heating.house import House
from heating.planner import Fire
from heating.settings import Settings
from studies import EXAMPLE_DIR

_YEARS = range(2022, 2026)
_FIRST, _LAST = "2022-07-01", "2025-06-30 23:00"
# A fire is lit at 5 pm on most evenings after a day below this temperature, and fed for five hours.
_FIRE_BELOW_F, _FIRE_CHANCE, _FIRE_HOUR, _FIRE_H = 24.0, 0.7, 17, 5
# Average use of everything but heating, for each hour of the day.
_OTHER_KW = np.array(
    [0.4] * 6 + [0.8, 0.9, 0.7, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.7, 0.9, 1.3, 1.4, 1.2, 1.0, 0.9, 0.7, 0.5]
)


def _read_scaled(table: pd.DataFrame, column: str, part: int, missing: float) -> pd.Series:
    """Reads one value from a column of NOAA, which packs several into a text separated by commas."""
    values = pd.to_numeric(table[column].str.split(",").str[part], errors="coerce")
    return values.mask(values == missing)


def convert_weather(folder: pathlib.Path) -> pd.DataFrame:
    """Converts the routine hourly reports to the columns of a weather file, in metric units and UTC.

    Args:
        folder (pathlib.Path): Folder with one file of NOAA for each year.

    Returns:
        pd.DataFrame: Hourly weather with the columns of a weather file.
    """
    columns = ["DATE", "REPORT_TYPE", "TMP", "DEW", "WND", "GA1", "GF1"]
    table = pd.concat([pd.read_csv(folder / f"{year}.csv", usecols=columns, low_memory=False) for year in _YEARS])
    table = table[table["REPORT_TYPE"].str.strip() == "FM-15"]
    temp, dew_point = (_read_scaled(table, name, 0, 9999) / 10 for name in ("TMP", "DEW"))
    vapor, saturation = (compute_saturation_pressure(celsius_to_fahrenheit(values)) for values in (dew_point, temp))
    cloud = _read_scaled(table, "GF1", 0, 99).fillna(_read_scaled(table, "GA1", 0, 99))
    weather = pd.DataFrame(
        {
            "time": pd.to_datetime(table["DATE"], format="ISO8601").dt.round("h"),
            "temp": temp.round(1),
            "rhum": (100 * vapor / saturation).round(),
            "wspd": (_read_scaled(table, "WND", 3, 9999) / 10 * 3.6).round(1),
            "cldc": cloud.clip(upper=8),
        }
    )
    weather = weather.dropna(subset="temp").drop_duplicates("time").set_index("time")
    return weather.loc["2022-06-01":"2025-07-02"].astype({"rhum": "Int64", "cldc": "Int64"})


def _simulate_heating(settings: Settings, hours: pd.DataFrame, start: pd.Timestamp, stove: np.ndarray) -> np.ndarray:
    """Simulates the power of all the heat pumps, in kW. OCHRE cannot simulate more than a year at once."""
    usual_f = np.full(stove.shape, settings.comfort.usual)
    return House(settings).simulate_plan(hours, start, usual_f, stove).result.equipment.power_kw.sum(axis=0)


def simulate_meter(settings: Settings) -> pd.Series:
    """Simulates what the meter of the example house would have read.

    Args:
        settings (Settings): Settings of the example house.

    Returns:
        pd.Series: Electricity use in kWh, by UTC hour.
    """
    index = pd.date_range(_FIRST, _LAST, freq="h", tz=TZ).tz_convert("UTC")
    weather = load_weather()
    hours = features(weather.asfreq("h").interpolate(limit=24).assign(kwh=np.nan))
    random = np.random.default_rng(0)

    local = hours.loc[index]
    stove_btu_per_h = np.zeros(len(index) + 24)
    fire = Fire.light(settings.stove, 24, 0, _FIRE_H).heat_btu_per_h
    is_cold = local["temp"].rolling(24, min_periods=1).mean() < _FIRE_BELOW_F
    for start in np.flatnonzero(is_cold & (local["hour"] == _FIRE_HOUR)):
        if random.random() < _FIRE_CHANCE:
            stove_btu_per_h[start : start + 24] += fire
    has_stove = [zone.heating.has_stove for zone in settings.building.zones]
    stove = np.outer(has_stove, stove_btu_per_h[: len(index)])
    pieces = np.array_split(np.arange(len(index)), 2 * (len(_YEARS) - 1))
    heating_kw = np.concatenate(
        run_in_parallel(_simulate_heating, [(settings, hours, index[piece[0]], stove[:, piece]) for piece in pieces])
    )

    other_kw = _OTHER_KW[local["hour"]] * random.gamma(4, 1 / 4, len(index))
    laundry_kw = 2.5 * (random.random(len(index)) < 0.02)
    return pd.Series((heating_kw * random.normal(1, 0.1, len(index)) + other_kw + laundry_kw).round(3), index)


def _save(table: pd.DataFrame, name: str, *notes: str) -> None:
    path = EXAMPLE_DIR / name
    path.write_text("".join(f"# {note}\n" for note in notes) + table.to_csv())


def main() -> None:
    """Writes example/weather.csv and example/meter.csv."""
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m studies.create_example path/to/noaa_folder")
    _save(
        convert_weather(pathlib.Path(sys.argv[1])),
        "weather.csv",
        "Hourly weather at Augusta State Airport, Maine, from the Global Hourly dataset of NOAA. Times are UTC,",
        "temperature is in C, relative humidity in %, wind in km/h and cloud cover in eighths of the sky.",
    )
    settings = Settings.load(EXAMPLE_DIR / "house.toml")
    # The truth is the construction. The metered heat loss is what the programs should find.
    unmetered = settings.building.replace_zones(lambda zone: dataclasses.replace(zone, metered_ua_btu_per_h_per_f=None))
    kwh = simulate_meter(dataclasses.replace(settings, building=unmetered))
    # Like a real meter, label each hour by its end, in local time.
    kwh.index = pd.Index((kwh.index + pd.Timedelta(hours=1)).tz_convert(TZ).map(str), name="timestamp")
    _save(
        kwh.rename("kwh").to_frame(),
        "meter.csv",
        "INVENTED electricity use of the example house, in kWh for the hour that ends at each time. Written by",
        "studies/create_example.py.",
    )


if __name__ == "__main__":
    main()
