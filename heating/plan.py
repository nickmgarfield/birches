"""Plans the next 24 hours.

    python -m heating.plan --date 2025-01-21          replay a past day (from 6 am)
    python -m heating.plan --lat 44.xx --lon -69.xx   live, using the Open-Meteo forecast

HOUSE_LAT / HOUSE_LON environment variables also work.
"""

import argparse
import dataclasses
import json
import os
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

from birches.common.units import BTU_PER_KWH
from heating.data import HISTORY, TZ, features, load
from heating.forecast import fit_predict
from heating.house import House, PlanCheck
from heating.planner import OFF_BTU_PER_H, Plan, Planner, find_breakeven_temp
from heating.settings import Settings, System


def parse_open_meteo(payload: dict) -> pd.DataFrame:
    """Converts a forecast from Open-Meteo to the columns of data.load.

    Args:
        payload (dict): The reply of the service.

    Returns:
        pd.DataFrame: Hourly weather in UTC.
    """
    hourly = payload["hourly"]
    return pd.DataFrame(
        {
            "temp": hourly["temperature_2m"],
            "rhum": hourly["relative_humidity_2m"],
            "wspd": hourly["wind_speed_10m"],
            "cloud": np.array(hourly["cloud_cover"], float) / 100,
        },
        index=pd.to_datetime(hourly["time"], unit="s", utc=True),
    ).astype(float)


def fetch_weather(latitude: str, longitude: str) -> pd.DataFrame:
    """Downloads the last three weeks and the forecast of the next days.

    Args:
        latitude (str): Latitude in degrees.
        longitude (str): Longitude in degrees.

    Returns:
        pd.DataFrame: Hourly weather in UTC, with the columns of data.load_weather.
    """
    query = {
        "latitude": latitude,
        "longitude": longitude,
        "past_days": 21,
        "forecast_days": 3,
        "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m,cloud_cover",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timeformat": "unixtime",
        "timezone": "UTC",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(query)
    with urllib.request.urlopen(url, timeout=30) as response:
        return parse_open_meteo(json.load(response))


def format_btu(value: float) -> str:
    """Writes heat to the nearest thousand Btu.

    Args:
        value (float): Heat in Btu.

    Returns:
        str: The text, with commas.
    """
    return f"{round(value, -3):,.0f}"


def format_clock(hour: int) -> str:
    """Writes an hour of the day, such as 4pm.

    Args:
        hour (int): Hour from 0 to 24.

    Returns:
        str: The text.
    """
    return f"{(hour % 24 + 11) % 12 + 1}{'am' if hour % 24 < 12 else 'pm'}"


def merge_hours(hours, values) -> list[tuple[int, int, int]]:
    """Merges hours in a row that have the same value.

    Args:
        hours (Iterable[int]): Consecutive hours.
        values (Iterable[int]): Value in each hour.

    Returns:
        list[tuple[int, int, int]]: First hour, end hour and value of each block.
    """
    blocks = []
    for hour, value in zip(hours, values, strict=True):
        if blocks and blocks[-1][2] == value:
            blocks[-1] = (blocks[-1][0], hour + 1, value)
        else:
            blocks.append((hour, hour + 1, value))
    return blocks


def print_shortfall(held: Plan, settings: Settings) -> None:
    """Says where the heating system is too small to hold the usual setting.

    Args:
        held (Plan): Plan with the thermostats left at the usual setting.
        settings (Settings): Settings of the house.
    """
    usual = settings.comfort.usual
    for zone, indoor in zip(settings.building.zones, held.room_temp_f, strict=True):
        if indoor.min() < usual - 1:
            print(
                f"  Without the stove, the {settings.system.value} can't hold {usual:.0f} F in the {zone.name}: "
                f"it falls to about {indoor.min():.0f} F."
            )


def print_stove_advice(plan: Plan, planner: Planner, house: House) -> None:
    """Says when to light the stove, and how long it keeps the heating system off, which is easy to check.

    Args:
        plan (Plan): The plan with a fire.
        planner (Planner): Planner of the day.
        house (House): The house.
    """
    settings, hours, fire = planner.settings, planner.day.hours, plan.fire
    print("\nSTOVE")
    if fire.duration_h:
        lit = hours[fire.start]
        print(
            f"  Light at {format_clock(lit)}, burn until about {format_clock(lit + fire.duration_h)}, "
            f"{round(fire.duration_h / settings.stove.interval_h)} loads of {settings.stove.pieces:g}."
        )
    else:
        print("  Skip it on cost. Burn if you want the comfort.")
    breakeven_f = find_breakeven_temp(house)
    when = "never"
    if breakeven_f is not None:
        when = "in any heating weather" if breakeven_f >= 55 else f"below about {breakeven_f:.0f} F outside"
    print(f"  Compared with the {settings.system.value}, an evening fire (4pm to 10pm) is cheaper {when}.")
    if not fire.duration_h:
        return
    held = planner.hold(fire)
    for zone, heat in zip(settings.building.zones, held.heat_btu_per_h, strict=True):
        if zone.heating.has_stove:
            running = np.flatnonzero(heat[fire.start + 1 :] > OFF_BTU_PER_H)
            advice = "should stay off for the rest of the day"
            if len(running) and running[0] < 2:
                advice = "still has to help the fire"
            elif len(running):
                advice = f"should stay off until about {format_clock(hours[fire.start + 1 + running[0]])}"
            print(f"  With the thermostat at {settings.comfort.usual:.0f} F, heating in the {zone.name} {advice}.")


def print_thermostats(plan: Plan, planner: Planner) -> None:
    """Prints the settings of each zone by time of day.

    Args:
        plan (Plan): The plan.
        planner (Planner): Planner of the day.
    """
    print("\nTHERMOSTATS")
    for index, zone in enumerate(planner.settings.building.zones):
        indoor = plan.room_temp_f[index]
        print(f"  {zone.name}, expected {indoor.min():.0f} to {indoor.max():.0f} F")
        for first, end, setting in merge_hours(planner.day.hours, planner.compute_thermostat(plan, index)):
            print(f"    {format_clock(first):>4} - {format_clock(end):<4}  {setting} F")


def print_comparison(plans: dict[str, Plan], system_name: str) -> None:
    """Prints the heat, energy and cost of several plans.

    Args:
        plans (dict[str, Plan]): The plans by name.
        system_name (str): Name of the heating system.
    """
    print("\nMODELED HEAT AND ENERGY, Btu (physics estimate, not a measurement)")
    print(f"{'':30}{'heat delivered by':^{2 * 18}}{'energy used by':^{2 * 18}}")
    print(f"{'':30}{system_name:>18}{'stove':>18}{system_name:>18}{'stove':>18}{'cost':>9}")
    for label, plan in plans.items():
        columns = (
            plan.heat_btu_per_h.sum(),
            plan.fire.heat_btu_per_h.sum(),
            plan.energy_btu_per_h.sum(),
            plan.fire.wood_btu,
        )
        cost = f"${plan.cost:.2f}"
        print(f"  {label:28}" + "".join(f"{format_btu(value):>18}" for value in columns) + f"{cost:>9}")
    print("  The cost counts heat that the day leaves in walls and floors, or takes from them.")


def print_check(check: PlanCheck, plan: Plan, settings: Settings) -> None:
    """Prints what the simulator makes of the advised settings.

    Args:
        check (PlanCheck): Result of the simulator.
        plan (Plan): The plan that was simulated.
        settings (Settings): Settings of the house.
    """
    print("\nTHE SAME SETTINGS IN THE HOUSE SIMULATOR (OCHRE)")
    wood = settings.prices.compute_wood_cost(plan.fire.wood_btu)
    print(
        f"  {format_btu(check.result.heat_btu_per_h.sum())} Btu of heat, ${check.cost + wood:.2f} "
        "before the value of leftover heat"
    )
    for zone, temps_f in zip(settings.building.zones, check.result.room_temp_f, strict=True):
        print(f"  {zone.name}: {temps_f.min():.0f} to {temps_f.max():.0f} F")


def main(argv: list[str] | None = None) -> None:
    """Prints the forecast and the plan.

    Args:
        argv (list[str] | None): Command line arguments. None takes those of the program.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="replay a past day, YYYY-MM-DD")
    parser.add_argument("--lat", default=os.environ.get("HOUSE_LAT"))
    parser.add_argument("--lon", default=os.environ.get("HOUSE_LON"))
    parser.add_argument("--stove", help="force a window, e.g. 16-22, or 'none'")
    systems = [system.name.lower() for system in System]
    parser.add_argument("--system", choices=systems, help="what heats the house, instead of the one in the settings")
    parser.add_argument("--config", help="settings file to use instead of house.toml")
    arguments = parser.parse_args(argv)

    month = pd.Timestamp(arguments.date).month if arguments.date else pd.Timestamp.now(TZ).month
    try:
        settings = Settings.load(arguments.config, month)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if arguments.system:
        settings = dataclasses.replace(settings, system=System[arguments.system.upper()])

    history = load()
    if arguments.date:
        start = pd.Timestamp(f"{arguments.date} 06:00", tz=TZ).tz_convert("UTC")
    elif arguments.lat and arguments.lon:
        start = pd.Timestamp.now("UTC").ceil("h")
        weather = fetch_weather(arguments.lat, arguments.lon)
        history = weather.combine_first(history).reindex(columns=history.columns).asfreq("h")
    else:
        parser.error("give --date for a replay, or --lat and --lon for a live plan")

    hours = features(history, settings.location.latitude, settings.location.longitude)
    window = hours[start : start + pd.Timedelta(hours=23)]
    if len(window) < 24 or window["temp"].isna().any():
        parser.error("no complete weather for that window")
    has_history = window[HISTORY].notna().all().all()
    # Train only on what was known when the plan was made.
    known = hours[hours["date"] < (start.tz_convert(TZ) - pd.Timedelta(days=1)).normalize().tz_localize(None)]
    forecast_kwh = fit_predict(known, window, use_history=has_history).sum()

    house = House(settings)
    planner = Planner(settings, house.create_days(hours, [start])[0])
    without_stove, best = planner.optimize()
    if arguments.stove == "none":
        best = without_stove
    elif arguments.stove:
        first, end = map(int, arguments.stove.split("-"))
        best = planner.solve(planner.light_fire(int(np.flatnonzero(planner.day.hours == first)[0]), end - first))
    if best is None:
        print("The model can't hold your comfort limits with that fire. Try a different window.")
        return

    outdoor = planner.day.outdoor_temp_f
    print(f"\n{start.tz_convert(TZ):%A %b %-d, %-I %p} + 24 h   outside {outdoor.min():.0f} to {outdoor.max():.0f} F")
    print(
        f"\nELECTRICITY FORECAST (from your meter history): {format_btu(forecast_kwh * BTU_PER_KWH)} Btu, "
        f"${forecast_kwh * settings.electricity_price:.2f}"
    )
    if not has_history:
        print("  No recent meter data, so this uses weather only and is less accurate.")
    if arguments.date and window["kwh"].notna().all():
        print(f"  Actually used: {format_btu(window['kwh'].sum() * BTU_PER_KWH)} Btu")

    held = planner.hold()
    print_shortfall(held, settings)
    print_stove_advice(best, planner, house)
    print_thermostats(best, planner)

    label = f"Hold {settings.comfort.usual:.0f} F"
    plans = {f"{label}, no stove": held}
    if without_stove:
        plans["Best setpoints, no stove"] = without_stove
    if best.fire.duration_h:
        plans |= {f"{label} + this stove run": planner.hold(best.fire), "Best setpoints + stove": best}
    print_comparison(plans, settings.system.value)
    thermostats = np.array([planner.compute_thermostat(best, index) for index in range(len(settings.building.zones))])
    stove = np.outer([zone.heating.has_stove for zone in settings.building.zones], best.fire.heat_btu_per_h)
    print_check(house.simulate_plan(hours, start, thermostats, stove), best, settings)


if __name__ == "__main__":
    main()
