"""Tests of the meter and weather data."""

import pandas as pd
import pytest

from heating.data import LAG_DAYS, TZ, features, load
from heating.plan import merge_hours, parse_open_meteo
from heating.settings import HOUSE_DIR


@pytest.fixture(scope="module")
def d():
    return load()


def test_weather_is_aligned_to_local_time(d):
    t = d["temp"].groupby(d.index.tz_convert(TZ).hour).mean()
    assert 4 <= t.idxmin() <= 7 and 13 <= t.idxmax() <= 16


def test_no_kwh_lost_in_loading(d):
    raw = pd.read_csv(HOUSE_DIR / "meter.csv", comment="#")["kwh"].sum()
    assert d["kwh"].sum() == pytest.approx(raw, rel=1e-3)


def test_history_features_do_not_see_the_future(d):
    d = d.loc["2025-01"].copy()
    before = features(d)
    cut = pd.Timestamp("2025-01-20", tz=TZ)
    d.loc[d.index >= cut, "kwh"] = 99.0
    after = features(d)
    safe = before["date"] < pd.Timestamp("2025-01-20") + pd.Timedelta(days=LAG_DAYS)
    cols = ["kwh_day", "hdh_day", "kwh_week", "hdh_week", "kwh_hour", "kwh_hour_week"]
    pd.testing.assert_frame_equal(before.loc[safe, cols], after.loc[safe, cols])


def test_equal_hours_are_merged():
    assert merge_hours([22, 23, 0], [66, 66, 65]) == [(22, 24, 66), (0, 1, 65)]


def test_open_meteo_parsing():
    w = parse_open_meteo(
        {
            "hourly": {
                "time": [1768737600],
                "temperature_2m": [23.0],
                "relative_humidity_2m": [80],
                "wind_speed_10m": [10.0],
                "cloud_cover": [50],
            }
        }
    )
    assert w["cloud"].iloc[0] == 0.5 and str(w.index.tz) == "UTC"
