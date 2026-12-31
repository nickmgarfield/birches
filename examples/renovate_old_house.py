"""Shows what each renovation of an old Maine house saves, and where the house still loses its heat.

Usage: python examples/renovate_old_house.py

It needs `pip install "birches[house]"`, because the house simulator works out the heat loss. To describe another
house, change the numbers in capital letters and the rooms in create_house().

The house is invented, but it is like many in Maine: built around 1930 without insulation and improved a piece at a
time. Cellulose was blown into the walls and the attic. Later the south wall was opened and filled with spray foam on
the first floor and with rockwool on the second, and the crawlspace was sprayed with foam. The main house has four
rooms on each floor, and a one-story ell at the back has two.

Each stack of rooms is a zone of its own, so the table at the end says which rooms lose the most. Heat loss does not
depend on where the heaters are. For the record: a ductless heat pump hangs in the middle of the south wall of the
southwest room downstairs, a second in the upstairs hallway, and a third in the middle of the ell. A wood stove stands
in the southeast room downstairs, which is open to the southwest room.

The air leakage is that of an average house of this age, and stays the same through every step. Cellulose and foam do
close leaks, but only a blower door test says by how much.
"""

import dataclasses

import numpy as np

import birches
from birches import HeatPumpSystemType
from birches.common.units import BTU_PER_KWH, BTU_PER_MMBTU
from birches.house import compute_zone_loss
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

# Studs of old houses are a full 4 inches deep.
STUD_DEPTH_IN = 4.0
# ASSUMED: resistance of each insulation in ft2 F h/Btu, from typical values per inch. Cellulose blown into a wall has
# about 3.5 per inch. In the attic it has settled and fills the 6 inches between the joists, at about 3.2 per inch.
# Rockwool is a batt of 3.5 inches. The foam in the wall is taken as 3 inches of the closed-cell kind at 6.5 per inch,
# and that in the crawlspace as 2 inches.
WALL_CELLULOSE_R = 14
ATTIC_CELLULOSE_R = 19
ROCKWOOL_R = 15
WALL_FOAM_R = 19.5
CRAWLSPACE_FOAM_R = 13
# ASSUMED: the crawlspace is 2 ft deep, and the floor is 1.5 ft above the ground. The ell stands on a slab with R-5
# around its edge.
CRAWLSPACE_DEPTH_FT, FLOOR_HEIGHT_FT = 2.0, 1.5
SLAB_EDGE_R = 5

# The renovations in the order they were made. Each step keeps those before it.
STEPS = ("As built", "Cellulose in the walls", "Cellulose in the attic", "South wall redone", "Foam in the crawlspace")

OUTDOOR_TEMP_F, ROOM_TEMP_F = 5.0, 68.0

# Hours of a year in each 5 F of outdoor temperature, by the middle of the step. Counted at the airport of Augusta,
# Maine, from July 2024 to June 2025, as in examples/compare_heaters.py.
OUTDOOR_TEMPS_F = np.arange(-7.5, 60, 5)
HOURS = np.array([1, 21, 26, 89, 240, 452, 543, 413, 642, 773, 644, 507, 788, 752])
# ASSUMED: sun, people and appliances heat the house in warmer weather than this.
BALANCE_TEMP_F = 60
# Dollars per kWh, the average for homes in Maine from January to October 2026 (https://www.eia.gov/electricity/monthly/).
ELECTRICITY_PRICE = 0.303
# ASSUMED: three ductless heat pumps of this size. Electric baseboards make up for what they cannot deliver.
HEAT_PUMPS = birches.HeaterGroup(
    birches.InstalledHeatPump.from_system_type(birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE), 3
)


def create_house(step: int = len(STEPS) - 1) -> birches.Building:
    """Describes the house after one of the renovations.

    Args:
        step (int): Index of the last renovation made, in STEPS. The default is the house of today.

    Returns:
        birches.Building: The house, with a zone for each stack of rooms of the main house and for each room of the ell.
    """
    walls = birches.WallConstruction(WALL_CELLULOSE_R if step >= 1 else 0, STUD_DEPTH_IN)
    shared = {
        "ceiling_height_ft": CEILING_HEIGHT_FT,
        "walls": walls,
        "attic": birches.AtticConstruction(ATTIC_CELLULOSE_R if step >= 2 else 0),
        "glazing": birches.WindowType.DOUBLE,
        "unlisted_windows": birches.UnlistedWindows(wall_share=1.0, window_share=WINDOW_SHARE),
    }
    crawlspace = birches.FoundationConstruction(
        birches.FoundationType.SEALED_CRAWLSPACE,
        FLOOR_HEIGHT_FT,
        CRAWLSPACE_DEPTH_FT,
        wall_r=CRAWLSPACE_FOAM_R if step >= 4 else 0,
        floor_insulation_r=0,
    )
    # Each stack of rooms has one wall on a long side of the house and one on a short side, and touches two others.
    room_width_ft, room_length_ft = MAIN_WIDTH_FT / 2, MAIN_LENGTH_FT / 2
    # The south wall is this share of a south stack's outdoor walls, half of it on each floor.
    south_share = room_length_ft / (room_width_ft + room_length_ft)
    south_wall = (
        birches.WallSection(birches.WallConstruction(WALL_FOAM_R, STUD_DEPTH_IN), south_share / 2),
        birches.WallSection(birches.WallConstruction(ROCKWOOL_R, STUD_DEPTH_IN), south_share / 2),
    )
    zones = []
    for name in ("Southwest", "Southeast", "Northwest", "Northeast"):
        zone = birches.Zone(
            f"{name} rooms",
            room_width_ft,
            room_length_ft,
            stories=MAIN_STORIES,
            foundation=crawlspace,
            shared_wall_ft=room_width_ft + room_length_ft,
            wall_sections=south_wall if name.startswith("South") and step >= 3 else (),
            **shared,
        )
        if name.startswith("North"):
            # Half of the ell's end touches each north stack on the first floor. Above the ell, that wall is outdoors.
            above_ell_ft2 = ELL_WIDTH_FT / 2 * (zone.height_ft - CEILING_HEIGHT_FT)
            zone = dataclasses.replace(
                zone, shared_wall_ft=zone.shared_wall_ft + ELL_WIDTH_FT / 2, wall_above_neighbor_ft2=above_ell_ft2
            )
        zones.append(zone)
    slab = birches.FoundationConstruction(birches.FoundationType.SLAB, 0.5, wall_r=SLAB_EDGE_R)
    for name, share, shared_wall_ft in (
        ("Ell, near room", ELL_NEAR_SHARE, 2 * ELL_WIDTH_FT),
        ("Ell, far room", 1 - ELL_NEAR_SHARE, ELL_WIDTH_FT),
    ):
        width_ft, length_ft = sorted((ELL_WIDTH_FT, share * ELL_LENGTH_FT))
        zones.append(
            birches.Zone(name, width_ft, length_ft, stories=1, foundation=slab, shared_wall_ft=shared_wall_ft, **shared)
        )
    # A blower door measures the whole house, so the estimate is that of the whole house too.
    floor_area_ft2 = sum(zone.floor_area_ft2 for zone in zones)
    air_changes = estimate_air_changes(
        YEAR_BUILT, floor_area_ft2, zones[0].height_ft, sum(zone.volume_ft3 for zone in zones)
    )
    return birches.Building(tuple(zones), year_built=YEAR_BUILT, air_changes_at_50_pa=round(air_changes, 1))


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


def main() -> None:
    """Prints the heat loss after each renovation by part, and that of today by room."""
    losses = renovate_old_house()
    print(f"Heat loss at {OUTDOOR_TEMP_F:.0f} F outdoors in Btu/h, and the cost of a year with heat pumps.")
    print(f"{'':<24}" + "".join(f"{part.replace('_', ' '):>12}" for part in (*PARTS, "total")) + f"{'a year':>9}")
    for name, by_zone in losses.items():
        by_part = by_zone.sum(axis=0)
        cost = compute_yearly_cost(by_part.sum())
        print(
            f"{name:<24}" + "".join(f"{loss:12,.0f}" for loss in (*by_part.round(-2), by_part.sum().round(-2))), end=""
        )
        print(f"  ${round(cost, -1):6,.0f}")
    print()
    today = losses[STEPS[-1]]
    house = create_house()
    heat_mmbtu = (
        today.sum() * (BALANCE_TEMP_F - OUTDOOR_TEMPS_F) @ HOURS / (ROOM_TEMP_F - OUTDOOR_TEMP_F) / BTU_PER_MMBTU
    )
    print(f"Today the house needs {heat_mmbtu:.0f} million Btu of heat a year. By room, both floors together:")
    for zone, loss in zip(house.zones, today.sum(axis=1), strict=True):
        print(f"{zone.name:<24}{loss.round(-2):8,.0f} Btu/h{loss / zone.floor_area_ft2:6.1f} per ft2")


if __name__ == "__main__":
    main()
