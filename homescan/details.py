"""Finds porches, decks and chimneys in the laser scan, and places windows.

Porches, decks and chimneys are measured. They are drawn but do not change the heat loss. Windows cannot be seen from
above. They are measured on photos or entered by the user, and assumed on the other walls. Only their area matters for
the heat loss.
"""

import dataclasses

import numpy as np
import pandas as pd
import shapely

from birches.building import OpeningType, Side, Zone
from homescan import shape

# A common double-hung window, 30 by 60 in.
WINDOW_WIDTH_FT = 2.5
WINDOW_HEIGHT_FT = 5.0
WINDOW_AREA_FT2 = WINDOW_WIDTH_FT * WINDOW_HEIGHT_FT
_WINDOW_SPACING_FT = 4.0
_SILL_HEIGHT_FT = 2.3

_GROUND = 2
_MAX_DEPTH_FT = 14.0
_MIN_DEPTH_FT = 3.0
_MIN_LENGTH_FT = 6.0
_MAX_GAP_FT = 5.0
_MIN_POINTS = 10
_TOLERANCE_FT = 0.35
_SLOPES = np.arange(0.0, 0.55, 0.05)
# Bushes and cars are uneven, so most points near a deck or porch roof must lie on one plane.
_MIN_FLAT_SHARE = 0.65
_MIN_DENSITY_SHARE = 0.4
_DECK_HEIGHTS_FT = (1.2, 6.0)
_PORCH_HEIGHTS_FT = (7.5, 16.0)

# The geometry and the web page use the names of the sides.
_SIDES = tuple(side.value for side in Side)
_COMPASS = ("east", "northeast", "north", "northwest", "west", "southwest", "south", "southeast")


@dataclasses.dataclass
class Platform:
    """A deck, or the roof of a porch, that stands against a wall. Lengths are in feet.

    Attributes:
        kind: "deck" or "porch".
        west, south, east, north: Edges along the axes of the house.
        side: Side of the house it stands on.
        wall_height: Height of its surface at the wall.
        slope: Drop per foot away from the wall.
        point_count: Number of laser points on it.
    """

    kind: str
    west: float
    south: float
    east: float
    north: float
    side: str
    wall_height: float
    slope: float
    point_count: int

    @property
    def box(self):
        """Outline seen from above."""
        return shapely.box(self.west, self.south, self.east, self.north)


def _split_runs(values: np.ndarray, gap: float) -> list[tuple[float, float]]:
    """Splits positions into runs without large gaps."""
    ordered = np.sort(values)
    breaks = np.flatnonzero(np.diff(ordered) > gap)
    starts, ends = np.r_[0, breaks + 1], np.r_[breaks, len(ordered) - 1]
    return [(float(ordered[i]), float(ordered[j])) for i, j in zip(starts, ends, strict=True)]


def _find_on_side(kind, heights, distance, along, height) -> list[tuple]:
    """Finds planes that start near a wall. Returns (start, end, depth, height at the wall, slope, count) of each."""
    found = []
    is_free = np.ones(len(height), dtype=bool)
    for _ in range(2):
        best = None
        for slope in _SLOPES if kind == "porch" else (0.0,):
            level = height + slope * distance
            candidates = np.flatnonzero(is_free & (level > heights[0]) & (level < heights[1]))
            for middle in np.unique(np.round(level[candidates], 1)):
                on_plane = candidates[np.abs(level[candidates] - middle) < _TOLERANCE_FT]
                if len(on_plane) < _MIN_POINTS:
                    continue
                for start, end in _split_runs(along[on_plane], _MAX_GAP_FT):
                    run = on_plane[(along[on_plane] >= start) & (along[on_plane] <= end)]
                    # A slope has to earn its place, because a flat plane is simpler.
                    score = len(run) * (1 if slope == 0 else 0.95)
                    if len(run) >= _MIN_POINTS and (best is None or score > best[0]):
                        best = score, slope, float(np.median(level[run])), run
        if best is None:
            break
        _, slope, wall_height, run = best
        is_free[run] = False
        start, end = np.quantile(along[run], (0.02, 0.98)) + (-0.5, 0.5)
        depth = float(np.quantile(distance[run], 0.97)) + 0.3
        near = (along >= start) & (along <= end) & (distance <= depth)
        near &= np.abs(height + slope * distance - wall_height) < 2
        if (
            end - start >= _MIN_LENGTH_FT
            and depth >= _MIN_DEPTH_FT
            and np.quantile(distance[run], 0.1) < 4
            and len(run) >= _MIN_FLAT_SHARE * near.sum()
        ):
            found.append((float(start), float(end), depth, wall_height, float(slope), len(run)))
    return found


def _compute_roof_height(sections: list[shape.Section], points: pd.DataFrame) -> np.ndarray:
    """Computes the height of the highest roof at each point, or minus infinity beside the house."""
    height = np.full(len(points), -np.inf)
    for section in sections:
        inside = points["x"].between(section.west, section.east) & points["y"].between(section.south, section.north)
        height = np.where(inside, np.maximum(height, section.compute_height(points["x"], points["y"])), height)
    return height


def find_platforms(sections: list[shape.Section], points: pd.DataFrame) -> list[Platform]:
    """Finds the decks and porch roofs along the walls of a house.

    Args:
        sections (list[shape.Section]): Shape of the house.
        points (pd.DataFrame): Laser points, with their height above the ground.

    Returns:
        list[Platform]: The decks and porch roofs.
    """
    house = shapely.union_all([section.wall_box for section in sections])
    shapely.prepare(house)
    is_outside = ~shapely.contains_xy(house, points["x"], points["y"]) & (points["kind"] != _GROUND).to_numpy()
    # The laser also reaches porches and decks below the eaves, but the eaves themselves are not of interest.
    is_outside &= ~(np.abs(points["height"] - _compute_roof_height(sections, points)) < 1).to_numpy()
    outside = points[is_outside]
    roof_area = sum(section.area for section in sections)
    on_house = sum(
        (points["x"].between(s.west, s.east) & points["y"].between(s.south, s.north)).sum() for s in sections
    )
    density = on_house / roof_area

    found = []
    for section in sections:
        walls = dict(zip(_SIDES, section.wall_box.bounds, strict=True))
        for side in _SIDES:
            is_x, sign = side in ("west", "east"), 1 if side in ("east", "north") else -1
            distance = sign * (outside["x" if is_x else "y"].to_numpy() - walls[side])
            along = outside["y" if is_x else "x"].to_numpy()
            low, high = (walls["south"], walls["north"]) if is_x else (walls["west"], walls["east"])
            near = (distance > 0) & (distance < _MAX_DEPTH_FT) & (along > low - 2) & (along < high + 2)
            for kind, heights in (("deck", _DECK_HEIGHTS_FT), ("porch", _PORCH_HEIGHTS_FT)):
                # A porch roof lies below the eaves of its wall.
                limits = heights if kind == "deck" else (heights[0], min(heights[1], section.wall_height - 2))
                for start, end, depth, height, slope, count in _find_on_side(
                    kind, limits, distance[near], along[near], outside["height"].to_numpy()[near]
                ):
                    start, end = max(start, low), min(end, high)
                    edges = sorted((walls[side], walls[side] + sign * depth))
                    west, east, south, north = (*edges, start, end) if is_x else (start, end, *edges)
                    platform = Platform(kind, west, south, east, north, side, height, slope, count)
                    # Too few points for its size means that it is only part of a bush or a slope.
                    is_dense = count > _MIN_DENSITY_SHARE * density * platform.box.area
                    if is_dense and platform.box.intersection(house).area < 0.2 * platform.box.area:
                        found.append(platform)

    # Two walls that meet in a corner can both claim the same deck.
    kept = []
    for platform in sorted(found, key=lambda item: -item.point_count):
        if all(platform.box.intersection(other.box).area < 0.3 * platform.box.area for other in kept):
            kept.append(platform)
    return kept


def find_chimneys(sections: list[shape.Section], points: pd.DataFrame) -> list[dict]:
    """Finds small, isolated groups of laser points above a roof.

    A chimney under a tree cannot be told from its branches and is missed.

    Args:
        sections (list[shape.Section]): Shape of the house.
        points (pd.DataFrame): Laser points, with their height above the ground.

    Returns:
        list[dict]: Place, height and number of points of each chimney.
    """
    found = []
    for section in sections:
        above = points[
            points["x"].between(section.west + 1, section.east - 1)
            & points["y"].between(section.south + 1, section.north - 1)
        ]
        # Where a low section reaches below the eaves of a high one, the higher roof counts.
        rise = (above["height"] - _compute_roof_height(sections, above)).to_numpy()
        above, rise = above[rise > 1.0], rise[rise > 1.0]
        x, y, height = (above[name].to_numpy() for name in ("x", "y", "height"))
        is_used = np.zeros(len(above), dtype=bool)
        for index in np.argsort(-rise):
            if is_used[index]:
                continue
            distance = np.hypot(x - x[index], y - y[index])
            group = distance < 3.5
            is_used |= group
            around = ((distance >= 3.5) & (distance < 9)).sum()
            if group.sum() < 3 or around > 1 or not 1.5 < rise[group].max() < 12:
                continue
            # The top of a chimney is level. Branches are not.
            top = height[group] > height[group].max() - 1.2
            if top.sum() >= 3:
                found.append(
                    {"x": float(x[group][top].mean()), "y": float(y[group][top].mean()),
                     "height": float(height[group].max()), "point_count": int(group.sum())}
                )  # fmt: skip
    return found


def _find_open_lengths(section, side, others, top_height) -> list[tuple[float, float]]:
    """Finds the stretches of a wall that no neighboring section covers below a height."""
    west, south, east, north = section.wall_box.bounds
    is_x = side in ("west", "east")
    line = {"west": west, "east": east, "south": south, "north": north}[side]
    stretches = [(south, north) if is_x else (west, east)]
    for other in others:
        o_west, o_south, o_east, o_north = other.wall_box.bounds
        across, along = ((o_west, o_east), (o_south, o_north)) if is_x else ((o_south, o_north), (o_west, o_east))
        if not across[0] - 1 <= line <= across[1] + 1 or other.ridge_height < top_height - WINDOW_HEIGHT_FT:
            continue
        stretches = [
            piece
            for start, end in stretches
            for piece in ((start, min(end, along[0])), (max(start, along[1]), end))
            if piece[1] > piece[0]
        ]
    return stretches


def _get_story_height(section: shape.Section, zone: Zone) -> float:
    return min(shape.STORY_HEIGHT_FT, (section.wall_height - zone.foundation.floor_height_ft) / zone.stories)


def compute_unseen_share(sections: list[shape.Section], zones: list[Zone], index: int) -> float:
    """Computes the share of the exposed walls of a zone whose windows are not listed.

    Args:
        sections (list[shape.Section]): Shape of the house.
        zones (list[Zone]): The same parts of the house, with their stories, floor height and seen sides.
        index (int): Number of the zone.

    Returns:
        float: Share from 0 to 1.
    """
    section, zone, others = sections[index], zones[index], sections[:index] + sections[index + 1 :]
    lengths = {side: 0.0 for side in _SIDES}
    for story in range(int(np.ceil(zone.stories))):
        bottom = zone.foundation.floor_height_ft + story * _get_story_height(section, zone) + _SILL_HEIGHT_FT
        for side in _SIDES:
            stretches = _find_open_lengths(section, side, others, bottom + WINDOW_HEIGHT_FT)
            lengths[side] += sum(end - start for start, end in stretches)
    unseen = sum(length for side, length in lengths.items() if Side(side) not in zone.seen_sides)
    return unseen / max(sum(lengths.values()), 1e-9)


def describe_walls(sections: list[shape.Section], rotation: float) -> list[dict]:
    """Describes each wall that can be photographed.

    Args:
        sections (list[shape.Section]): Shape of the house.
        rotation (float): Angle in radians by which the house was turned to lie along the axes.

    Returns:
        list[dict]: For each wall its label, its ends on the axis that runs along it, and the height of the roof along
        it. The profile runs from left to right as seen from outside.
    """
    walls = []
    for index, section in enumerate(sections):
        others = sections[:index] + sections[index + 1 :]
        west, south, east, north = section.wall_box.bounds
        for side_index, side in enumerate(("east", "north", "west", "south")):
            is_x = side in ("west", "east")
            start, end = (south, north) if is_x else (west, east)
            line = {"west": west, "east": east, "south": south, "north": north}[side]
            open_ft = sum(b - a for a, b in _find_open_lengths(section, side, others, section.wall_height))
            if open_ft < 3:
                continue
            positions = [start, end]
            # The ridge of a gable shows on the walls that it runs into.
            if section.roof == "gable" and section.axis == (1 if is_x else 0):
                positions.insert(1, (start + end) / 2 + section.ridge_offset)
            profile = [
                (position, float(section.compute_height(*((line, position) if is_x else (position, line)))))
                for position in positions
            ]
            is_mirrored = side in ("north", "west")
            profile = [(end - at if is_mirrored else at - start, height) for at, height in profile]
            direction = np.degrees(-rotation) + 90 * side_index
            walls.append(
                {
                    "section": index,
                    "side": side,
                    "label": f"{'Main house' if index == 0 else f'Part {index + 1}'}, "
                    f"{_COMPASS[round(direction / 45) % 8]} side",
                    "start": start,
                    "end": end,
                    "line": line,
                    "width": end - start,
                    "profile": sorted(profile),
                    "covered": bool(open_ft < end - start - 1 or _is_partly_covered(section, side, others)),
                }
            )
    return walls


def _is_partly_covered(section: shape.Section, side: str, others: list[shape.Section]) -> bool:
    """Tells whether a neighbor hides the foot of a wall."""
    west, south, east, north = section.wall_box.bounds
    length = north - south if side in ("west", "east") else east - west
    return sum(b - a for a, b in _find_open_lengths(section, side, others, WINDOW_HEIGHT_FT)) < length - 1


def place_windows(sections: list[shape.Section], zones: list[Zone], counts: list[int]) -> list[dict]:
    """Places the windows and doors on the walls.

    Those whose place is known stand where they are. The rest of the count is spread evenly over the sides that nobody
    has seen, which is an illustration only.

    Args:
        sections (list[shape.Section]): Shape of the house.
        zones (list[Zone]): The same parts of the house, with the openings that are known.
        counts (list[int]): Number of windows in each part.

    Returns:
        list[dict]: Place, size and kind of each window and door.
    """
    windows = []
    for index, (section, zone, count) in enumerate(zip(sections, zones, counts, strict=True)):
        lines = dict(zip(_SIDES, section.wall_box.bounds, strict=True))

        def add(side, along, bottom, width, height, kind, is_known, section_index=index, lines=lines):
            x, y = (lines[side], along) if side in ("west", "east") else (along, lines[side])
            windows.append(
                {"x": x, "y": y, "bottom": bottom, "width": width, "height": height, "side": side, "kind": kind,
                 "section": section_index, "known": is_known}
            )  # fmt: skip

        placed = [item for item in zone.openings if item.is_placed]
        for item in placed:
            add(
                item.side.value, item.along_ft, item.bottom_ft, item.width_ft, item.height_ft, item.kind.value, True
            )  # fmt: skip
        others = sections[:index] + sections[index + 1 :]
        story_height = _get_story_height(section, zone)
        slots = []
        for story in range(int(np.ceil(zone.stories))):
            bottom = zone.foundation.floor_height_ft + story * story_height + _SILL_HEIGHT_FT
            for side in _SIDES:
                if Side(side) in zone.seen_sides:
                    continue
                for start, end in _find_open_lengths(section, side, others, bottom + WINDOW_HEIGHT_FT):
                    if (room := int((end - start) / _WINDOW_SPACING_FT)) > 0:
                        slots.append({"side": side, "start": start, "end": end, "bottom": bottom, "room": room, "n": 0})
        # Each window goes to the wall that has the most space left per window.
        for _ in range(count - sum(item.count for item in placed if item.kind is OpeningType.WINDOW)):
            free = [slot for slot in slots if slot["n"] < slot["room"]]
            if not free:
                break
            max(free, key=lambda slot: (slot["end"] - slot["start"]) / (slot["n"] + 1))["n"] += 1
        height = min(WINDOW_HEIGHT_FT, max(story_height - _SILL_HEIGHT_FT - 0.7, 2))
        for slot in slots:
            step = (slot["end"] - slot["start"]) / max(slot["n"], 1)
            for i in range(slot["n"]):
                add(
                    slot["side"],
                    slot["start"] + (i + 0.5) * step,
                    slot["bottom"],
                    WINDOW_WIDTH_FT,
                    height,
                    "window",
                    False,
                )
    return windows
