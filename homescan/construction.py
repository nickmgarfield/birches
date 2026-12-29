"""Estimates the construction and heat loss of a house from its shape, its age and homes like it.

Insulation cannot be seen from the air. The estimate therefore comes from a statistical sample of homes in the same
state and of the same age, and is a set of odds. If the heat loss of the house is known from its meter, homes that do
not fit it lose weight, which sharpens the odds.
"""

import dataclasses
import re
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.building import (
    AtticConstruction,
    Building,
    FoundationConstruction,
    FoundationType,
    Opening,
    OpeningType,
    UnlistedWindows,
    WallConstruction,
    WindowType,
    Zone,
)
from birches.house import compute_buildings_ua
from homescan import details, shape

_VINTAGES = (
    (2010, "2010s"), (2000, "2000s"), (1990, "1990s"), (1980, "1980s"), (1970, "1970s"), (1960, "1960s"),
    (1950, "1950s"), (1940, "1940s"), (0, "<1940"),
)  # fmt: skip

# The sample treats nearly all wood walls from before 1960 as empty, although many have been filled since. This share
# is an ASSUMPTION, not a measurement.
_FILLED_LATER_SHARE = 0.5
_FILLED_LATER_R = 13
_LAST_EMPTY_WALL_YEAR = 1960

# Typical error of the heat-loss model on whole houses, plus that of a heat loss derived from a meter.
_MODEL_ERROR = 0.15
_SAMPLE_COUNT = 240
_CEILING_HEIGHT_FT = 7.75
_ASSUMED_DOOR = Opening(OpeningType.DOOR, width_ft=3.0, height_ft=6.67)

_FOUNDATIONS = {
    "Unheated Basement": FoundationType.UNHEATED_BASEMENT,
    "Heated Basement": FoundationType.HEATED_BASEMENT,
    "Vented Crawlspace": FoundationType.VENTED_CRAWLSPACE,
    "Unvented Crawlspace": FoundationType.SEALED_CRAWLSPACE,
    "Slab": FoundationType.SLAB,
}
_BASEMENT_DEPTH_FT = 5.5
_FOUNDATION_DEPTH_FT = {
    FoundationType.SLAB: 0.0,
    FoundationType.VENTED_CRAWLSPACE: 2.0,
    FoundationType.SEALED_CRAWLSPACE: 2.0,
}
_WINDOW_NAMES = {
    WindowType.SINGLE: "Single pane",
    WindowType.SINGLE_WITH_STORM: "Single pane with storm",
    WindowType.SINGLE_WITH_LOW_E_STORM: "Single pane with low-E storm",
    WindowType.DOUBLE: "Double pane",
    WindowType.DOUBLE_LOW_E: "Double pane, low-E",
}
_TRIPLE_PANE_U_VALUE = 0.25


def _parse_r(text: str) -> float:
    match = re.search(r"R-(\d+)", str(text))
    return float(match.group(1)) if match else 0.0


def parse_window(description: str) -> WindowType | float:
    """Simplifies a description of windows from the sample to a kind of window, or a U-value for triple panes.

    Args:
        description (str): Text from the sample.

    Returns:
        WindowType | float: The kind of window, or the U-value.
    """
    has_storm, is_low_e = "Storm" in description, "Low-E" in description
    if description.startswith("Triple"):
        return _TRIPLE_PANE_U_VALUE
    if description.startswith("Double"):
        return WindowType.DOUBLE_LOW_E if is_low_e else WindowType.DOUBLE
    return WindowType.SINGLE_WITH_STORM if has_storm else WindowType.SINGLE


def choose_similar_homes(homes: pd.DataFrame, year_built: int | None) -> tuple[pd.DataFrame, str]:
    """Selects occupied detached homes of the same age.

    Args:
        homes (pd.DataFrame): Homes of the state, from sources.load_state_homes.
        year_built (int | None): Year of construction. None selects homes of any age.

    Returns:
        tuple[pd.DataFrame, str]: The homes, and words that describe their age.
    """
    similar = homes[
        (homes["in.geometry_building_type_recs"] == "Single-Family Detached")
        & (homes["in.vacancy_status"] == "Occupied")
    ]
    label = "of any age"
    if year_built is not None:
        vintage = next(name for start, name in _VINTAGES if year_built >= start)
        same_age = similar[similar["in.vintage"] == vintage]
        if len(same_age) >= 30:
            similar = same_age
            label = "from before 1940" if vintage == "<1940" else f"from the {vintage}"
    return similar, label


def compute_gas_share(homes: pd.DataFrame) -> float:
    """Computes the share of detached homes that heat with natural gas.

    Args:
        homes (pd.DataFrame): Homes of the state, from sources.load_state_homes.

    Returns:
        float: Share from 0 to 1.
    """
    detached, _ = choose_similar_homes(homes, None)
    return float((detached["in.heating_fuel"] == "Natural Gas").mean())


class Guess(NamedTuple):
    """One possible construction of a house.

    Attributes:
        zone: Construction of every zone, without its size. The depth of its foundation is left open.
        air_changes_at_50_pa: Air leakage.
    """

    zone: Zone
    air_changes_at_50_pa: float


def draw_constructions(similar: pd.DataFrame, rng: np.random.Generator) -> list[Guess]:
    """Draws possible constructions of the house.

    The sample's shares of brick and concrete block are not realistic for every state, so walls are drawn from its
    wood-frame homes alone. The other features of each draw come together from one home.

    Args:
        similar (pd.DataFrame): Homes to draw from.
        rng (np.random.Generator): Source of random numbers.

    Returns:
        list[Guess]: The constructions, all equally likely.
    """
    draws = similar.iloc[rng.integers(len(similar), size=_SAMPLE_COUNT)].reset_index(drop=True)
    framed = similar[similar["in.geometry_wall_type"] == "Wood Frame"]
    if len(framed) < 5:
        framed = similar
    walls = framed.iloc[rng.integers(len(framed), size=_SAMPLE_COUNT)].reset_index(drop=True)
    wall_r = walls["in.insulation_wall"].map(_parse_r)
    is_old = ~walls["in.vintage"].isin([name for start, name in _VINTAGES if start >= _LAST_EMPTY_WALL_YEAR])
    is_filled = (wall_r == 0) & is_old & (rng.random(_SAMPLE_COUNT) < _FILLED_LATER_SHARE)
    wall_r = wall_r.where(~is_filled, _FILLED_LATER_R)
    ceiling_r = draws["in.insulation_ceiling"].map(_parse_r)
    roof_r = draws["in.insulation_roof"].map(_parse_r)
    # One number per side of the house, such as "F12 B12 L12 R12", in percent of the wall.
    window_share = draws["in.window_areas"].map(
        lambda text: np.mean([float(v) for v in re.findall(r"\d+", text)]) / 100
    )
    return [
        Guess(
            Zone(
                name="guess",
                walls=WallConstruction(cavity_r=cavity_r, stud_depth_in=_guess_stud_depth(cavity_r)),
                attic=AtticConstruction(insulation_r=attic_r),
                foundation=FoundationConstruction(
                    kind=_FOUNDATIONS.get(home["in.geometry_foundation_type"], FoundationType.UNHEATED_BASEMENT),
                    wall_r=_parse_r(home["in.insulation_foundation_wall"]),
                    floor_insulation_r=_parse_r(home["in.insulation_floor"]),
                ),
                glazing=parse_window(home["in.windows"]),
                unlisted_windows=UnlistedWindows(window_share=share),
            ),
            air_changes_at_50_pa=float(re.search(r"[\d.]+", home["in.infiltration"]).group()),
        )
        for home, cavity_r, attic_r, share in zip(
            draws.to_dict("records"), wall_r, np.maximum(ceiling_r, roof_r), window_share, strict=True
        )
    ]


def _guess_stud_depth(cavity_r: float) -> float:
    return 5.5 if cavity_r >= 17 else 3.5


def describe_building(sections: list[shape.Section], known: Building | None = None) -> Building:
    """Combines the measured shape of a house with what its owner knows about it.

    Sizes come from the shape. Everything else that is unknown stays None, except stories, room height, height of the
    first floor and a door, which are assumed.

    Args:
        sections (list[shape.Section]): The measured parts of the house.
        known (Building | None): What the owner knows. None means nothing.

    Returns:
        Building: The building, in which some attributes may be unknown.

    Raises:
        ValueError: The owner describes another number of parts than were measured.
    """
    known = known or Building(zones=())
    if known.zones and len(known.zones) != len(sections):
        raise ValueError(f"This house has {len(sections)} parts, but {len(known.zones)} were described.")
    names = ["Main house"] + [f"Part {index + 1}" for index in range(1, len(sections))]
    zones = []
    for section, zone in zip(sections, known.zones or [Zone(name) for name in names], strict=True):
        west, south, east, north = section.wall_box.bounds
        floor_height_ft = zone.foundation.floor_height_ft
        zones.append(
            dataclasses.replace(
                zone,
                width_ft=min(east - west, north - south),
                length_ft=max(east - west, north - south),
                stories=section.stories if zone.stories is None else zone.stories,
                ceiling_height_ft=_CEILING_HEIGHT_FT if zone.ceiling_height_ft is None else zone.ceiling_height_ft,
                foundation=dataclasses.replace(
                    zone.foundation,
                    floor_height_ft=shape.FLOOR_ABOVE_GROUND_FT if floor_height_ft is None else floor_height_ft,
                ),
            )
        )
    heights = [zone.height_ft for zone in zones]
    for index, walls in enumerate(shape.compute_walls(sections)):
        shared_ft = min(sum(length for length, _ in walls["shared"]), 0.75 * walls["perimeter_ft"])
        # Where a neighbor is lower, the wall above it is exposed.
        above_ft2 = sum(length * max(heights[index] - heights[other], 0) for length, other in walls["shared"])
        unseen_share = details.compute_unseen_share(sections, zones, index)
        has_door = any(item.kind is OpeningType.DOOR for item in zones[index].openings)
        # A door on an unseen wall is likely unless another one is known.
        assumed = () if has_door or unseen_share < 0.01 else (_ASSUMED_DOOR,)
        zones[index] = dataclasses.replace(
            zones[index],
            shared_wall_ft=shared_ft,
            wall_above_neighbor_ft2=above_ft2,
            unlisted_windows=dataclasses.replace(zones[index].unlisted_windows, wall_share=unseen_share),
            openings=zones[index].openings + assumed,
        )
    return dataclasses.replace(known, zones=tuple(zones))


def fill_with_guess(building: Building, guess: Guess) -> Building:
    """Completes a building with one possible construction. What is known stays.

    Args:
        building (Building): The building.
        guess (Guess): The possible construction.

    Returns:
        Building: A copy without gaps.
    """

    def adapt(zone: Zone) -> Zone:
        """Creates a guess that does not contradict what is known about the zone."""
        kind = zone.foundation.kind or guess.zone.foundation.kind
        depth_ft = _FOUNDATION_DEPTH_FT.get(kind, _BASEMENT_DEPTH_FT)
        # Insulation goes on the walls of a crawlspace or under the floor, but hardly ever in both places.
        foundation = guess.zone.foundation
        if zone.foundation.wall_r:
            foundation = dataclasses.replace(foundation, floor_insulation_r=0.0)
        elif zone.foundation.floor_insulation_r:
            foundation = dataclasses.replace(foundation, wall_r=0.0)
        cavity_r = guess.zone.walls.cavity_r if zone.walls.cavity_r is None else zone.walls.cavity_r
        return dataclasses.replace(
            guess.zone,
            name=zone.name,
            walls=dataclasses.replace(guess.zone.walls, stud_depth_in=_guess_stud_depth(cavity_r)),
            foundation=dataclasses.replace(foundation, depth_ft=depth_ft),
        )

    zones = tuple(adapt(zone) for zone in building.zones)
    return building.fill_unknowns(Building(zones, air_changes_at_50_pa=guess.air_changes_at_50_pa))


def _compute_quantile(values: np.ndarray, weights: np.ndarray, share: float) -> float:
    order = np.argsort(values)
    return float(np.interp(share, np.cumsum(weights[order]) - weights[order] / 2, values[order]))


def _compute_odds(labels: list[str], weights: np.ndarray) -> list[dict]:
    odds = pd.Series(weights).groupby(np.array(labels)).sum().sort_values(ascending=False)
    return [{"label": str(label), "share": float(share)} for label, share in odds.items() if share >= 0.02]


def _describe_wall(walls: WallConstruction) -> str:
    foam = f", R-{walls.foam_board_r:.0f} foam board" if walls.foam_board_r else ""
    if walls.cavity_r == 0:
        return f"Empty 2x4 wall{foam}"
    return f"2x{'6' if walls.stud_depth_in > 4.5 else '4'} wall, R-{walls.cavity_r:.0f}{foam}"


def _describe_attic(attic: AtticConstruction) -> str:
    for limit, label in ((5, "Little or none"), (16, "R-7 to R-13"), (25, "R-19"), (45, "R-30 to R-38")):
        if attic.insulation_r < limit:
            return label
    return "R-49 or more"


def _describe_glazing(glazing: WindowType | float) -> str:
    if isinstance(glazing, WindowType):
        return _WINDOW_NAMES[glazing]
    return "Triple pane" if glazing == _TRIPLE_PANE_U_VALUE else f"U-value {glazing:.2f}"


def _describe_foundation(foundation: FoundationConstruction) -> str:
    name = foundation.kind.value.replace("_", " ").capitalize()
    if foundation.kind is FoundationType.SLAB:
        return name
    parts = ((foundation.wall_r, "walls"), (foundation.floor_insulation_r, "under the floor"))
    insulation = " and ".join(f"R-{r_value:.0f} {place}" for r_value, place in parts if r_value)
    return f"{name}, {insulation or 'not insulated'}"


def _describe_leakage(ach50: float) -> str:
    for limit, label in ((5.5, "Tight, up to 5"), (10.5, "Average, 6 to 10"), (20.5, "Leaky, 11 to 20")):
        if ach50 < limit:
            return label
    return "Very leaky, over 20"


def _count_windows(zone: Zone, window_share: float) -> int:
    """Counts the known windows, and the typical ones that give the assumed window area of the other walls."""
    known = sum(item.count for item in zone.openings if item.kind is OpeningType.WINDOW)
    return known + round(
        window_share * zone.unlisted_windows.wall_share * zone.gross_wall_area_ft2 / details.WINDOW_AREA_FT2
    )


def _summarize_construction(building: Building, completed: list[Building], weights: np.ndarray) -> dict:
    """Describes the construction of the main house by topic: what is known, or else the odds."""
    main = building.zones[0]
    topics = (
        ("Walls", main.walls.cavity_r, lambda house: _describe_wall(house.zones[0].walls)),
        ("Attic insulation", main.attic.insulation_r, lambda house: _describe_attic(house.zones[0].attic)),
        ("Windows", main.glazing, lambda house: _describe_glazing(house.zones[0].glazing)),
        ("Air leaks (changes per hour at 50 Pa)", building.air_changes_at_50_pa,
         lambda house: _describe_leakage(house.air_changes_at_50_pa)),
        ("Below the floor", main.foundation.kind, lambda house: _describe_foundation(house.zones[0].foundation)),
    )  # fmt: skip
    return {
        topic: {"known": known is not None, "odds": _compute_odds([describe(house) for house in completed], weights)}
        for topic, known, describe in topics
    }


class Estimate(NamedTuple):
    """What is likely about a house.

    Attributes:
        summary: Heat loss, its parts and the odds of each kind of construction, for the web page.
        examples: Complete versions of the house with a low, middle and high heat loss.
    """

    summary: dict
    examples: dict[str, Building]


def estimate(building: Building, homes: pd.DataFrame, metered_loss: float | None = None) -> Estimate:
    """Estimates the heat loss of a house and the odds of each kind of construction.

    Args:
        building (Building): The house, from describe_building. Unknown construction is taken from similar homes.
        homes (pd.DataFrame): Sample of homes in the state.
        metered_loss (float | None): Heat loss in Btu/h per F derived from the energy use of the house, or None if
            unknown.

    Returns:
        Estimate: The summary for the page, and examples with a low, middle and high heat loss.
    """
    similar, label = choose_similar_homes(homes, building.year_built)
    guesses = draw_constructions(similar, np.random.default_rng(0))
    completed = [fill_with_guess(building, guess) for guess in guesses]
    losses = compute_buildings_ua(completed)
    totals = losses.sum(axis=(1, 2))

    prior = np.full(len(completed), 1 / len(completed))
    weights, agreeing = prior, None
    if metered_loss:
        misfit = np.log(totals / metered_loss) / _MODEL_ERROR
        likelihood = np.exp(-(misfit**2) / 2)
        agreeing = float(np.mean(np.abs(misfit) < 2))
        if agreeing >= 0.02:
            weights = likelihood / likelihood.sum()
    parts = np.einsum("i,ijk->jk", weights, losses)
    window_shares = weights @ np.array(
        [[zone.unlisted_windows.window_share for zone in house.zones] for house in completed]
    )
    topics = ("Walls", "Attic", "Windows and doors", "Foundation", "Air leaks")
    quantiles = {name: _compute_quantile(totals, weights, share) for name, share in _RANGE.items()}
    # The versions of the house that the meter rules out are no examples of it.
    distance = {
        name: np.where(weights >= weights.mean() / 10, abs(totals - value), np.inf) for name, value in quantiles.items()
    }
    examples = {name: completed[int(np.argmin(values))] for name, values in distance.items()}
    summary = {
        "similar_homes": label,
        "similar_count": len(similar),
        "before_meter": {q: _compute_quantile(totals, prior, share) for q, share in _RANGE.items()},
        "heat_loss": quantiles,
        "metered_loss": metered_loss,
        "uses_meter": weights is not prior,
        "agreeing_share": agreeing,
        "parts": dict(zip(topics, parts.sum(axis=0).tolist(), strict=True)),
        "section_shares": (parts.sum(axis=1) / parts.sum()).tolist(),
        "windows": [_count_windows(zone, share) for zone, share in zip(building.zones, window_shares, strict=True)],
        "histogram": _compute_histogram(totals, prior, weights),
        "construction": _summarize_construction(building, completed, weights),
    }
    return Estimate(summary, examples)


_RANGE = {"low": 0.1, "middle": 0.5, "high": 0.9}


def _compute_histogram(totals, prior, weights) -> dict:
    edges = np.linspace(0, np.quantile(totals, 0.98) * 1.02, 25)
    return {
        "edges": edges.tolist(),
        "before": np.histogram(totals, edges, weights=prior)[0].tolist(),
        "after": np.histogram(totals, edges, weights=weights)[0].tolist(),
    }
