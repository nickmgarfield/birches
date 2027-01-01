"""Shows what each renovation of an old Maine house saved, and which of the next ones would pay.

Usage: python examples/renovate_old_house.py

It needs `pip install "birches[house]"`, because the house simulator works out the heat loss. To describe another
house, change the numbers in capital letters and the rooms in create_house().

The house is invented, but it is like many in Maine: built around 1930 without insulation and improved a piece at a
time. Cellulose was blown into the walls and the attic. Later the south wall was opened and filled with spray foam on
the first floor and with rockwool on the second, and the brick of the basement wall above the ground was sprayed with
foam. The fieldstone below the ground is bare, and the basement floor is dirt under a vapor barrier. The main house has
four rooms on each floor, and a one-story ell at its west end has two.

Each stack of rooms is a zone of its own, so the second table says which rooms lose the most. Heat loss does not
depend on where the heaters are. For the record: a ductless heat pump hangs in the middle of the south wall of the
southwest room downstairs, a second in the upstairs hallway, and a third in the middle of the ell. A wood stove stands
in the southeast room downstairs, which is open to the southwest room.

The last table is about what to do next: mineral wool between the joists of the basement ceiling, more insulation on
the attic floor in four materials, sealing the leaks of the attic floor, and storm windows. It counts materials only,
at the prices below, and the savings of heat pumps at one price of electricity.

What the numbers leave out:

- The air leakage is that of an average house of this age. Only a blower door test says what it is, and what sealing
  closed.
- The soil is taken to be as cold as the air, so the savings of the basement ceiling are somewhat too high.
- A basement under an insulated floor is colder. Pipes there may need protection.
- Storm windows count twice: the second pane, and the drafts through the sashes that they stop. The drafts are those
  measured on old windows in Vermont (see birches/house/drafts.py), not those of this house.
"""

import dataclasses

import numpy as np

import birches
from birches import HeatPumpSystemType
from birches.common.units import BTU_PER_KWH, BTU_PER_MMBTU
from birches.house import Insulation, compute_insulation_r, compute_sash_leak_share, compute_zone_loss
from birches.house.building import estimate_air_changes
from birches.house.heat_loss import PARTS

# ASSUMED: the size of the house. The long sides of the main house face south and north.
YEAR_BUILT = 1930
MAIN_WIDTH_FT, MAIN_LENGTH_FT, MAIN_STORIES = 28, 32, 2
ELL_WIDTH_FT, ELL_LENGTH_FT = 16, 22
CEILING_HEIGHT_FT = 8
# The ell's wall divides it into a third and two thirds.
ELL_NEAR_SHARE = 1 / 3
# ASSUMED: windows as a share of the walls.
WINDOW_SHARE = 0.12

# ASSUMED: windows 34 inches wide and 6 ft high. Each floor of the main house has two on the south, two on the north and
# three on the east. The ell has two and a door on the south and one window on the west.
WINDOW_WIDTH_FT, WINDOW_HEIGHT_FT = 34 / 12, 6.0
DOOR_WIDTH_FT, DOOR_HEIGHT_FT = 3.0, 6.7
# ASSUMED: the old sashes have one pane and no storm windows.
GLAZING = birches.WindowType.SINGLE
WINDOWS = {
    "Single pane": birches.WindowType.SINGLE,
    "Storm windows": birches.WindowType.SINGLE_WITH_STORM,
    "Low-e storm windows": birches.WindowType.SINGLE_WITH_LOW_E_STORM,
}

# Studs of old houses are a full 4 inches deep, and the attic joists 6.
STUD_DEPTH_IN = 4.0
WALL_CELLULOSE_R = compute_insulation_r(Insulation.CELLULOSE_DENSE, STUD_DEPTH_IN)
ATTIC_CELLULOSE_R = compute_insulation_r(Insulation.CELLULOSE_LOOSE, 6.0)
ROCKWOOL_R = compute_insulation_r(Insulation.MINERAL_WOOL_BATT, 3.5)
# ASSUMED: 3 inches of closed-cell foam in the south wall and 2 inches on the brick.
WALL_FOAM_R = compute_insulation_r(Insulation.CLOSED_CELL_FOAM, 3.0)
BASEMENT_FOAM_R = compute_insulation_r(Insulation.CLOSED_CELL_FOAM, 2.0)
# ASSUMED: the basement is 5 ft deep, and the first floor is 1.5 ft above the ground. The ell stands on a slab with R-5
# around its edge.
BASEMENT_DEPTH_FT, FLOOR_HEIGHT_FT = 5.0, 1.5
SLAB_EDGE_R = 5

# The renovations in the order they were made. Each step keeps those before it.
STEPS = (
    "As built",
    "Cellulose in the walls",
    "Cellulose in the attic",
    "South wall redone",
    "Foam on the basement wall",
)

OUTDOOR_TEMP_F, ROOM_TEMP_F = 5.0, 68.0

# Hours of a year in each 5 F of outdoor temperature, by the middle of the step. Counted at the airport of Augusta,
# Maine, from July 2024 to June 2025, as in examples/compare_heaters.py.
OUTDOOR_TEMPS_F = np.arange(-7.5, 60, 5)
HOURS = np.array([1, 21, 26, 89, 240, 452, 543, 413, 642, 773, 644, 507, 788, 752])
# ASSUMED: sun, people and appliances heat the house in warmer weather than this.
BALANCE_TEMP_F = 60
# Dollars per kWh, the average for homes in Maine from January to October 2026 (https://www.eia.gov/electricity/monthly/).
ELECTRICITY_PRICE = 0.303
# What could be done next. Batts as thick as 2x6 and 2x8 lumber go between the basement joists, whichever fits. On the
# attic floor, batts of 7.25 inches or 9 inches of loose fill go over the cellulose that is there.
JOIST_BATTS_IN = (5.5, 7.25)
ATTIC_BATT_IN, ATTIC_LOOSE_IN = 7.25, 9.0
# ASSUMED: share of all leaks of the house that sealing the attic floor closes.
ATTIC_SEALED_LEAK_SHARE = 0.15
# Dollars for the materials of a square foot, an inch thick. Mineral wool is the price of a pallet of R-30 Comfortbatt
# at Home Depot in January 2027, $3.48 per ft2. ASSUMED: wood fiber batts cost the same, a 25 lb bag of cellulose costs
# $17 and covers 26 ft2 at R-30, and a bag of loose wood fiber costs $35 and covers 23 ft2 at R-30.
PRICES_PER_FT2_IN = {
    Insulation.MINERAL_WOOL_BATT: 0.48,
    Insulation.WOOD_FIBER_BATT: 0.48,
    Insulation.CELLULOSE_LOOSE: 0.07,
    Insulation.WOOD_FIBER_LOOSE: 0.17,
}
# ASSUMED: dollars for cans of foam and caulk, and for each storm window of this size.
SEALING_COST = 300
STORM_WINDOW_COST, LOW_E_STORM_WINDOW_COST = 180, 230

# ASSUMED: three ductless heat pumps of this size. Electric baseboards make up for what they cannot deliver.
HEAT_PUMPS = birches.HeaterGroup(
    birches.InstalledHeatPump.from_system_type(birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE), 3
)


def create_house(
    step: int = len(STEPS) - 1,
    *,
    joist_r: float = 0.0,
    added_attic_r: float = 0.0,
    sealed_leak_share: float = 0.0,
    glazing: birches.WindowType = GLAZING,
) -> birches.Building:
    """Describes the house after one of the renovations, and with any of those that could come next.

    Args:
        step (int): Index of the last renovation made, in STEPS. The default is the house of today.
        joist_r (float): Insulation between the joists of the basement ceiling.
        added_attic_r (float): Insulation added on the attic floor.
        sealed_leak_share (float): Share of the leaks that were closed.
        glazing (birches.WindowType): Kind of all the windows.

    Returns:
        birches.Building: The house, with a zone for each stack of rooms of the main house and for each room of the ell.
    """
    walls = birches.WallConstruction(WALL_CELLULOSE_R if step >= 1 else 0, STUD_DEPTH_IN)
    shared = {
        "ceiling_height_ft": CEILING_HEIGHT_FT,
        "walls": walls,
        "attic": birches.AtticConstruction((ATTIC_CELLULOSE_R if step >= 2 else 0) + added_attic_r),
        "glazing": glazing,
        "seen_sides": tuple(birches.Side),
        "unlisted_windows": birches.UnlistedWindows(wall_share=0.0),
    }

    def list_windows(**counts: int) -> tuple[birches.Opening, ...]:
        window = birches.OpeningType.WINDOW
        return tuple(
            birches.Opening(window, WINDOW_WIDTH_FT, WINDOW_HEIGHT_FT, count, side=birches.Side[side.upper()])
            for side, count in counts.items()
        )

    basement = birches.FoundationConstruction(
        birches.FoundationType.UNHEATED_BASEMENT,
        FLOOR_HEIGHT_FT,
        BASEMENT_DEPTH_FT,
        wall_r=0,
        floor_insulation_r=joist_r,
        above_ground_wall_r=BASEMENT_FOAM_R if step >= 4 else 0,
    )
    # Each stack of rooms has one wall on a long side of the house and one on a short side, and touches two others.
    room_width_ft, room_length_ft = MAIN_WIDTH_FT / 2, MAIN_LENGTH_FT / 2
    # Windows of both floors together. Those of a side are split between its two stacks.
    windows = {
        "Southwest": list_windows(south=2),
        "Southeast": list_windows(south=2, east=3),
        "Northwest": list_windows(north=2),
        "Northeast": list_windows(north=2, east=3),
    }
    zones = []
    for name, openings in windows.items():
        zone = birches.Zone(
            f"{name} rooms",
            room_width_ft,
            room_length_ft,
            stories=MAIN_STORIES,
            foundation=basement,
            shared_wall_ft=room_width_ft + room_length_ft,
            openings=openings,
            **shared,
        )
        if name.endswith("west"):
            # ASSUMED: half of the ell's end touches each west stack on the first floor. Above the ell, that wall is
            # outdoors.
            above_ell_ft2 = ELL_WIDTH_FT / 2 * (zone.height_ft - CEILING_HEIGHT_FT)
            zone = dataclasses.replace(
                zone, shared_wall_ft=zone.shared_wall_ft + ELL_WIDTH_FT / 2, wall_above_neighbor_ft2=above_ell_ft2
            )
        if name.startswith("South") and step >= 3:
            # Half of the south wall is on each floor.
            floor_share = room_length_ft * zone.height_ft / zone.gross_wall_area_ft2 / 2
            south_wall = (
                birches.WallSection(birches.WallConstruction(WALL_FOAM_R, STUD_DEPTH_IN), floor_share),
                birches.WallSection(birches.WallConstruction(ROCKWOOL_R, STUD_DEPTH_IN), floor_share),
            )
            zone = dataclasses.replace(zone, wall_sections=south_wall)
        zones.append(zone)
    slab = birches.FoundationConstruction(birches.FoundationType.SLAB, 0.5, wall_r=SLAB_EDGE_R)
    door = birches.Opening(birches.OpeningType.DOOR, DOOR_WIDTH_FT, DOOR_HEIGHT_FT, side=birches.Side.SOUTH)
    # ASSUMED: the door is in the room next to the house, and the windows are in the room at the end.
    for name, share, shared_wall_ft, openings in (
        ("Ell, near room", ELL_NEAR_SHARE, 2 * ELL_WIDTH_FT, (door,)),
        ("Ell, far room", 1 - ELL_NEAR_SHARE, ELL_WIDTH_FT, list_windows(south=2, west=1)),
    ):
        width_ft, length_ft = sorted((ELL_WIDTH_FT, share * ELL_LENGTH_FT))
        zones.append(
            birches.Zone(
                name,
                width_ft,
                length_ft,
                stories=1,
                foundation=slab,
                shared_wall_ft=shared_wall_ft,
                openings=openings,
                **shared,
            )
        )
    # A blower door measures the whole house, so the estimate is that of the whole house too.
    floor_area_ft2 = sum(zone.floor_area_ft2 for zone in zones)
    air_changes = estimate_air_changes(
        YEAR_BUILT, floor_area_ft2, zones[0].height_ft, sum(zone.volume_ft3 for zone in zones)
    )
    return birches.Building(
        tuple(zones),
        year_built=YEAR_BUILT,
        air_changes_at_50_pa=round(air_changes, 1),
        sealed_leak_share=sealed_leak_share,
    )


def list_options() -> dict[str, tuple[float, birches.Building]]:
    """Lists what could be done to the house next.

    Returns:
        dict[str, tuple[float, birches.Building]]: The cost of the materials in dollars and the house afterwards, by
        the name of the work.
    """
    today = create_house()
    main_ft2 = MAIN_WIDTH_FT * MAIN_LENGTH_FT
    attic_ft2 = main_ft2 + ELL_WIDTH_FT * ELL_LENGTH_FT
    window_count = sum(item.count for zone in today.zones for item in zone.openings if item.kind.value == "window")
    names = {
        Insulation.MINERAL_WOOL_BATT: "mineral wool",
        Insulation.WOOD_FIBER_BATT: "wood fiber batts",
        Insulation.CELLULOSE_LOOSE: "cellulose",
        Insulation.WOOD_FIBER_LOOSE: "loose wood fiber",
    }
    options = {}
    for thickness_in in JOIST_BATTS_IN:
        cost = main_ft2 * thickness_in * PRICES_PER_FT2_IN[Insulation.MINERAL_WOOL_BATT]
        joist_r = compute_insulation_r(Insulation.MINERAL_WOOL_BATT, thickness_in)
        options[f'Basement ceiling, {thickness_in:g}" mineral wool'] = cost, create_house(joist_r=joist_r)
    for kind, name in names.items():
        thickness_in = ATTIC_BATT_IN if kind.value.endswith("batt") else ATTIC_LOOSE_IN
        cost = attic_ft2 * thickness_in * PRICES_PER_FT2_IN[kind]
        house = create_house(added_attic_r=compute_insulation_r(kind, thickness_in))
        options[f'Attic, {thickness_in:g}" more {name}'] = cost, house
    options["Attic floor sealed"] = SEALING_COST, create_house(sealed_leak_share=ATTIC_SEALED_LEAK_SHARE)
    for name, each in (("Storm windows", STORM_WINDOW_COST), ("Low-e storm windows", LOW_E_STORM_WINDOW_COST)):
        options[name] = window_count * each, create_house_with_windows(WINDOWS[name])
    return options


def create_house_with_windows(glazing: birches.WindowType) -> birches.Building:
    """Describes the house of today with other windows, and without the drafts that they stop.

    Args:
        glazing (birches.WindowType): Kind of all the windows.

    Returns:
        birches.Building: The house.
    """
    stopped_share = compute_sash_leak_share(create_house()) - compute_sash_leak_share(create_house(glazing=glazing))
    return create_house(glazing=glazing, sealed_leak_share=stopped_share)


def compare_windows() -> dict[str, tuple[float, float]]:
    """Computes what the windows and the door lose with each kind of window.

    Returns:
        dict[str, tuple[float, float]]: Heat lost at OUTDOOR_TEMP_F through the panes, the frames and the door, and
        heat lost with the air that leaks through the sashes, both in Btu/h, by the name of the windows.
    """
    openings, air_leakage = PARTS.index("openings"), PARTS.index("air_leakage")
    # A house whose sashes do not leak at all shows how much of the air leakage is theirs.
    tight = create_house(sealed_leak_share=compute_sash_leak_share(create_house()))
    tight_btu_per_h = compute_losses(tight).sum(axis=0)[air_leakage]
    losses = {}
    for name, glazing in WINDOWS.items():
        by_part = compute_losses(create_house_with_windows(glazing)).sum(axis=0)
        losses[name] = float(by_part[openings]), float(by_part[air_leakage] - tight_btu_per_h)
    return losses


def compute_losses(house: birches.Building) -> np.ndarray:
    """Computes the steady heat loss of every zone at OUTDOOR_TEMP_F.

    Args:
        house (birches.Building): The house.

    Returns:
        np.ndarray: Heat loss in Btu/h, with a row for each zone and a column for each of PARTS.
    """
    return np.array([compute_zone_loss(zone, house.compute_air_changes(zone), OUTDOOR_TEMP_F) for zone in house.zones])


def compute_yearly_cost(loss_btu_per_h: float) -> float:
    """Computes what a year of heating costs with the heat pumps.

    Args:
        loss_btu_per_h (float): Heat loss of the house at OUTDOOR_TEMP_F.

    Returns:
        float: Dollars for electricity.
    """
    load = loss_btu_per_h * (BALANCE_TEMP_F - OUTDOOR_TEMPS_F) / (ROOM_TEMP_F - OUTDOOR_TEMP_F)
    result = HEAT_PUMPS.run_at_load(load, outdoor_temp_f=OUTDOOR_TEMPS_F)
    return float(HOURS @ (result.power_kw + result.unmet_load_btu_per_h / BTU_PER_KWH) * ELECTRICITY_PRICE)


def renovate_old_house() -> dict[str, np.ndarray]:
    """Computes the heat loss of the house after each renovation.

    Returns:
        dict[str, np.ndarray]: Heat loss in Btu/h by the name of the step, with a row for each zone and a column for
        each of PARTS.
    """
    return {name: compute_losses(create_house(step)) for step, name in enumerate(STEPS)}


def compare_options() -> dict[str, tuple[float, float, float]]:
    """Computes what each of the next renovations would save.

    Returns:
        dict[str, tuple[float, float, float]]: Heat loss saved at OUTDOOR_TEMP_F in Btu/h, dollars saved a year and
        dollars for the materials, by the name of the work.
    """
    today = compute_losses(create_house()).sum()
    savings = {}
    for name, (cost, changed) in list_options().items():
        loss = compute_losses(changed).sum()
        savings[name] = today - loss, compute_yearly_cost(today) - compute_yearly_cost(loss), cost
    return savings


def main() -> None:
    """Prints the heat loss after each renovation by part, and that of today by room."""
    losses = renovate_old_house()
    print(f"Heat loss at {OUTDOOR_TEMP_F:.0f} F outdoors in Btu/h, and the cost of a year with heat pumps.")
    print(f"{'':<26}" + "".join(f"{part.replace('_', ' '):>12}" for part in (*PARTS, "total")) + f"{'a year':>9}")
    for name, by_zone in losses.items():
        by_part = by_zone.sum(axis=0)
        cost = compute_yearly_cost(by_part.sum())
        print(
            f"{name:<26}" + "".join(f"{loss:12,.0f}" for loss in (*by_part.round(-2), by_part.sum().round(-2))), end=""
        )
        print(f"  ${round(cost, -1):6,.0f}")
    today = losses[STEPS[-1]]
    house = create_house()
    print()
    heat_mmbtu = (
        today.sum() * (BALANCE_TEMP_F - OUTDOOR_TEMPS_F) @ HOURS / (ROOM_TEMP_F - OUTDOOR_TEMP_F) / BTU_PER_MMBTU
    )
    print(f"Today the house needs {heat_mmbtu:.0f} million Btu of heat a year. By room, both floors together:")
    for zone, loss in zip(house.zones, today.sum(axis=1), strict=True):
        print(f"{zone.name:<26}{loss.round(-2):8,.0f} Btu/h{loss / zone.floor_area_ft2:6.1f} per ft2")

    print()
    print("What the windows and the door lose, in Btu/h:")
    print(f"{'':<22}{'through them':>14}{'sash drafts':>13}{'total':>8}")
    for name, (glass, drafts) in compare_windows().items():
        print(f"{name:<22}{round(glass, -2):14,.0f}{round(drafts, -2):13,.0f}{round(glass + drafts, -2):8,.0f}")
    print()
    print(f"{'What could be done next':<36}{'Btu/h less':>11}{'saved a year':>14}{'materials':>11}{'years to pay':>14}")
    for name, (saved_btu_per_h, saved, cost) in compare_options().items():
        print(f"{name:<36}{round(saved_btu_per_h, -2):11,.0f}{f'${round(saved, -1):,.0f}':>14}", end="")
        print(f"{f'${round(cost, -1):,.0f}':>11}{cost / saved:14.0f}")


if __name__ == "__main__":
    main()
