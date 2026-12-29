"""Computes the heat loss of the house from its construction, and compares it with the value that the meter implies.

Running `python -m heating.envelope [path/to/file.toml]` prints where the heat goes and what common improvements
would save. The file, by default the one of the current house, describes the house in its table [building]. Attributes
that it leaves out are taken from TYPICAL.
"""

import dataclasses
import pathlib
import sys

import pandas as pd

from birches.house import (
    AtticConstruction,
    Building,
    FoundationConstruction,
    FoundationType,
    UnlistedWindows,
    WallConstruction,
    WindowType,
    Zone,
    compute_buildings_ua,
)
from birches.house.heat_loss import PARTS
from birches.house.weather import OUTDOOR_TEMP_F, WIND_MPH
from heating.settings import DEFAULT_PATH

_WORTHWHILE_R = 5

# ASSUMED: an old house in Maine that has seen some improvements.
TYPICAL_YEAR_BUILT = 1900
TYPICAL = Zone(
    name="typical",
    width_ft=26,
    length_ft=32,
    stories=2,
    ceiling_height_ft=7.5,
    walls=WallConstruction(cavity_r=11, stud_depth_in=3.5),
    attic=AtticConstruction(insulation_r=30),
    foundation=FoundationConstruction(FoundationType.UNHEATED_BASEMENT, 1.5, 5.5, wall_r=0, floor_insulation_r=0),
    glazing=WindowType.DOUBLE,
    unlisted_windows=UnlistedWindows(window_share=0.12),
)


def _raise_attic(zone: Zone) -> Zone:
    if zone.attic.insulation_r > 49 - _WORTHWHILE_R:
        return zone
    return dataclasses.replace(zone, attic=AtticConstruction(insulation_r=49))


def _fill_walls(zone: Zone) -> Zone:
    if zone.walls.cavity_r > 13 - _WORTHWHILE_R:
        return zone
    return dataclasses.replace(zone, walls=dataclasses.replace(zone.walls, cavity_r=13))


def _add_storm_windows(zone: Zone) -> Zone:
    storm = WindowType.SINGLE_WITH_LOW_E_STORM
    openings = tuple(
        dataclasses.replace(item, glazing=storm) if item.glazing is WindowType.SINGLE else item
        for item in zone.openings
    )
    glazing = storm if zone.glazing is WindowType.SINGLE else zone.glazing
    return dataclasses.replace(zone, openings=openings, glazing=glazing)


def _insulate_foundation(zone: Zone) -> Zone:
    if zone.foundation.wall_r > 10 - _WORTHWHILE_R:
        return zone
    return dataclasses.replace(zone, foundation=dataclasses.replace(zone.foundation, wall_r=10))


_IMPROVEMENTS = {
    "Raise attic insulation to R-49": _raise_attic,
    "Fill the walls (R-13)": _fill_walls,
    "Low-E storm windows over single panes": _add_storm_windows,
    "R-10 on basement or crawlspace walls": _insulate_foundation,
}


def fill_with_typical(building: Building) -> Building:
    """Fills the attributes that nobody knows with typical ones.

    Args:
        building (Building): The building.

    Returns:
        Building: A copy in which nothing is unknown.
    """
    if building.air_changes_at_50_pa is None and building.year_built is None:
        building = dataclasses.replace(building, year_built=TYPICAL_YEAR_BUILT)
    return building.fill_unknowns(Building(tuple(dataclasses.replace(TYPICAL, name=z.name) for z in building.zones)))


def compute_heat_loss(building: Building) -> pd.DataFrame:
    """Simulates the heat loss of each zone on a typical winter day, in Btu/h per F of temperature difference.

    Args:
        building (Building): The building.

    Returns:
        pd.DataFrame: Heat loss in Btu/h per F, with a row for each part and a column for each zone, and totals of both.

    Raises:
        ValueError: Something about the building is unknown.
    """
    if unknowns := building.list_unknowns():
        raise ValueError("These attributes are unknown: " + "; ".join(unknowns))
    table = pd.DataFrame(compute_buildings_ua([building])[0].T, PARTS, [zone.name for zone in building.zones])
    table["whole house"] = table.sum(axis=1)
    table.loc["total"] = table.sum()
    return table


def compute_zone_ua(building: Building, use_meter: bool = True) -> dict[str, float]:
    """Computes the heat loss of each zone, from the meter where known and else from its construction.

    Args:
        building (Building): The building.
        use_meter (bool): Whether to use the values from the meter.

    Returns:
        dict[str, float]: Heat loss in Btu/h per F, by the name of the zone.
    """
    if use_meter and building.metered_ua_btu_per_h_per_f is not None:
        return {zone.name: zone.metered_ua_btu_per_h_per_f for zone in building.zones}
    computed = compute_heat_loss(fill_with_typical(building)).loc["total"]
    return {
        zone.name: float(computed[zone.name])
        if zone.metered_ua_btu_per_h_per_f is None or not use_meter
        else zone.metered_ua_btu_per_h_per_f
        for zone in building.zones
    }


def compute_savings(building: Building) -> pd.Series:
    """Computes how much each improvement reduces the heat loss of the whole house.

    An improvement is left out where the house already does nearly as well or better.

    Args:
        building (Building): The building.

    Returns:
        pd.Series: Savings in Btu/h per F by improvement, largest first.
    """
    improved = {label: building.replace_zones(change) for label, change in _IMPROVEMENTS.items()}
    improved["Seal a third of the air leaks"] = dataclasses.replace(building, sealed_leak_share=1 / 3)
    before = compute_heat_loss(building).loc["total", "whole house"]
    savings = {
        label: before - compute_heat_loss(changed).loc["total", "whole house"] for label, changed in improved.items()
    }
    return pd.Series({label: saving for label, saving in savings.items() if saving > 0.5}, dtype=float).sort_values(
        ascending=False
    )


def main() -> None:
    """Prints the heat loss, the comparison with the meter and the value of improvements."""
    path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    known = Building.from_toml(path)
    building = fill_with_typical(known)
    if unknowns := known.list_unknowns():
        print(f"Not in {path.name}, so typical values are assumed:")
        print("".join(f"  {name}\n" for name in unknowns))
    table = compute_heat_loss(building)
    print(f"Heat loss in Btu/h per F, at {OUTDOOR_TEMP_F:.0f} F outdoors and {WIND_MPH:.0f} mph of wind")
    print(table.round(0).astype(int).to_string())

    computed_ua = table.loc["total", "whole house"]
    print(f"\nFrom construction: {computed_ua:.0f}", end="")
    if metered_ua := known.metered_ua_btu_per_h_per_f:
        print(f"   From the meter: {metered_ua:.0f}   Difference: {computed_ua / metered_ua - 1:+.0%}")
        for zone in known.zones:
            share, metered_share = (
                table.loc["total", zone.name] / computed_ua,
                zone.metered_ua_btu_per_h_per_f / metered_ua,
            )
            print(f"Share of the {zone.name}: {share:.0%} from construction, {metered_share:.0%} from the meter")
    else:
        print("   No value from the meter")

    print("\nReduction in heat loss from each improvement alone, in Btu/h per F")
    for label, saving in compute_savings(building).items():
        print(f"  {label:<40}{saving:5.0f}  ({saving / computed_ua:.0%})")


if __name__ == "__main__":
    main()
