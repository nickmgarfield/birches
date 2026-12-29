"""Finds past stove days and the heat loss of the house from the electricity meter.

    python -m heating.stove_history              summary by winter
    python -m heating.stove_history --days 14    also list the most recent winter days

Takes about a minute, because it simulates every winter hour by hour.

While the stove burns, the heat pumps in its zone shut off, and the meter drops. A hidden Markov model labels each hour
as "all pumps running" or "stove zone off". It is fitted to the meter and the weather, together with the heat loss of
the house, the share of the stove zone and the electricity of everything else. It is not told the time of day at which
fires are usual.

A low hour is not proof of a fire, because sun, a warm house or a lowered thermostat also stop the pumps. An off period
counts as a likely fire only if it lasted SHORTEST_FIRE_H and the simulated zone would otherwise have cooled by
COASTING_LIMIT_F, which few people would accept.
"""

import argparse
import dataclasses
import math
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator
from scipy.optimize import minimize
from scipy.special import expit, logit

from heating.data import features, load
from heating.house import House
from heating.settings import Settings

COASTING_LIMIT_F = 8.0
SHORTEST_FIRE_H = 3
WINTER_MONTHS = (11, 12, 1, 2, 3)
# Warmer days leave too little heating to tell the two states apart.
WARMEST_DAY_F = 42.0
# Everything else in the house uses a different amount in each part of the day: night, morning, midday and evening.
PART_OF_DAY = np.array([0] * 6 + [1] * 5 + [2] * 5 + [3] * 6 + [0] * 2)
# The meter readings scatter with occasional large spikes, such as a dryer, so errors follow a Student t distribution.
_T_FREEDOM = 5


class HouseFit(NamedTuple):
    """What the meter says about the house.

    Attributes:
        ua_btu_per_h_per_f: Heat loss of the whole house.
        stove_share: Share of the heat loss in the zone with the stove.
        other_kw: Electricity of everything but heating at night, in the morning, at midday and in the evening.
        on_scatter: Relative scatter of the meter with all pumps running.
        off_scatter: The same with the stove zone off.
        stop_chance: Chance in any hour that the pumps in the stove zone stop.
        return_chance: Chance in any hour that they return.
    """

    ua_btu_per_h_per_f: float
    stove_share: float
    other_kw: tuple[float, ...]
    on_scatter: float
    off_scatter: float
    stop_chance: float
    return_chance: float


def _pack(fit: HouseFit) -> np.ndarray:
    return np.array(
        [
            fit.ua_btu_per_h_per_f / 100,
            logit(fit.stove_share),
            *np.log(fit.other_kw),
            math.log(fit.on_scatter),
            math.log(fit.off_scatter),
            logit(fit.stop_chance),
            logit(fit.return_chance),
        ]
    )


def _unpack(values: np.ndarray) -> HouseFit:
    return HouseFit(
        float(values[0]) * 100,
        float(expit(values[1])),
        tuple(np.exp(values[2:6]).tolist()),
        float(np.exp(values[6])),
        float(np.exp(values[7])),
        float(expit(values[8])),
        float(expit(values[9])),
    )


_START = HouseFit(500.0, 0.67, (0.5, 0.5, 0.5, 0.7), 0.6, 0.5, 0.08, 0.12)


def simulate_loads(hours: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Simulates the heat that each winter hour demands, and adds it to the table.

    The new columns stove_load_f and other_load_f describe the zones with and without a stove. They hold the heat
    divided by the heat loss per F, so they depend on the construction of a zone but not on its total heat loss. They
    exclude the heat from people and appliances.

    Args:
        hours (pd.DataFrame): Rows of data.features.
        settings (Settings): Settings of the house.

    Returns:
        pd.DataFrame: A copy of the hours with the new columns.
    """
    house = House(dataclasses.replace(settings, internal_gain_btu_per_h=0.0))
    known = hours[["kwh", "temp"]].notna().all(axis=1)
    winters = hours[hours["month"].isin(WINTER_MONTHS) & known]
    winter_of = winters["date"].dt.year - (winters["date"].dt.month < 7)
    periods = [(winter.index[0], winter.index[-1]) for _, winter in winters.groupby(winter_of)]
    heat = pd.concat([heat for heat, _ in house.hold(hours, periods)])
    has_stove = np.array([zone.heating.has_stove for zone in settings.building.zones])
    loads = {
        name: heat.loc[:, chosen].sum(axis=1) / max(house.ua_btu_per_h_per_f[chosen].sum(), 1e-9)
        for name, chosen in (("stove_load_f", has_stove), ("other_load_f", ~has_stove))
    }
    return hours.assign(**loads)


def select_winter_hours(hours: pd.DataFrame) -> pd.DataFrame:
    """Keeps the hours of cold winter days for which the meter, the weather and the simulated load are known.

    Args:
        hours (pd.DataFrame): Rows from simulate_loads.

    Returns:
        pd.DataFrame: The hours that the model can use.
    """
    is_winter = hours["month"].isin(WINTER_MONTHS) & (hours["t24"] < WARMEST_DAY_F)
    return hours[is_winter & hours[["kwh", "temp", "stove_load_f", "other_load_f"]].notna().all(axis=1)]


class MeterModel:
    """Predicts the meter in both states and labels each hour. Holds one set of winter hours."""

    def __init__(self, hours: pd.DataFrame, settings: Settings):
        self.hours = hours
        self._usual_temp_f = settings.comfort.usual
        self._internal_gain = settings.internal_gain_btu_per_h
        heating = [zone.heating for zone in settings.building.zones]
        self._stove_units = sum(zone.outdoor_units for zone in heating if zone.has_stove)
        self._other_units = sum(zone.outdoor_units for zone in heating if not zone.has_stove)
        self._is_new_run = (hours.index.to_series().diff() != pd.Timedelta(hours=1)).to_numpy()

        # The power of one unit, tabulated because the fit evaluates it many times.
        unit = settings.heat_pumps.create_heater()
        temps_f, heats = np.arange(-40.0, 90.0, 2.5), np.linspace(0, 40_000, 100)
        limited = np.minimum(heats, unit.compute_max_heat(temps_f, self._usual_temp_f)[:, None])
        power_kw = unit.run_at_load(limited, temps_f[:, None], self._usual_temp_f).power_kw
        self._power_kw = RegularGridInterpolator((temps_f, heats), power_kw)

    def predict_kw(self, fit: HouseFit) -> tuple[np.ndarray, np.ndarray]:
        """Predicts the meter with all pumps running and with the stove zone off.

        Args:
            fit (HouseFit): What is assumed about the house.

        Returns:
            tuple[np.ndarray, np.ndarray]: Power in kW in each hour, with all pumps running and with the stove zone off.
        """
        hours = self.hours

        def compute_zone_kw(share, units, load_f):
            if not units:
                return np.zeros(len(hours))
            load = share * (fit.ua_btu_per_h_per_f * load_f.to_numpy() - self._internal_gain)
            return units * self._power_kw((hours["temp"], np.clip(load / units, 0, 40_000)))

        off_kw = np.array(fit.other_kw)[PART_OF_DAY[hours["hour"]]] + compute_zone_kw(
            1 - fit.stove_share, self._other_units, hours["other_load_f"]
        )
        return off_kw + compute_zone_kw(fit.stove_share, self._stove_units, hours["stove_load_f"]), off_kw

    def _compute_log_odds(self, fit: HouseFit) -> tuple[np.ndarray, np.ndarray]:
        """Computes the log density of each reading in each state, leaving out a shared constant."""

        def compute(expected_kw, scatter):
            scale = scatter * np.sqrt(expected_kw / 2)
            error = (self.hours["kwh"].to_numpy() - expected_kw) / scale
            return -np.log(scale) - (_T_FREEDOM + 1) / 2 * np.log1p(error**2 / _T_FREEDOM)

        on_kw, off_kw = self.predict_kw(fit)
        return compute(on_kw, fit.on_scatter), compute(off_kw, fit.off_scatter)

    def _filter(self, fit: HouseFit) -> tuple[float, np.ndarray]:
        """Runs forward through the hours. Returns the log likelihood and the chance of being off so far."""
        log_on, log_off = self._compute_log_odds(fit)
        highest = np.maximum(log_on, log_off)
        usual_off = fit.stop_chance / (fit.stop_chance + fit.return_chance)
        log_likelihood, off, chances = float(highest.sum()), usual_off, []
        for on_density, off_density, is_new_run in zip(
            np.exp(log_on - highest).tolist(),
            np.exp(log_off - highest).tolist(),
            self._is_new_run.tolist(),
            strict=True,
        ):
            before = usual_off if is_new_run else off * (1 - fit.return_chance) + (1 - off) * fit.stop_chance
            total = before * off_density + (1 - before) * on_density
            log_likelihood += math.log(total)
            off = before * off_density / total
            chances.append(off)
        return log_likelihood, np.array(chances)

    def fit(self, stove_share: float | None = None) -> HouseFit:
        """Finds the house that makes the readings most likely.

        Args:
            stove_share (float | None): Share of the heat loss in the zone with the stove. None finds that too.

        Returns:
            HouseFit: The most likely house.
        """
        start = _START if stove_share is None else _START._replace(stove_share=stove_share)
        values = _pack(start)
        bounds = [(None, None)] * len(values)
        if stove_share is not None:
            bounds[1] = (values[1], values[1])
        result = minimize(
            lambda values: -self._filter(_unpack(values))[0],
            values,
            method="L-BFGS-B",
            bounds=bounds,
            options={"maxiter": 60},
        )
        return _unpack(result.x)

    def compute_log_likelihood(self, fit: HouseFit) -> float:
        """Computes how likely the readings are if the house is as given, up to a constant.

        Args:
            fit (HouseFit): What is assumed about the house.

        Returns:
            float: The logarithm of the likelihood.
        """
        return self._filter(fit)[0]

    def compute_off_chance(self, fit: HouseFit) -> pd.Series:
        """Computes the chance that the stove zone was off in each hour, given all hours before and after it.

        Args:
            fit (HouseFit): What is assumed about the house.

        Returns:
            pd.Series: Chance from 0 to 1, by hour.
        """
        _, filtered = self._filter(fit)
        smoothed = filtered.copy()
        for i in range(len(filtered) - 2, -1, -1):
            if self._is_new_run[i + 1]:
                continue
            before = filtered[i] * (1 - fit.return_chance) + (1 - filtered[i]) * fit.stop_chance
            smoothed[i] = filtered[i] * (
                (1 - fit.return_chance) * smoothed[i + 1] / before
                + fit.return_chance * (1 - smoothed[i + 1]) / (1 - before)
            )
        return pd.Series(smoothed, self.hours.index)


def find_off_periods(hours: pd.DataFrame, off_chance: pd.Series, fit: HouseFit, settings: Settings) -> pd.DataFrame:
    """Lists the periods with the stove zone off, and how far the zone would have cooled in each without a fire.

    Args:
        hours (pd.DataFrame): Rows from simulate_loads.
        off_chance (pd.Series): Chance that the stove zone was off, by hour.
        fit (HouseFit): What the meter says about the house.
        settings (Settings): Settings of the house.

    Returns:
        pd.DataFrame: One row for each period, with its times, the cooling in F and whether a fire is likely.
    """
    house = House(settings)
    has_stove = [zone.heating.has_stove for zone in settings.building.zones]
    uas = house.ua_btu_per_h_per_f[has_stove]
    # Response per F of load, averaged over the zones with a stove.
    response = np.average(house.heat_response_f[has_stove] * uas[:, None], axis=0, weights=uas)
    gain_f = settings.internal_gain_btu_per_h / fit.ua_btu_per_h_per_f
    is_off = off_chance > 0.5
    is_new = (is_off != is_off.shift()) | (hours.index.to_series().diff() != pd.Timedelta(hours=1))
    rows = []
    for _, period in hours[is_off].groupby(is_new.cumsum()[is_off]):
        # Heat left out long ago hardly matters any more.
        missing_f = np.clip(period["stove_load_f"].to_numpy()[-len(response) :] - gain_f, 0, None)
        rows.append(
            {
                "date": period["date"].iloc[0],
                "stopped": period["hour"].iloc[0],
                "hours": len(period),
                "returned": (period["hour"].iloc[-1] + 1) % 24,
                "outdoor_f": period["temp"].mean(),
                "drop_f": float(missing_f[::-1] @ response[: len(missing_f)]),
            }
        )
    periods = pd.DataFrame(rows)
    periods["is_fire"] = (periods["drop_f"] >= COASTING_LIMIT_F) & (periods["hours"] >= SHORTEST_FIRE_H)
    return periods


def _find_overloads(hours: pd.DataFrame, fit: HouseFit, settings: Settings) -> str:
    """Finds zones that would lose more heat in the coldest tenth of the hours than their heat pumps can supply."""
    coldest = hours[hours["temp"] <= hours["temp"].quantile(0.1)]
    unit = settings.heat_pumps.create_heater()
    most = unit.compute_max_heat(coldest["temp"].to_numpy(), settings.comfort.usual).mean()
    found = []
    for name, has_stove, column in (("stove zone", True, "stove_load_f"), ("other zone", False, "other_load_f")):
        units = sum(
            zone.heating.outdoor_units for zone in settings.building.zones if zone.heating.has_stove == has_stove
        )
        share = fit.stove_share if has_stove else 1 - fit.stove_share
        load = share * (fit.ua_btu_per_h_per_f * coldest[column].mean() - settings.internal_gain_btu_per_h)
        if units and load > 1.1 * units * most:
            found.append(f"the {name} would need {load / (units * most) - 1:.0%} more than its heat pumps can supply")
    return " and ".join(found)


def _format_clock(hour: float) -> str:
    hour = round(hour) % 24
    return f"{(hour + 11) % 12 + 1}{'am' if hour < 12 else 'pm'}"


def _find_typical_hour(hours_of_day: pd.Series, day_starts: int) -> str:
    return _format_clock(((hours_of_day - day_starts) % 24).median() + day_starts)


def main(argv: list[str] | None = None) -> None:
    """Prints what the meter says about the house and its fires.

    Args:
        argv (list[str] | None): Command line arguments. None takes those of the program.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", default="2000-01-01", help="fit the house to winters after this date")
    parser.add_argument(
        "--stove-share", type=float, help="share of the heat loss in the stove zone, instead of the one that fits best"
    )
    parser.add_argument("--days", type=int, default=0, help="also list this many of the latest winter days")
    args = parser.parse_args(argv)

    settings = Settings.load()
    every_winter = select_winter_hours(simulate_loads(features(load()), settings))
    recent = every_winter[every_winter["date"] >= args.since]
    model = MeterModel(recent, settings)
    fit = model.fit(args.stove_share)
    print("The house, given the heat pumps in house.toml:")
    print(f"  Heat loss {fit.ua_btu_per_h_per_f:.0f} Btu/h per F, of which {fit.stove_share:.0%} in the stove zone")
    stove_ua = fit.stove_share * fit.ua_btu_per_h_per_f
    print(
        f"  To use it, set metered_ua_btu_per_h_per_f to {stove_ua:.0f} in the zone with the stove, and to "
        f"{fit.ua_btu_per_h_per_f - stove_ua:.0f} in the rest"
    )

    overloads = _find_overloads(recent, fit, settings)
    if overloads:
        print(f"  Doubtful, because {overloads}. Try another --stove-share.")

    print("\nStove by winter. In a likely fire, the simulated house could not have coasted that long.")
    print(f"{'winter':10}{'cold days':>11}{'likely fire':>14}{'pumps off, unclear':>20}{'pumps stop':>12}{'return':>8}")
    winter_of = every_winter["date"].dt.year - (every_winter["date"].dt.month < 7)
    for winter, hours in every_winter.groupby(winter_of):
        winter_model = MeterModel(hours, settings)
        winter_fit = winter_model.fit(args.stove_share)
        periods = find_off_periods(hours, winter_model.compute_off_chance(winter_fit), winter_fit, settings)
        fires = periods[periods["is_fire"]]
        unclear = periods[
            ~periods["is_fire"] & (periods["hours"] >= SHORTEST_FIRE_H) & ~periods["date"].isin(fires["date"])
        ]
        print(
            f"{winter}-{(winter + 1) % 100:02d}   {hours['date'].nunique():>11}{fires['date'].nunique():>14}"
            f"{unclear['date'].nunique():>20}{_find_typical_hour(fires['stopped'], 5):>12}"
            f"{_find_typical_hour(fires['returned'], 12):>8}"
        )

    if args.days:
        print("\nLatest cold days:")
        periods = find_off_periods(recent, model.compute_off_chance(fit), fit, settings)
        for date in recent["date"].drop_duplicates().iloc[-args.days :]:
            found = periods[(periods["date"] == date) & (periods["hours"] >= SHORTEST_FIRE_H)]
            notes = [
                f"{'fire' if p.is_fire else 'unclear'}, pumps off {_format_clock(p.stopped)} to "
                f"{_format_clock(p.returned)}" + (f" {p.hours // 24} day(s) later" if p.hours >= 24 else "")
                for p in found.itertuples()
            ]
            outdoor = recent.loc[recent["date"] == date, "temp"].mean()
            print(f"  {date:%a %b %d %Y}  {outdoor:3.0f} F  {'; '.join(notes) or 'no fire seen'}")


if __name__ == "__main__":
    main()
