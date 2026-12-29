"""Tests whether the choice between stove and heat pumps depends on the building.

    python -m heating.sensitivity [--rate seasonal_heat_pump] [--percentile 25] [--stove-share 0.4]

Imagines the house of house.toml with other floor areas and constructions, simulates each through the latest winter, and
compares the best day without the stove with the same day plus a fire from 4 to 10 pm. The heating system stays the
same. Takes about a minute.
"""

import argparse
import dataclasses
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.common.parallel import run_in_parallel
from birches.common.units import BTU_PER_KWH
from birches.house import Building, UnlistedWindows, WallConstruction, WindowType, Zone
from heating.costs import build_cost_tables
from heating.data import TZ, features, load
from heating.envelope import compute_zone_ua
from heating.house import Day, House
from heating.planner import BTU_PER_MMBTU, Planner, compute_wood_heat_price
from heating.settings import Settings

FLOOR_AREAS_FT2 = (1000, 1500, 2000, 3000)


class Quality(NamedTuple):
    """How well an imagined house is built."""

    walls: WallConstruction
    attic_r: float
    foundation_r: float
    glazing: WindowType | float
    air_changes_at_50_pa: float


QUALITIES = {
    "tight, superinsulated": Quality(WallConstruction(19, 5.5, foam_board_r=10), 60, 20, 0.25, 1.5),
    "well insulated": Quality(WallConstruction(19, 5.5), 49, 10, WindowType.DOUBLE_LOW_E, 4.0),
    "average": Quality(WallConstruction(11, 3.5), 30, 0, WindowType.DOUBLE, 9.0),
    "old and leaky": Quality(WallConstruction(0, 3.5), 11, 0, WindowType.SINGLE_WITH_STORM, 18.0),
}
# Windows of the imagined houses, as a share of the walls.
_WINDOW_SHARE = 0.12
WINTER_DAYS = 151
_EVENING_HOUR = 16
_EVENING_FIRE_H = 6


class Evaluation(NamedTuple):
    """What a fire every evening would do for one house over the winter.

    Attributes:
        pump_cost: Cost of heating without the stove, in dollars per winter.
        every_night: Saving from a fire every evening. Negative if it costs more.
        best_nights: Saving from a fire only on evenings when it pays.
        used_share: Share of the stove heat that replaces other heat.
        pays_below_f: Outdoor temperature below which a fire pays, or None.
        short_share: Share of days on which the heating system alone cannot keep up.
    """

    pump_cost: float
    every_night: float
    best_nights: float
    used_share: float
    pays_below_f: float | None
    short_share: float


def find_winter_starts(hours: pd.DataFrame, step: int = 5) -> list[pd.Timestamp]:
    """Finds the first hour, 6 am, of every few days of the latest whole winter, November to March.

    Args:
        hours (pd.DataFrame): Rows of data.features.
        step (int): Days from one to the next.

    Returns:
        list[pd.Timestamp]: The hours in UTC. Days with missing temperatures are left out.
    """
    last = hours.index[-1].tz_convert(TZ)
    year = last.year - (last.month < 4)
    starts = [
        pd.Timestamp(f"{date.date()} 06:00", tz=TZ).tz_convert("UTC")
        for date in pd.date_range(f"{year - 1}-11-02", f"{year}-03-30", freq=f"{step}D")
    ]
    windows = [hours.loc[start : start + pd.Timedelta(hours=23), "temp"] for start in starts]
    return [start for start, temps in zip(starts, windows, strict=True) if len(temps) == 24 and temps.notna().all()]


def evaluate(settings: Settings, days: list[Day], tables: list | None = None) -> Evaluation:
    """Compares days with and without an evening fire.

    Args:
        settings (Settings): Settings of the house.
        days (list[Day]): The days.
        tables (list | None): Cost tables for each day. None computes them.

    Returns:
        Evaluation: Averages over the days, scaled to a winter.
    """
    rows = []
    for day, day_tables in zip(days, tables or [None] * len(days), strict=True):
        planner = Planner(settings, day, day_tables)
        fire = planner.light_fire(int(np.flatnonzero(day.hours == _EVENING_HOUR)[0]), _EVENING_FIRE_H)
        # Leave out days when the heating system alone would let the house cool, since the two plans differ in comfort.
        is_short = planner.hold().room_temp_f.min() < settings.comfort.usual - 1
        without, with_fire = (None, None) if is_short else (planner.solve(), planner.solve(fire))
        saving = displaced = np.nan
        if without and with_fire:
            saving = without.cost - with_fire.cost
            displaced = without.heat_btu_per_h.sum() - with_fire.heat_btu_per_h.sum()
        rows.append(
            (
                day.outdoor_temp_f.mean(),
                without.cost if without else np.nan,
                saving,
                displaced,
                fire.heat_btu_per_h.sum(),
            )
        )
    results = pd.DataFrame(rows, columns=["outdoor_temp_f", "cost", "saving", "displaced", "fire"])
    valid = results.dropna()
    return Evaluation(
        pump_cost=valid["cost"].mean() * WINTER_DAYS,
        every_night=valid["saving"].mean() * WINTER_DAYS,
        best_nights=valid["saving"].clip(lower=0).mean() * WINTER_DAYS,
        used_share=valid["displaced"].sum() / valid["fire"].sum(),
        pays_below_f=_find_breakeven(valid),
        short_share=results["cost"].isna().mean(),
    )


def _find_breakeven(results: pd.DataFrame) -> float | None:
    """Finds where a smooth fit of the saving against outdoor temperature crosses zero."""
    if len(results) <= 5:
        return None
    temps_f = np.arange(np.ceil(results["outdoor_temp_f"].min()), results["outdoor_temp_f"].max())
    fit = np.polyval(np.polyfit(results["outdoor_temp_f"], results["saving"], 2), temps_f)
    return float(temps_f[fit > 0].max()) if np.any(fit > 0) else None


def set_heat_loss(building: Building, ua_btu_per_h_per_f: float, stove_share: float | None = None) -> Building:
    """Replaces the heat loss of the house. The zones keep their shares, unless the stove zone is given one.

    Args:
        building (Building): The building.
        ua_btu_per_h_per_f (float): New heat loss of the whole house.
        stove_share (float | None): Share of it in the zone with the stove. None keeps the shares as they are.

    Returns:
        Building: The changed copy.
    """
    uas = compute_zone_ua(building)
    total = sum(uas.values())
    zones = []
    for zone in building.zones:
        share = uas[zone.name] / total
        if stove_share is not None:
            share = stove_share if zone.heating.has_stove else 1 - stove_share
        zones.append(dataclasses.replace(zone, metered_ua_btu_per_h_per_f=share * ua_btu_per_h_per_f))
    return dataclasses.replace(building, zones=tuple(zones))


def imagine_house(settings: Settings, quality: Quality, floor_area_ft2: float) -> Settings:
    """Creates a house of the same shape and equipment, but with another size and construction.

    Args:
        settings (Settings): Settings of the house to start from.
        quality (Quality): Construction of the new house.
        floor_area_ft2 (float): Floor area of the new house.

    Returns:
        Settings: Settings of the new house.
    """
    scale = math.sqrt(floor_area_ft2 / sum(zone.floor_area_ft2 for zone in settings.building.zones))

    def rebuild(zone: Zone) -> Zone:
        return dataclasses.replace(
            zone,
            width_ft=zone.width_ft * scale,
            length_ft=zone.length_ft * scale,
            shared_wall_ft=zone.shared_wall_ft * scale,
            wall_above_neighbor_ft2=zone.wall_above_neighbor_ft2 * scale,
            walls=quality.walls,
            attic=dataclasses.replace(zone.attic, insulation_r=quality.attic_r),
            foundation=dataclasses.replace(zone.foundation, wall_r=quality.foundation_r),
            glazing=quality.glazing,
            openings=(),
            unlisted_windows=UnlistedWindows(wall_share=1.0, window_share=_WINDOW_SHARE),
            metered_ua_btu_per_h_per_f=None,
        )

    building = settings.building.replace_zones(rebuild)
    building = dataclasses.replace(building, air_changes_at_50_pa=quality.air_changes_at_50_pa, sealed_leak_share=0.0)
    return dataclasses.replace(settings, building=building)


def _evaluate_house(
    settings: Settings, stove_share: float | None, hours: pd.DataFrame, starts: list, tables: list
) -> tuple[float, Evaluation]:
    """Simulates and evaluates one house. Returns its heat loss as well."""
    uas = compute_zone_ua(settings.building)
    if stove_share:
        settings = dataclasses.replace(
            settings, building=set_heat_loss(settings.building, sum(uas.values()), stove_share)
        )
    return sum(uas.values()), evaluate(settings, House(settings).create_days(hours, starts), tables)


def _apply_arguments(settings: Settings, arguments: argparse.Namespace) -> Settings:
    if arguments.rate:
        electricity = dataclasses.replace(settings.prices.electricity, rate=arguments.rate)
        settings = dataclasses.replace(settings, prices=dataclasses.replace(settings.prices, electricity=electricity))
    if arguments.percentile:
        heat_pumps = dataclasses.replace(settings.heat_pumps, percentile=arguments.percentile)
        settings = dataclasses.replace(settings, heat_pumps=heat_pumps)

    def multiply_units(zone):
        heating = dataclasses.replace(zone.heating, outdoor_units=zone.heating.outdoor_units * arguments.pumps)
        return dataclasses.replace(zone, heating=heating)

    return dataclasses.replace(settings, building=settings.building.replace_zones(multiply_units))


def main() -> None:
    """Prints one row for the house in house.toml and one for each imagined house."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rate", help="delivery rate, one of those in house.toml")
    parser.add_argument("--percentile", type=float, help="quality of the heat pump installation, 25 to 75")
    parser.add_argument("--stove-share", type=float, help="share of the heat loss in the zone with the stove")
    parser.add_argument("--pumps", type=float, default=1, help="multiply the number of outdoor units")
    arguments = parser.parse_args()
    settings = _apply_arguments(Settings.load(), arguments)

    hours = features(load())
    starts = find_winter_starts(hours)
    zones, uas = settings.building.zones, compute_zone_ua(settings.building)
    stove_share = arguments.stove_share or (
        sum(uas[zone.name] for zone in zones if zone.heating.has_stove) / sum(uas.values())
    )
    print(
        f"rate {settings.prices.electricity.rate}, "
        f"electricity ${settings.electricity_price / BTU_PER_KWH * BTU_PER_MMBTU:.0f} and "
        f"wood heat ${compute_wood_heat_price(settings):.0f} per million Btu, "
        f"{sum(zone.heating.outdoor_units for zone in zones):g} heat pumps at percentile "
        f"{settings.heat_pumps.percentile:.0f}, stove zone {stove_share:.0%} of heat loss, {len(starts)} sample days"
    )
    print("$ columns are for Nov-Mar. Where pumps fall short, rows cover only the days they keep up; try --pumps 2.")
    print(
        f"{'construction':24}{'sq ft':>6}{'UA Btu/h/F':>12}{'pumps $':>9}{'heat used':>11}{'pays below':>12}"
        f"{'every night':>13}{'best nights':>13}{'pumps short':>13}"
    )
    houses = [("house.toml", "-", settings)] + [
        (name, area, imagine_house(settings, quality, area))
        for name, quality in QUALITIES.items()
        for area in FLOOR_AREAS_FT2
    ]
    # The building does not change the cost of heat.
    tables = [
        build_cost_tables(settings, hours.loc[start : start + pd.Timedelta(hours=23), "temp"].to_numpy())
        for start in starts
    ]
    recent = hours.loc[starts[0] - pd.Timedelta(days=365) :]
    results = run_in_parallel(
        _evaluate_house, [(house, arguments.stove_share, recent, starts, tables) for *_, house in houses]
    )
    for (name, area, _), (ua, result) in zip(houses, results, strict=True):
        pays = "never" if result.pays_below_f is None else f"{result.pays_below_f:.0f} F"
        print(
            f"{name:24}{area:>6}{ua:12.0f}{result.pump_cost:9.0f}"
            f"{result.used_share:11.0%}{pays:>12}{result.every_night:+13.0f}{result.best_nights:+13.0f}"
            f"{result.short_share:13.0%}"
        )


if __name__ == "__main__":
    main()
