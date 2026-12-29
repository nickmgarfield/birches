"""Tests the plans of the planner in the house simulator, for the example house.

Running `python -m studies.validate_planner` prints the results. It takes about half a minute.

The planner treats the house as linear. Here each plan runs through the full simulation of birches.house, followed by a
day at the usual setting that repays or uses the heat left in the walls. The saving is the difference from two days at
the usual setting.
"""

import numpy as np
import pandas as pd

from birches.common.parallel import run_in_parallel
from heating.data import features, load
from heating.house import House
from heating.planner import Planner
from heating.sensitivity import find_winter_starts
from heating.settings import Settings
from studies import EXAMPLE_DIR

_EVENING_FIRE = (10, 6)  # Lit at 4 pm, ten hours after the start of the day, for six hours.


def check_day(settings: Settings, hours: pd.DataFrame, start: pd.Timestamp) -> dict | None:
    """Plans one day with and without an evening fire, and runs both plans through the simulator.

    The plans would differ in comfort if the heat pumps could not hold the usual temperature, so such days are left out.

    Args:
        settings (Settings): Settings of the house.
        hours (pd.DataFrame): Rows of data.features.
        start (pd.Timestamp): First hour of the day, in UTC.

    Returns:
        dict | None: Planned and simulated costs and savings in dollars, or None if the day is left out.
    """
    house = House(settings)
    (day,) = house.create_days(hours, [start])
    planner, usual = Planner(settings, day), settings.comfort.usual
    held = planner.hold()
    if held.room_temp_f.min() < usual - 1:
        return None
    zone_count = len(settings.building.zones)
    has_stove = [zone.heating.has_stove for zone in settings.building.zones]

    def simulate(setting_f, stove_btu_per_h):
        return house.simulate_plan(
            hours,
            start,
            np.hstack([setting_f, np.full((zone_count, 24), usual)]),
            np.hstack([np.outer(has_stove, stove_btu_per_h), np.zeros((zone_count, 24))]),
        )

    base = simulate(np.full((zone_count, 24), usual), np.zeros(24))
    row = {
        "outdoor_temp_f": day.outdoor_temp_f.mean(),
        "held planned": held.cost,
        "held simulated": sum(_compute_first_day(base, settings)),
    }
    for name, fire in (("setpoints", planner.light_fire(0, 0)), ("fire", planner.light_fire(*_EVENING_FIRE))):
        plan = planner.solve(fire)
        if plan is None:
            return None
        check = simulate(
            np.array([planner.compute_thermostat(plan, zone) for zone in range(zone_count)]), fire.heat_btu_per_h
        )
        wood = settings.prices.compute_wood_cost(fire.wood_btu)
        row[f"{name} planned"] = held.cost - plan.cost
        row[f"{name} simulated"] = base.cost - check.cost - wood
        row[f"{name} temperature error"] = np.abs(check.result.room_temp_f[:, :24] - plan.room_temp_f).mean()
    return row


def _compute_first_day(check, settings: Settings) -> np.ndarray:
    """Computes the cost of electricity in each hour of the first day."""
    return check.result.equipment.power_kw[:, :24].sum(axis=0) * settings.electricity_price


def check_plans(settings: Settings) -> pd.DataFrame:
    """Checks every fifth day of the latest winter on which the heat pumps keep up.

    Args:
        settings (Settings): Settings of the house.

    Returns:
        pd.DataFrame: One row for each day.
    """
    hours = features(load())
    starts = find_winter_starts(hours)
    recent = hours.loc[starts[0] - pd.Timedelta(days=365) :]
    rows = run_in_parallel(check_day, [(settings, recent, start) for start in starts])
    return pd.DataFrame([row for row in rows if row])


def main() -> None:
    """Prints the comparison."""
    settings = Settings.load(EXAMPLE_DIR / "house.toml")
    plans = check_plans(settings)
    print(f"Average of {len(plans)} winter days, dollars per day")
    print(plans.mean().round(2).to_string())
    for name in ("setpoints", "fire"):
        same = np.sign(plans[f"{name} planned"]) == np.sign(plans[f"{name} simulated"])
        print(f"Planner and simulator agree on whether the {name} plan pays on {same.mean():.0%} of days")


if __name__ == "__main__":
    main()
