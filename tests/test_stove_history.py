"""Tests of the search for past fires in the meter data, on simulated winters with known answers."""

import numpy as np
import pandas as pd
import pytest

from heating.data import features, load
from heating.settings import Settings
from heating.stove_history import HouseFit, MeterModel, find_off_periods, select_winter_hours, simulate_loads


@pytest.fixture(scope="module")
def winter():
    hours = features(load())
    return select_winter_hours(simulate_loads(hours[hours["date"] >= "2024-10-01"], Settings.load()))


def simulate_meter(winter, fit, is_off, seed=0):
    on_kw, off_kw = MeterModel(winter, Settings.load()).predict_kw(fit)
    expected = np.where(is_off, off_kw, on_kw)
    noise = np.random.default_rng(seed).normal(0, 0.5, len(winter)) * np.sqrt(expected / 2)
    return winter.assign(kwh=np.clip(expected + noise, 0.05, None))


@pytest.mark.parametrize("ua, stove_share", [(500.0, 0.6), (700.0, 0.75)])
def test_known_house_and_fires_are_recovered(winter, ua, stove_share):
    settings = Settings.load()
    truth = HouseFit(ua, stove_share, (1.0, 0.8, 0.7, 1.2), 0.5, 0.5, 0.05, 0.08)
    has_fire = winter["date"].dt.day % 3 == 0
    is_off = (has_fire & (winter["hour"] >= 9)).to_numpy()
    hours = simulate_meter(winter, truth, is_off)
    model = MeterModel(hours, settings)
    fit = model.fit()
    assert fit.ua_btu_per_h_per_f == pytest.approx(ua, rel=0.07)
    assert fit.stove_share == pytest.approx(stove_share, abs=0.07)
    found = model.compute_off_chance(fit) > 0.5
    assert np.mean(found == is_off) > 0.9

    periods = find_off_periods(hours, model.compute_off_chance(fit), fit, settings)
    fires = periods[periods["is_fire"]]
    assert len(fires) > 20
    assert (fires["date"].dt.day % 3 == 0).mean() > 0.95


def test_short_off_period_is_not_called_a_fire(winter):
    settings = Settings.load()
    fit = HouseFit(650.0, 0.7, (1.0, 1.0, 1.0, 1.0), 0.5, 0.5, 0.05, 0.08)
    off_chance = pd.Series(0.0, winter.index)
    night = (winter["date"] == "2025-01-21") & (winter["hour"] < 2)
    off_chance[night] = 1.0
    periods = find_off_periods(winter, off_chance, fit, settings)
    assert len(periods) == 1 and not periods["is_fire"].iloc[0]
