"""Describes a house by its attributes, whether or not all of them are known.

A Building consists of zones, such as a main house and an ell. A Zone holds its size and one object for the construction
of its walls, attic, foundation, and windows and doors. Any attribute that nobody has measured is None. Guesses can then
fill the gaps without touching what is known, and birches.house simulates the complete building. fill_with_typical()
takes them from TYPICAL_ZONE, and fill_unknowns() from any other building.

    Building
      Zone
        WallConstruction AtticConstruction FoundationConstruction Opening, any number UnlistedWindows

Typical usage example:

  known = Building.from_toml("building.toml")
  print(known.list_unknowns())
  building = known.fill_with_typical()
  losses = compute_zone_loss(building.zones[0], building.compute_air_changes(building.zones[0]))

Lengths are in feet, and resistances (R) in ft2 F h/Btu.
"""

import dataclasses
import enum
import math
import pathlib
import tomllib
from collections.abc import Callable

import tomli_w

from birches.common import records
from birches.common.checks import check_finite, check_not_negative, check_positive, check_share
from birches.common.units import CFM_PER_M3_PER_S, M2_PER_FT2, M_PER_FT

# Thickness of a floor between two stories. Its edge also loses heat.
_FLOOR_THICKNESS_FT = 1.0

# Years that a house may have been built in. Others are typing errors.
_EARLIEST_YEAR, _LATEST_YEAR = 1600, 2100

# Regression of the logarithm of normalized leakage in 134,000 homes (LBNL-5967E, https://doi.org/10.2172/1163524). The
# age effects belong to houses built since the year given, in a cold and humid climate.
_AGE_LEAKAGE_EFFECTS = ((2000, -1.058), (1990, -0.915), (1980, -0.654), (1970, -0.452), (1960, -0.433), (0, -0.250))
_AREA_LEAKAGE_EFFECT_PER_M2 = -0.00208
_HEIGHT_LEAKAGE_EFFECT_PER_M = 0.0638
# Normalized leakage is 1,000 times the leakage area over the floor area, times the height over that of one story raised
# to this power.
_NORMALIZED_STORY_M = 2.5
_NORMALIZED_HEIGHT_EXPONENT = 0.3
# The leakage area is that of a hole with the same flow at the lower pressure. Flow grows with pressure to this power.
_LEAK_AREA_PRESSURE_PA = 4
_BLOWER_DOOR_PRESSURE_PA = 50
_LEAK_FLOW_EXPONENT = 0.65
_AIR_DENSITY_KG_PER_M3 = 1.2


class Side(enum.Enum):
    """Sides of a zone, in the order of the edges of a box: lowest x, lowest y, highest x, highest y."""

    WEST = "west"
    SOUTH = "south"
    EAST = "east"
    NORTH = "north"


class OpeningType(enum.Enum):
    """Kinds of opening in a wall."""

    WINDOW = "window"
    DOOR = "door"


class WindowType(enum.Enum):
    """Kinds of window. WINDOW_U_VALUES holds how well each insulates. For a newer window, use its label instead."""

    SINGLE = "single"
    SINGLE_WITH_STORM = "single_with_storm"
    SINGLE_WITH_LOW_E_STORM = "single_with_low_e_storm"
    DOUBLE = "double"
    DOUBLE_LOW_E = "double_low_e"


# Heat transfer of the whole window with its frame, in Btu/h per ft2 F. All but DOUBLE were measured outdoors in winter
# at Lawrence Berkeley National Laboratory, on wood windows (https://doi.org/10.2172/829983), and exclude the heat lost
# to air leaks. DOUBLE was measured in a test house (https://nvlpubs.nist.gov/nistpubs/Legacy/BSS/nbsbuildingscience57.pdf).
WINDOW_U_VALUES = {
    WindowType.SINGLE: 0.78,
    WindowType.SINGLE_WITH_STORM: 0.55,
    WindowType.SINGLE_WITH_LOW_E_STORM: 0.50,
    WindowType.DOUBLE: 0.47,
    WindowType.DOUBLE_LOW_E: 0.41,
}


class FoundationType(enum.Enum):
    """What lies below the first floor."""

    HEATED_BASEMENT = "heated_basement"
    UNHEATED_BASEMENT = "unheated_basement"
    VENTED_CRAWLSPACE = "vented_crawlspace"
    SEALED_CRAWLSPACE = "sealed_crawlspace"
    SLAB = "slab"


def _check_glazing(glazing: WindowType | float | None) -> None:
    if not isinstance(glazing, WindowType):
        check_positive(glazing=glazing)


@dataclasses.dataclass(frozen=True)
class WallConstruction:
    """Construction of wood-frame walls.

    Attributes:
        cavity_r: Insulation between the studs, as printed on it. Zero for an empty cavity.
        stud_depth_in: Depth of the studs, 3.5 for a 2x4 and 5.5 for a 2x6.
        foam_board_r: Insulation that covers the studs.
    """

    cavity_r: float | None = None
    stud_depth_in: float | None = None
    foam_board_r: float = 0.0

    def __post_init__(self) -> None:
        check_not_negative(cavity_r=self.cavity_r, foam_board_r=self.foam_board_r)
        check_positive(stud_depth_in=self.stud_depth_in)


@dataclasses.dataclass(frozen=True)
class WallSection:
    """A part of the outdoor walls of a zone that is built differently from the rest, such as a wall that was renovated.

    A zone does not know which of its sides is which, so the part is given by its size.

    Attributes:
        construction: How this part is built. All of it must be known.
        wall_share: Its share of the outdoor walls of the zone. Windows count as spread evenly over all walls.
    """

    construction: WallConstruction
    wall_share: float

    def __post_init__(self) -> None:
        check_share(wall_share=self.wall_share)
        if self.wall_share == 0:
            raise ValueError("wall_share must be above 0.")
        if None in (self.construction.cavity_r, self.construction.stud_depth_in):
            raise ValueError("A wall section needs the cavity_r and the stud_depth_in of its construction.")


@dataclasses.dataclass(frozen=True)
class AtticConstruction:
    """Insulation between the top story and a vented attic.

    Attributes:
        insulation_r: Insulation, as printed on it.
    """

    insulation_r: float | None = None

    def __post_init__(self) -> None:
        check_not_negative(insulation_r=self.insulation_r)


@dataclasses.dataclass(frozen=True)
class FoundationConstruction:
    """What lies below the first floor.

    Attributes:
        kind: Basement, crawlspace or slab.
        floor_height_ft: Height of the first floor above the ground. The foundation wall and the edge of the floor
            framing both lose heat along this height, and are treated alike.
        depth_ft: Depth of the basement or crawlspace below the ground.
        wall_r: Insulation on the foundation wall.
        above_ground_wall_r: Insulation on the part of that wall above the ground, if it differs from wall_r.
        floor_insulation_r: Insulation below the first floor.
    """

    kind: FoundationType | None = None
    floor_height_ft: float | None = None
    depth_ft: float | None = None
    wall_r: float | None = None
    floor_insulation_r: float | None = None
    above_ground_wall_r: float | None = None

    def __post_init__(self) -> None:
        check_not_negative(
            floor_height_ft=self.floor_height_ft,
            depth_ft=self.depth_ft,
            wall_r=self.wall_r,
            above_ground_wall_r=self.above_ground_wall_r,
            floor_insulation_r=self.floor_insulation_r,
        )


@dataclasses.dataclass(frozen=True)
class Opening:
    """A window or door, or several alike.

    Attributes:
        kind: Window or door.
        width_ft: Width.
        height_ft: Height.
        count: Number of them.
        glazing: Kind of window or its U-value. None uses that of the zone.
        side: Side of the zone, if known.
        along_ft: Position of the middle on the axis along the wall, if known.
        bottom_ft: Height of the lower edge above the ground, if known.
    """

    kind: OpeningType
    width_ft: float
    height_ft: float
    count: int = 1
    glazing: WindowType | float | None = None
    side: Side | None = None
    along_ft: records.Signed | None = None
    bottom_ft: float | None = None

    def __post_init__(self) -> None:
        if not (self.width_ft > 0 and self.height_ft > 0):
            raise ValueError("Windows and doors need a width and a height.")
        check_positive(width_ft=self.width_ft, height_ft=self.height_ft, count=self.count)
        check_finite(along_ft=self.along_ft)
        check_not_negative(bottom_ft=self.bottom_ft)
        _check_glazing(self.glazing)

    @property
    def area_ft2(self) -> float:
        """Total area."""
        return self.count * self.width_ft * self.height_ft


@dataclasses.dataclass(frozen=True)
class UnlistedWindows:
    """Windows on the walls that nobody has looked at.

    Attributes:
        wall_share: Share of the outdoor walls whose windows and doors are not listed. Zero if all are.
        window_share: Window area as a share of those walls. Zero if all windows are listed without their sides.
    """

    wall_share: float = 0.0
    window_share: float | None = None

    def __post_init__(self) -> None:
        check_share(wall_share=self.wall_share, window_share=self.window_share)

    @property
    def share_of_walls(self) -> float:
        """Area of the unlisted windows as a share of all outdoor walls.

        Raises:
            ValueError: window_share is unknown.
        """
        if not self.wall_share:
            return 0.0
        if self.window_share is None:
            raise ValueError("The unlisted windows need a window_share.")
        return self.wall_share * self.window_share


@dataclasses.dataclass(frozen=True)
class Zone:
    """A part of a house with its own dimensions and construction.

    Attributes:
        name: Name, such as "main house".
        width_ft: Shorter outside dimension.
        length_ft: Longer outside dimension.
        stories: Number of heated stories. 1.5 for rooms under a sloped roof.
        ceiling_height_ft: Height of the rooms.
        shared_wall_ft: Length of wall that touches another heated zone.
        wall_above_neighbor_ft2: Area of the shared wall that rises above a lower neighbor, and so faces the outdoors.
        walls: Construction of the walls.
        wall_sections: Parts of the outdoor walls that are built differently. The rest is built like walls.
        attic: Insulation of the attic.
        foundation: What lies below.
        openings: Windows and doors that are known.
        glazing: Kind of the windows, or their U-value.
        seen_sides: Sides whose windows and doors are all listed in openings, even if there are none.
        unlisted_windows: Windows that openings leaves out, for a house that is only partly known.
        metered_ua_btu_per_h_per_f: Heat loss derived from the energy used, if known. It does not depend on the
            attributes above, and is a check on them.
    """

    name: str
    width_ft: float | None = None
    length_ft: float | None = None
    stories: float | None = None
    ceiling_height_ft: float | None = None
    shared_wall_ft: float = 0.0
    wall_above_neighbor_ft2: float = 0.0
    walls: WallConstruction = WallConstruction()
    wall_sections: tuple[WallSection, ...] = ()
    attic: AtticConstruction = AtticConstruction()
    foundation: FoundationConstruction = FoundationConstruction()
    openings: tuple[Opening, ...] = ()
    glazing: WindowType | float | None = None
    seen_sides: tuple[Side, ...] = ()
    unlisted_windows: UnlistedWindows = UnlistedWindows()
    metered_ua_btu_per_h_per_f: float | None = None

    def __post_init__(self) -> None:
        check_positive(
            width_ft=self.width_ft,
            length_ft=self.length_ft,
            stories=self.stories,
            ceiling_height_ft=self.ceiling_height_ft,
            metered_ua_btu_per_h_per_f=self.metered_ua_btu_per_h_per_f,
        )
        check_not_negative(shared_wall_ft=self.shared_wall_ft, wall_above_neighbor_ft2=self.wall_above_neighbor_ft2)
        if sum(section.wall_share for section in self.wall_sections) > 1 + 1e-9:
            raise ValueError("The wall_share of all wall_sections together is more than 1.")
        if None not in (self.width_ft, self.length_ft) and self.exposed_perimeter_ft < 0:
            raise ValueError("shared_wall_ft is longer than all walls of the zone together.")
        _check_glazing(self.glazing)

    @property
    def footprint_ft2(self) -> float:
        """Area covered on the ground."""
        width_ft, length_ft = self._get_known("footprint_ft2", "width_ft", "length_ft")
        return width_ft * length_ft

    @property
    def floor_area_ft2(self) -> float:
        """Heated floor area of all stories."""
        stories, width_ft, length_ft = self._get_known("floor_area_ft2", "stories", "width_ft", "length_ft")
        return stories * (width_ft * length_ft)

    @property
    def volume_ft3(self) -> float:
        """Volume of the rooms."""
        *_, ceiling_height_ft = self._get_known("volume_ft3", "stories", "width_ft", "length_ft", "ceiling_height_ft")
        return self.floor_area_ft2 * ceiling_height_ft

    @property
    def height_ft(self) -> float:
        """Height from the lowest floor to the highest ceiling."""
        stories, ceiling_height_ft = self._get_known("height_ft", "stories", "ceiling_height_ft")
        return stories * (ceiling_height_ft + _FLOOR_THICKNESS_FT) - _FLOOR_THICKNESS_FT

    @property
    def exposed_perimeter_ft(self) -> float:
        """Length of the walls that face the outdoors."""
        width_ft, length_ft = self._get_known("exposed_perimeter_ft", "width_ft", "length_ft")
        return 2 * (width_ft + length_ft) - self.shared_wall_ft

    @property
    def gross_wall_area_ft2(self) -> float:
        """Area of the walls that face the outdoors, with windows and doors."""
        self._get_known("gross_wall_area_ft2", "stories", "width_ft", "length_ft", "ceiling_height_ft")
        return self.exposed_perimeter_ft * self.height_ft + self.wall_above_neighbor_ft2

    @property
    def heated_openings(self) -> tuple[Opening, ...]:
        """Windows and doors of the rooms. Those of the attic do not matter, because it is not heated.

        Raises:
            ValueError: An opening has a place, but the height of the lowest floor is unknown.
        """
        if all(item.bottom_ft is None for item in self.openings):
            return self.openings
        if self.foundation.floor_height_ft is None:
            raise ValueError(f"The windows of the {self.name} need its foundation.floor_height_ft.")
        top_ft = self.foundation.floor_height_ft + self.height_ft
        return tuple(item for item in self.openings if item.bottom_ft is None or item.bottom_ft < top_ft)

    def list_unknowns(self) -> list[str]:
        """Lists the attributes that the heat loss needs and that are unknown.

        What it needs depends on the house. A slab has no depth, for example, and the glazing of the zone matters only
        for windows without their own.

        Returns:
            list[str]: Paths of the attributes, such as "attic.insulation_r". Empty if nothing is missing.
        """
        unneeded = {"metered_ua_btu_per_h_per_f", "foundation.above_ground_wall_r"}
        if self.foundation.kind is FoundationType.SLAB:
            unneeded |= {"foundation.depth_ft", "foundation.floor_insulation_r"}
            if all(item.bottom_ft is None for item in self.openings):
                unneeded.add("foundation.floor_height_ft")
        has_unlisted_windows = self.unlisted_windows.wall_share > 0 and self.unlisted_windows.window_share != 0
        if not has_unlisted_windows:
            unneeded.add("unlisted_windows.window_share")
            if all(item.glazing is not None for item in self.openings if item.kind is OpeningType.WINDOW):
                unneeded.add("glazing")
        return [path for path in records.find_unknowns(self) if path not in unneeded]

    def _get_known(self, quantity: str, *names: str) -> tuple[float, ...]:
        """Returns the attributes that a quantity depends on, or raises ValueError if any of them is unknown."""
        if unknowns := [name for name in names if getattr(self, name) is None]:
            raise ValueError(f"The {quantity} of the {self.name} needs {' and '.join(unknowns)}, which is unknown.")
        return tuple(getattr(self, name) for name in names)


# ASSUMED: an old house in Maine that has seen some improvements.
TYPICAL_YEAR_BUILT = 1900
TYPICAL_ZONE = Zone(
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


@dataclasses.dataclass(frozen=True)
class Building:
    """A house.

    Attributes:
        zones: Parts of the house.
        year_built: Year of construction. Sets the air leakage if no blower door test is known.
        air_changes_at_50_pa: Result of a blower door test, in air changes per hour at 50 Pa.
        sealed_leak_share: Share of the leaks closed since, to compute what sealing would save.

    Example:
        >>> house = Zone("house", width_ft=28, length_ft=32, stories=2, ceiling_height_ft=8)
        >>> building = Building((house,), year_built=1930)
        >>> building.list_unknowns()[0]
        'house: walls.cavity_r'
        >>> round(building.compute_air_changes(house))
        12
    """

    zones: tuple[Zone, ...]
    year_built: int | None = None
    air_changes_at_50_pa: float | None = None
    sealed_leak_share: float = 0.0

    def __post_init__(self) -> None:
        if len({zone.name for zone in self.zones}) < len(self.zones):
            raise ValueError("Each zone needs a name of its own.")
        if self.year_built is not None and not _EARLIEST_YEAR <= self.year_built <= _LATEST_YEAR:
            raise ValueError(f"year_built must be between {_EARLIEST_YEAR} and {_LATEST_YEAR}, not {self.year_built}.")
        check_not_negative(air_changes_at_50_pa=self.air_changes_at_50_pa)
        check_share(sealed_leak_share=self.sealed_leak_share)

    @classmethod
    def from_dict(cls, values: dict) -> "Building":
        """Creates a building from nested dictionaries, as read from TOML or JSON. Missing attributes are unknown.

        Args:
            values (dict): Attributes of the building by name.

        Returns:
            Building: The building.

        Raises:
            ValueError: An attribute is unknown to the class, missing or impossible. The message names it.
        """
        return records.from_dict(cls, values, "building")

    @classmethod
    def from_toml(cls, path: pathlib.Path | str) -> "Building":
        """Loads a building from the "building" table of a TOML file, which may hold other tables too.

        Args:
            path (pathlib.Path | str): The file.

        Returns:
            Building: The building.

        Raises:
            ValueError: The file has no such table, or an attribute in it is wrong.
        """
        with open(path, "rb") as file:
            values = tomllib.load(file)
        if "building" not in values:
            raise ValueError(f'{path} has no table named "building".')
        return cls.from_dict(values["building"])

    def to_dict(self) -> dict:
        """Creates nested dictionaries, without the attributes that are unknown or have their default value.

        Returns:
            dict: Attributes by name, ready for JSON or TOML.
        """
        return records.to_dict(self)

    def to_toml(self) -> str:
        """Creates the text of a TOML file from which from_toml() reads the same building.

        Returns:
            str: The text, with every digit of each number.
        """
        return tomli_w.dumps({"building": self.to_dict()})

    @property
    def metered_ua_btu_per_h_per_f(self) -> float | None:
        """Heat loss of the whole house derived from the energy used, or None if it is unknown for a zone."""
        values = [zone.metered_ua_btu_per_h_per_f for zone in self.zones]
        known = [value for value in values if value is not None]
        return sum(known) if known and len(known) == len(values) else None

    def fill_unknowns(self, guess: "Building") -> "Building":
        """Takes each unknown attribute from another building with the same zones. Known ones stay.

        Args:
            guess (Building): The other building.

        Returns:
            Building: A copy without gaps, as far as the other building fills them.

        Raises:
            ValueError: The buildings have different numbers of zones.
        """
        if len(guess.zones) != len(self.zones):
            raise ValueError(f"The house has {len(self.zones)} zones, but the guess has {len(guess.zones)}.")
        zones = tuple(records.fill_unknowns(mine, theirs) for mine, theirs in zip(self.zones, guess.zones, strict=True))
        return dataclasses.replace(records.fill_unknowns(self, guess), zones=zones)

    def fill_with_typical(self) -> "Building":
        """Takes each unknown attribute from TYPICAL_ZONE and TYPICAL_YEAR_BUILT, an old house in Maine.

        Windows are added only for walls that Zone.unlisted_windows counts. For a zone whose windows are all unknown,
        set its wall_share to 1. Otherwise the zone has the windows in its openings and no others.

        Returns:
            Building: A copy in which nothing that the heat loss needs is unknown.

        Example:
            >>> house = Zone("house", width_ft=28, length_ft=32, unlisted_windows=UnlistedWindows(wall_share=1))
            >>> building = Building((house,)).fill_with_typical()
            >>> building.zones[0].length_ft, building.zones[0].attic.insulation_r, building.year_built
            (32, 30, 1900)
        """
        year_built = TYPICAL_YEAR_BUILT if self.air_changes_at_50_pa is None else None
        zones = tuple(dataclasses.replace(TYPICAL_ZONE, name=zone.name) for zone in self.zones)
        return self.fill_unknowns(Building(zones, year_built=year_built))

    def list_unknowns(self) -> list[str]:
        """Lists the attributes that the heat loss needs and that are unknown, such as "ell: attic.insulation_r".

        Returns:
            list[str]: One entry for each missing attribute. Empty if nothing is missing.
        """
        unknowns = [f"{zone.name}: {path}" for zone in self.zones for path in zone.list_unknowns()]
        if self.year_built is None and self.air_changes_at_50_pa is None:
            unknowns.append("air_changes_at_50_pa or year_built")
        return unknowns

    def replace_zones(self, change: Callable[[Zone], Zone]) -> "Building":
        """Creates a building in which every zone was changed by a function.

        Args:
            change (Callable[[Zone], Zone]): Function that takes a zone and returns the new one.

        Returns:
            Building: The changed copy.
        """
        return dataclasses.replace(self, zones=tuple(change(zone) for zone in self.zones))

    def compute_air_changes(self, zone: Zone) -> float:
        """Computes the air changes per hour that a blower door would measure in a zone at 50 Pa.

        Without a blower door test, the age and size of the house give an estimate.

        Args:
            zone (Zone): One of the zones, whose size matters if there was no blower door test.

        Returns:
            float: Air changes per hour, after any sealing of leaks.

        Raises:
            ValueError: Neither the result of a blower door test nor the year of construction is known.
        """
        air_changes = self.air_changes_at_50_pa
        if air_changes is None:
            if self.year_built is None:
                raise ValueError("The air leakage needs air_changes_at_50_pa or year_built.")
            air_changes = estimate_air_changes(self.year_built, zone.floor_area_ft2, zone.height_ft, zone.volume_ft3)
        return air_changes * (1 - self.sealed_leak_share)


def estimate_air_changes(year_built: int, floor_area_ft2: float, height_ft: float, volume_ft3: float) -> float:
    """Estimates the air changes at 50 Pa of a typical house in a cold, humid climate from its age and size.

    From a regression over 134,000 homes (LBNL-5967E, https://doi.org/10.2172/1163524). Two thirds of similar homes lie
    between 0.64 and 1.56 times the estimate, so a blower door test is far better.

    Args:
        year_built (int): Year of construction.
        floor_area_ft2 (float): Heated floor area.
        height_ft (float): Height from the lowest floor to the highest ceiling.
        volume_ft3 (float): Volume of the rooms.

    Returns:
        float: Air changes per hour at a pressure difference of 50 Pa.
    """
    age_effect = next(effect for start, effect in _AGE_LEAKAGE_EFFECTS if year_built >= start)
    height_m, area_m2 = height_ft * M_PER_FT, floor_area_ft2 * M2_PER_FT2
    normalized_leakage = math.exp(
        age_effect + _AREA_LEAKAGE_EFFECT_PER_M2 * area_m2 + _HEIGHT_LEAKAGE_EFFECT_PER_M * height_m
    )
    leak_m2 = normalized_leakage * area_m2 / 1000 / (height_m / _NORMALIZED_STORY_M) ** _NORMALIZED_HEIGHT_EXPONENT
    speed_m_per_s = math.sqrt(2 * _LEAK_AREA_PRESSURE_PA / _AIR_DENSITY_KG_PER_M3)
    flow_m3_per_s = leak_m2 * speed_m_per_s * (_BLOWER_DOOR_PRESSURE_PA / _LEAK_AREA_PRESSURE_PA) ** _LEAK_FLOW_EXPONENT
    return 60 * flow_m3_per_s * CFM_PER_M3_PER_S / volume_ft3
