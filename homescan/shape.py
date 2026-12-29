"""Finds the shape of a house in its outline and laser scan.

The outline is divided into rectangles, such as a main house and an ell. For each, the simplest roof that explains the
laser points is chosen from flat, shed, gable and hip roofs. Trees above the roof are ignored, because a roof is the
surface that most points lie on.
"""

import dataclasses
import itertools

import numpy as np
import pandas as pd
import shapely
from scipy import optimize

_GROUND = 2
_TOLERANCE_FT = 0.4
_SEARCH_TOLERANCE_FT = 0.6
_MIN_ROOF_HEIGHT_FT = 6.0
_MIN_POINTS = 12
_MIN_WIDTH_FT = 7.0
_MIN_AREA_FT2 = 70.0
_SLOPES = np.arange(0.1, 1.65, 0.05)
_RIDGE_SHARES = np.arange(-0.2, 0.21, 0.04)
# A more complex roof must explain this many more of the points to be preferred.
_COMPLEXITY_PENALTY = {"flat": 0.0, "shed": 0.04, "gable": 0.04, "hip": 0.08}

# Assumed distance from the wall to the edge of the roof, and height of the first floor above the ground.
OVERHANG_FT = 1.0
FLOOR_ABOVE_GROUND_FT = 1.5
STORY_HEIGHT_FT = 9.0


@dataclasses.dataclass
class Section:
    """One rectangular part of a house. Lengths are in feet, along the axes of the house.

    Attributes:
        west: Lower edge of the roof along the first axis.
        south: Lower edge of the roof along the second axis.
        east: Upper edge along the first axis.
        north: Upper edge along the second axis.
        roof: Kind of roof: flat, shed, gable or hip.
        axis: Axis along which the roof slopes, 0 or 1. The ridge of a gable runs along the other.
        slope: Rise over run. Negative for a shed roof that falls along its axis.
        ridge_offset: Distance of the ridge from the middle of the roof.
        reference_height: Height above the ground of the ridge of a gable, of the middle of a flat or shed roof, and
            of the eaves of a hip roof.
        explained_share: Share of the laser points in this rectangle that lie on the roof.
        roughness: Typical distance of those points from the roof.
        overhang: Distance from the walls to the edge of the roof.
    """

    west: float
    south: float
    east: float
    north: float
    roof: str = "flat"
    axis: int = 0
    slope: float = 0.0
    ridge_offset: float = 0.0
    reference_height: float = 10.0
    explained_share: float = 0.0
    roughness: float = 0.0
    overhang: float = OVERHANG_FT

    @property
    def area(self) -> float:
        """Area below the roof, including the overhang."""
        return (self.east - self.west) * (self.north - self.south)

    @property
    def wall_box(self):
        """Rectangle enclosed by the walls."""
        return shapely.box(
            self.west + self.overhang, self.south + self.overhang, self.east - self.overhang, self.north - self.overhang
        )

    def compute_height(self, x, y):
        """Computes the height of the roof above the ground.

        Args:
            x (float | np.ndarray): Distance east, in feet.
            y (float | np.ndarray): Distance north, in feet.

        Returns:
            np.ndarray: Height in feet.
        """
        drop = _compute_drop(self, self.roof, self.axis, self.slope, self.ridge_offset, np.asarray(x), np.asarray(y))
        return self.reference_height - drop

    def compute_corner_heights(self) -> list[float]:
        """Computes the height of the roof above each corner of the walls.

        Returns:
            list[float]: Heights in feet.
        """
        return [float(self.compute_height(x, y)) for x, y in self.wall_box.exterior.coords[:4]]

    @property
    def wall_height(self) -> float:
        """Height of the lowest wall, from the ground to the roof."""
        return min(self.compute_corner_heights())

    @property
    def ridge_height(self) -> float:
        """Height of the highest point."""
        x = np.linspace(self.west, self.east, 41)
        y = np.linspace(self.south, self.north, 41)
        return float(self.compute_height(*np.meshgrid(x, y)).max())

    @property
    def stories(self) -> int:
        """Number of full stories that fit below the roof."""
        return max(1, int((self.wall_height - FLOOR_ABOVE_GROUND_FT) / STORY_HEIGHT_FT + 0.1))


def _compute_drop(box, roof, axis, slope, offset, x, y):
    """Computes how far the roof lies below its reference height."""
    if roof == "flat":
        return np.zeros(np.broadcast(x, y).shape)
    if roof == "hip":
        inside = np.minimum(np.minimum(x - box.west, box.east - x), np.minimum(y - box.south, box.north - y))
        return -slope * np.maximum(inside, 0)
    along = x - (box.west + box.east) / 2 if axis == 0 else y - (box.south + box.north) / 2
    return -slope * along if roof == "shed" else slope * np.abs(along - offset)


def _find_common_height(heights: np.ndarray) -> tuple[float, float]:
    """Finds the height shared by the most points, and their share."""
    ordered = np.sort(heights)
    last = np.searchsorted(ordered, ordered + 2 * _SEARCH_TOLERANCE_FT, side="right")
    counts = last - np.arange(len(ordered))
    first = int(np.argmax(counts))
    return float(np.median(ordered[first : last[first]])), counts[first] / len(ordered)


def fit_roof(section: Section, points: pd.DataFrame) -> Section:
    """Fits the simplest roof that explains the laser points above a rectangle.

    Args:
        section (Section): The rectangle.
        points (pd.DataFrame): Laser points, with their height above the ground.

    Returns:
        Section: The rectangle with its roof, and how well that fits.
    """
    # Points at the very edge may lie on the walls or the roof of a neighbor.
    inside = points[
        points["x"].between(section.west + 1, section.east - 1)
        & points["y"].between(section.south + 1, section.north - 1)
        & (points["height"] > _MIN_ROOF_HEIGHT_FT)
    ]
    if len(inside) < _MIN_POINTS:
        return dataclasses.replace(section, explained_share=0.0)
    x, y, z = inside["x"].to_numpy(), inside["y"].to_numpy(), inside["height"].to_numpy()
    candidates = [("flat", 0, 0.0, 0.0)]
    for slope in _SLOPES:
        candidates.append(("hip", 0, slope, 0.0))
        for axis, width in ((0, section.east - section.west), (1, section.north - section.south)):
            candidates += [("shed", axis, slope, 0.0), ("shed", axis, -slope, 0.0)]
            candidates += [("gable", axis, slope, share * width) for share in _RIDGE_SHARES]

    best_score, best = -np.inf, None
    for roof, axis, slope, offset in candidates:
        height, share = _find_common_height(z + _compute_drop(section, roof, axis, slope, offset, x, y))
        score = share - _COMPLEXITY_PENALTY[roof]
        if score > best_score:
            best_score, best = score, (roof, axis, slope, offset, height)
    roof, axis, slope, offset, height = best

    def compute_errors(values):
        return z + _compute_drop(section, roof, axis, values[1], values[2], x, y) - values[0]

    # The offset only matters for a gable. A strongly resistant loss keeps trees from pulling the roof up.
    fit = optimize.least_squares(
        compute_errors, (height, slope, offset), loss="cauchy", f_scale=0.15, x_scale=(1, 0.1, 1)
    )
    if roof == "flat":
        fit.x[1:] = 0
    errors = np.abs(compute_errors(fit.x))
    on_roof = errors < _TOLERANCE_FT
    return dataclasses.replace(
        section,
        roof=roof,
        axis=axis,
        slope=float(fit.x[1]),
        ridge_offset=float(fit.x[2]) if roof == "gable" else 0.0,
        reference_height=float(fit.x[0]),
        explained_share=float(on_roof.mean()),
        roughness=float(np.sqrt(np.mean(errors[on_roof] ** 2))) if on_roof.any() else 0.0,
    )


def compute_rotation(outline) -> float:
    """Computes the angle that turns the walls of an outline parallel to the axes.

    Args:
        outline (shapely.Polygon): Outline of the building.

    Returns:
        float: Angle in radians.
    """
    corners = np.array(outline.exterior.coords)
    edges = np.diff(corners, axis=0)
    lengths = np.hypot(*edges.T)
    # Walls at right angles count together, so the angles are averaged on a circle of 90 degrees.
    angles = 4 * np.arctan2(edges[:, 1], edges[:, 0])
    return float(-np.arctan2((lengths**2 * np.sin(angles)).sum(), (lengths**2 * np.cos(angles)).sum()) / 4)


def rotate(x, y, angle: float):
    """Turns points about the origin.

    Args:
        x (float | np.ndarray): Distances east.
        y (float | np.ndarray): Distances north.
        angle (float): Angle in radians, counterclockwise.

    Returns:
        tuple: The new distances east and north.
    """
    cos, sin = np.cos(angle), np.sin(angle)
    return cos * x - sin * y, sin * x + cos * y


def rotate_outline(outline, angle: float):
    """Turns an outline about the origin.

    Args:
        outline (shapely.Polygon): The outline.
        angle (float): Angle in radians, counterclockwise.

    Returns:
        shapely.Polygon: The turned outline.
    """
    return shapely.transform(outline, lambda c: np.column_stack(rotate(c[:, 0], c[:, 1], angle)))


def align_outline(outline, points: pd.DataFrame, max_shift_ft: int = 8):
    """Shifts an outline to where the laser scan has the most points on it at roof height.

    Outlines are traced from photos taken at an angle, so they are often a few feet off.

    Args:
        outline (shapely.Polygon): The outline.
        points (pd.DataFrame): Laser points, with their height above the ground.
        max_shift_ft (int): Largest shift along each axis.

    Returns:
        tuple: The shifted outline and the shift along each axis.
    """
    roofs = points[points["height"] > _MIN_ROOF_HEIGHT_FT]
    # Low points inside the outline count against a position, so that it does not drift over a tree.
    low = points[points["height"] < 4]
    best = (-np.inf, 0, 0)
    for east, north in itertools.product(range(-max_shift_ft, max_shift_ft + 1), repeat=2):
        moved = shapely.affinity.translate(outline, east, north)
        shapely.prepare(moved)
        on_roof = shapely.contains_xy(moved, roofs["x"], roofs["y"]).sum()
        on_ground = shapely.contains_xy(moved, low["x"], low["y"]).sum()
        score = on_roof - 2 * on_ground - 0.02 * len(roofs) * np.hypot(east, north) / max_shift_ft
        best = max(best, (score, east, north))
    _, east, north = best
    return shapely.affinity.translate(outline, east, north), (east, north)


def _group(values, gap: float) -> list[float]:
    """Merges values closer than a gap."""
    groups = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] < gap:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [float(np.mean(group)) for group in groups]


def divide_outline(
    outline, points: pd.DataFrame, max_sections: int = 5, overhang: float = OVERHANG_FT
) -> list[Section]:
    """Divides an outline into rectangles and fits a roof to each.

    There is often more than one way to divide an outline. We repeatedly take the rectangle that has the largest area
    explained by a single roof.

    Args:
        outline (shapely.Polygon): Outline of the house, with its walls along the axes.
        points (pd.DataFrame): Laser points, with their height above the ground.
        max_sections (int): Most rectangles to use.
        overhang (float): Distance in feet from the walls to the edge of the roof.

    Returns:
        list[Section]: The rectangles with their roofs.
    """
    corners = np.array(shapely.simplify(outline, 1.5).exterior.coords)
    x_lines, y_lines = _group(corners[:, 0], 3.0), _group(corners[:, 1], 3.0)
    if len(x_lines) < 2 or len(y_lines) < 2 or len(x_lines) * len(y_lines) > 400:
        x_lines, y_lines = list(outline.bounds[0::2]), list(outline.bounds[1::2])
    free = np.zeros((len(x_lines) - 1, len(y_lines) - 1), dtype=bool)
    for i, j in np.ndindex(free.shape):
        cell = shapely.box(x_lines[i], y_lines[j], x_lines[i + 1], y_lines[j + 1])
        free[i, j] = cell.intersection(outline).area > 0.5 * cell.area

    sections, known = [], {}
    while free.any() and len(sections) < max_sections:
        options = []
        for i0, i1 in itertools.combinations(range(len(x_lines)), 2):
            for j0, j1 in itertools.combinations(range(len(y_lines)), 2):
                if free[i0:i1, j0:j1].all():
                    options.append(
                        (
                            Section(x_lines[i0], y_lines[j0], x_lines[i1], y_lines[j1], overhang=overhang),
                            (i0, i1, j0, j1),
                        )
                    )
        options.sort(key=lambda option: option[0].area, reverse=True)
        fitted = []
        for section, cells in options[:25]:
            if min(section.east - section.west, section.north - section.south) < _MIN_WIDTH_FT:
                continue
            if section.area < _MIN_AREA_FT2:
                continue
            if cells not in known:
                known[cells] = fit_roof(section, points)
            fitted.append((known[cells], cells))
        if not fitted:
            break
        section, (i0, i1, j0, j1) = max(fitted, key=lambda option: option[0].area * (option[0].explained_share + 0.05))
        free[i0:i1, j0:j1] = False
        if section.explained_share > 0:
            sections.append(section)
    return _fit_edges(sections, points)


def _fit_edges(sections: list[Section], points: pd.DataFrame, max_change_ft: float = 5.0) -> list[Section]:
    """Moves the edges of each roof to where its laser points end, and makes neighbors touch.

    The scan locates the edges better than the outline, which was traced from a photo.
    """
    sides = ("west", "south", "east", "north")
    opposite = {"west": "east", "east": "west", "south": "north", "north": "south"}
    joints = []
    for (i, one), (j, two) in itertools.permutations(enumerate(sections), 2):
        across = ("south", "north") if one.west == two.east or one.east == two.west else ("west", "east")
        overlap = min(getattr(one, across[1]), getattr(two, across[1])) - max(
            getattr(one, across[0]), getattr(two, across[0])
        )
        for side in sides:
            if getattr(one, side) == getattr(two, opposite[side]) and side not in across and overlap > 3:
                joints.append((i, side, j))

    results = []
    for index, section in enumerate(sections):
        near = points[
            points["x"].between(section.west - max_change_ft, section.east + max_change_ft)
            & points["y"].between(section.south - max_change_ft, section.north + max_change_ft)
        ]
        for other in sections:
            if other is not section:
                is_theirs = near["x"].between(other.west, other.east) & near["y"].between(other.south, other.north)
                near = near[~is_theirs]
        misses = np.abs(near["height"] - section.compute_height(near["x"], near["y"]))
        on_roof = near[misses < _TOLERANCE_FT]
        # Where two sections meet, the points of the larger one set the edge and the smaller one is fitted to it below.
        joined = {side for i, side, j in joints if i == index and section.area <= sections[j].area}
        ridge = (section.west + section.east, section.south + section.north)[section.axis] / 2 + section.ridge_offset
        edges = {}
        for side in sides:
            if side in joined or len(on_roof) < _MIN_POINTS:
                continue
            values = on_roof["x" if side in ("west", "east") else "y"]
            # The outermost points lie about half their spacing inside the edge.
            edge = values.quantile(0.01) - 0.5 if side in ("west", "south") else values.quantile(0.99) + 0.5
            edges[side] = float(edge)
        moved = dataclasses.replace(section, **edges)
        middle = (moved.west + moved.east, moved.south + moved.north)[section.axis] / 2
        if section.roof == "gable":
            moved.ridge_offset = float(ridge - middle)
        elif section.roof == "shed":
            old_middle = (section.west + section.east, section.south + section.north)[section.axis] / 2
            moved.reference_height += section.slope * (middle - old_middle)
        results.append(moved)

    # The smaller of two neighbors is stretched until the walls meet.
    for i, side, j in joints:
        if sections[i].area <= sections[j].area:
            section, target = results[i], getattr(results[j], opposite[side])
            target += 2 * section.overhang if side in ("east", "north") else -2 * section.overhang
            axis = 0 if side in ("west", "east") else 1
            old_middle = (section.west + section.east, section.south + section.north)[axis] / 2
            setattr(section, side, target)
            change = (section.west + section.east, section.south + section.north)[axis] / 2 - old_middle
            if section.axis == axis and section.roof == "gable":
                section.ridge_offset -= change
            elif section.axis == axis and section.roof == "shed":
                section.reference_height += section.slope * change
    return results


def compute_ground_height(outline, points: pd.DataFrame) -> tuple[float, float]:
    """Computes the typical height of the ground around a building, and its range.

    Args:
        outline (shapely.Polygon): Outline of the building.
        points (pd.DataFrame): Laser points.

    Returns:
        tuple[float, float]: The typical height and the range, in feet.

    Raises:
        ValueError: Too few points reached the ground.
    """
    ground = points[points["kind"] == _GROUND]
    ring = outline.buffer(15).difference(outline.buffer(3))
    shapely.prepare(ring)
    near = ground.loc[shapely.contains_xy(ring, ground["x"], ground["y"]), "z"]
    if len(near) < 10:
        raise ValueError("Too few laser points reached the ground around the building.")
    return float(near.median()), float(near.quantile(0.95) - near.quantile(0.05))


def compute_walls(sections: list[Section]) -> list[dict]:
    """Computes the perimeter of each section, and the length of wall that touches each neighbor.

    Args:
        sections (list[Section]): Shape of the house.

    Returns:
        list[dict]: For each section its perimeter, and the length and number of each neighbor.
    """
    results = []
    for index, section in enumerate(sections):
        west, south, east, north = section.wall_box.bounds
        # Neighbors may lie up to two overhangs apart, because both boxes were shrunk.
        gap = 2 * section.overhang + 1
        shared = []
        for other_index, other in enumerate(sections):
            if other_index == index:
                continue
            o_west, o_south, o_east, o_north = other.wall_box.bounds
            along_x = max(min(east, o_east) - max(west, o_west), 0)
            along_y = max(min(north, o_north) - max(south, o_south), 0)
            length = along_y * sum(o_west - gap <= line <= o_east + gap for line in (west, east))
            length += along_x * sum(o_south - gap <= line <= o_north + gap for line in (south, north))
            if length > 3:
                shared.append((min(length, section.wall_box.length / 2), other_index))
        results.append({"perimeter_ft": section.wall_box.length, "shared": shared})
    return results
