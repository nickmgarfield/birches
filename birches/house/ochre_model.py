"""Describes a zone in the terms of OCHRE: its surfaces, their layers, and the spaces that they enclose.

Walls get layers for their studs, insulation and foam. For the other surfaces, the insulation of OCHRE's assemblies is
adjusted to the value given. OCHRE works in metric units.
"""

import functools
import pathlib
from collections.abc import Iterable
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.common.checks import get_known
from birches.common.units import M2_PER_FT2, M_PER_FT, W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F
from birches.house.building import WINDOW_U_VALUES, FoundationType, Side, WallConstruction, WindowType, Zone
from birches.house.geometry import ROOF_PITCH_DEG, SurfaceAreas, compute_attic_height, compute_surface_areas
from birches.house.ochre_loader import envelope_utils, load_csv

_AZIMUTHS = {Side.NORTH: 0, Side.EAST: 90, Side.SOUTH: 180, Side.WEST: 270}

# Solar heat gain of usual wood windows, and what curtains and shades let through, as OCHRE's example houses assume.
_SOLAR_HEAT_GAIN = {
    WindowType.SINGLE: 0.64,
    WindowType.SINGLE_WITH_STORM: 0.56,
    WindowType.SINGLE_WITH_LOW_E_STORM: 0.46,
    WindowType.DOUBLE: 0.56,
    WindowType.DOUBLE_LOW_E: 0.42,
}
# A window known only by its U-value counts as coated below this value.
_COATED_BELOW_U = 0.42
_SHADING = 0.7

# Surfaces that the sun can reach.
OUTDOOR_SURFACES = ("Exterior Wall", "Window", "Door", "Attic Wall", "Attic Roof", "Rim Joist")

# ASSUMED: the vents of the attic over its floor area.
_ATTIC_VENT_SHARE = 1 / 300
# ASSUMED: air changes per hour below the floor.
_AIR_CHANGES_BELOW = {FoundationType.VENTED_CRAWLSPACE: 2.0, FoundationType.HEATED_BASEMENT: 0.1}
_USUAL_AIR_CHANGES_BELOW = 0.3
# Share of the heat that goes to a heated basement, as OCHRE assumes.
BASEMENT_HEAT_SHARE = 0.2

# OCHRE's assemblies, by their insulation. Between and beyond them the insulation is adjusted. OCHRE's basement walls
# with R-13 are left out, because they lose more heat than those with R-10.
_ATTICS = {0: "Uninsulated", 7: "R-7", 13: "R-13", 19: "R-19", 30: "R-30", 38: "R-38", 49: "R-49", 60: "R-60"}
_FLOORS = {0: "Uninsulated", 13: "Ceiling R-13", 19: "Ceiling R-19", 30: "Ceiling R-30", 38: "Ceiling R-38"}
_FOUNDATION_WALLS = {0: "Uninsulated", 5: "R5", 10: "R10", 15: "R15"}
_RIM_JOISTS = {0: "Uninsulated", 5: "R-5, Exterior", 10: "R-10, Exterior", 15: "R-15, Exterior"}
_SLABS = {0: "Uninsulated", 5: "2ft R5 Exterior", 10: "2ft R10 Exterior"}
_FOUNDATION_NAMES = {
    FoundationType.HEATED_BASEMENT: "Finished Basement",
    FoundationType.UNHEATED_BASEMENT: "Unfinished Basement",
    FoundationType.VENTED_CRAWLSPACE: "Crawlspace",
    FoundationType.SEALED_CRAWLSPACE: "Crawlspace",
}


class _Layer(NamedTuple):
    """One layer of a surface, listed from the outside in.

    Attributes:
        insulation_r: Thermal resistance in ft2 F h/Btu.
        capacity_kj_per_m2_k: Heat that it stores, in the unit of OCHRE.
    """

    insulation_r: float
    capacity_kj_per_m2_k: float


# Foam stores little heat: that of OCHRE's rigid insulation.
_FOAM_CAPACITY_PER_R = 0.2
# Wood studs and the air in an empty cavity. The share of the wall that is framing, and the resistance of the air, were
# fitted to OCHRE's five walls with wood studs, whose resistance they reproduce within 3%.
_STUD_R_PER_IN = 1.25
_FRAMING_SHARE = 0.22
_AIR_GAP_R = 1.2
# Resistance of the air on both faces of a wall together, in ft2 F h/Btu, as OCHRE's convection and radiation amount to.
# With this value, a wall of two constructions loses within 0.3% of what OCHRE computes for the two apart, in tests from
# an empty cavity to R-21.
_WALL_FILMS_R = 1.5
# Thickness of glass fiber batts. Insulation thinner than the studs leaves an air gap.
_BATT_R_PER_IN = 3.2


def _compute_stud_layer_r(cavity_r: float, stud_depth_in: float) -> float:
    """Computes the resistance of studs and the insulation between them, side by side."""
    gap_in = min(max(stud_depth_in - cavity_r / _BATT_R_PER_IN, 0.0), 1.0)
    cavity_u = (1 - _FRAMING_SHARE) / (cavity_r + gap_in * _AIR_GAP_R)
    return 1 / (cavity_u + _FRAMING_SHARE / (stud_depth_in * _STUD_R_PER_IN))


def _create_wall_layers(cavity_r: float, stud_depth_in: float, foam_board_r: float) -> list[_Layer]:
    """Lists the layers of a wood-frame wall. Foam covers the studs too, so it counts in full."""
    siding, sheathing, studs, gypsum = _load_layers("Exterior Wall", "WoodStud", "wood siding", "Uninsulated")
    studs = studs._replace(insulation_r=_compute_stud_layer_r(cavity_r, stud_depth_in))
    foam = [_Layer(foam_board_r, foam_board_r * _FOAM_CAPACITY_PER_R)] if foam_board_r else []
    return [siding, *foam, sheathing, studs, gypsum]


def _create_mixed_wall_layers(zone: Zone) -> list[_Layer]:
    """Lists the layers of one wall that loses as much heat as the walls of the zone and its wall sections together.

    The parts lose heat side by side, so their conductances are averaged by area, each with the films of air on its
    two faces. The layers are those of the zone's walls, scaled to that average.
    """

    def compute_total_r(walls: WallConstruction) -> float:
        return sum(layer.insulation_r for layer in _create_wall_layers(*_get_wall_values(walls)))

    layers = _create_wall_layers(*_get_wall_values(zone.walls))
    if not zone.wall_sections:
        return layers
    total_r = compute_total_r(zone.walls)
    conductance = (1 - sum(section.wall_share for section in zone.wall_sections)) / (total_r + _WALL_FILMS_R)
    for section in zone.wall_sections:
        conductance += section.wall_share / (compute_total_r(section.construction) + _WALL_FILMS_R)
    scale = (1 / conductance - _WALL_FILMS_R) / total_r
    return [layer._replace(insulation_r=layer.insulation_r * scale) for layer in layers]


def _get_wall_values(walls: WallConstruction) -> tuple[float, float, float]:
    return (
        get_known(walls.cavity_r, "walls.cavity_r"),
        get_known(walls.stud_depth_in, "walls.stud_depth_in"),
        walls.foam_board_r,
    )


def _adjust_layers(
    insulation_r: float, assemblies: dict[int, str], boundary: str, construction: str = "", finish: str = ""
) -> list[_Layer]:
    """Lists the layers of the nearest assembly, with its insulation adjusted to the resistance wanted.

    The resistance of the whole is interpolated between OCHRE's assemblies. Beyond the best of them it keeps rising at
    the same rate.
    """
    names = [_load_layers(boundary, construction, finish, name) for name in assemblies.values()]
    steps, totals = list(assemblies), [sum(layer.insulation_r for layer in layers) for layers in names]
    beyond_r = max(insulation_r - steps[-1], 0.0)
    total_r = np.interp(insulation_r, steps, totals) + beyond_r * (totals[-1] - totals[-2]) / (steps[-1] - steps[-2])
    nearest = min(range(len(steps)), key=lambda i: abs(steps[i] - insulation_r))
    layers = list(names[nearest])
    # The most resistant layer is the insulation, or stands for the air and soil around the surface.
    best = max(range(len(layers)), key=lambda i: layers[i].insulation_r)
    layers[best] = layers[best]._replace(insulation_r=layers[best].insulation_r + float(total_r) - totals[nearest])
    return layers


@functools.cache
def _load_layers(boundary: str, construction: str = "", finish: str = "", insulation: str = "") -> tuple[_Layer, ...]:
    """Loads an assembly from OCHRE's library. Whatever is empty is not compared."""
    assemblies, materials = _load_library()
    chosen = assemblies[assemblies["Boundary Name"] == boundary]
    for column, value in (
        ("Construction Type", construction),
        ("Finish Type", finish),
        ("Insulation Details", insulation),
    ):
        if value:
            chosen = chosen[chosen[column] == value]
    (kind,) = chosen["Boundary Type"]
    rows = materials[(materials["Boundary Name"] == boundary) & (materials["Boundary Type"] == kind)]
    return tuple(
        _Layer(resistance * W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F, capacity)
        for resistance, capacity in zip(rows[_RESISTANCE], rows[_CAPACITY], strict=True)
    )


_RESISTANCE = "Resistance (m^2-K/W)"
_CAPACITY = "Capacitance (kJ/m^2-K)"


@functools.lru_cache(maxsize=1)
def _load_library() -> tuple[pd.DataFrame, pd.DataFrame]:
    return tuple(
        load_csv(name, sub_folder="Envelope").fillna("")
        for name in ("Envelope Boundary Types.csv", "Envelope Materials.csv")
    )


def write_library(surfaces: dict[str, dict], folder: pathlib.Path) -> dict[str, str]:
    """Writes the layers of the surfaces as a library that holds nothing else, and returns OCHRE's names for its files.

    This is how OCHRE accepts assemblies that its own library lacks.
    """
    layers = [(name, layer) for name, surface in surfaces.items() for layer in surface.get("Layers", ())]
    materials = pd.DataFrame(
        {
            "Boundary Name": [name for name, _ in layers],
            "Boundary Type": "custom",
            _RESISTANCE: [layer.insulation_r / W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F for _, layer in layers],
            _CAPACITY: [layer.capacity_kj_per_m2_k for _, layer in layers],
        }
    )
    totals = materials.groupby("Boundary Name", as_index=False)[_RESISTANCE].sum()
    assemblies = pd.DataFrame(
        {
            "Boundary Name": totals["Boundary Name"],
            "Boundary Type": "custom",
            "Assembly R Value": totals[_RESISTANCE] * W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F,
        }
    )
    files = {"boundary_types_file": assemblies, "materials_file": materials}
    for name, table in files.items():
        table.to_csv(folder / f"{name}.csv", index=False)
    return {name: str(folder / f"{name}.csv") for name in files}


def _describe_surface(
    areas_ft2: Iterable[float], azimuths: Iterable[float] | None = None, **properties: object
) -> dict[str, object]:
    surface = {"Area (m^2)": [area * M2_PER_FT2 for area in areas_ft2]}
    if azimuths is not None:
        surface["Azimuth (deg)"] = list(azimuths)
    names = {
        "layers": "Layers",
        "u_value": "U Factor (W/m^2-K)",
        "solar_heat_gain": "SHGC (-)",
        "shading": "Shading Fraction (-)",
        "tilt": "Tilt (deg)",
    }
    return surface | {names[key]: value for key, value in properties.items()}


def _get_solar_heat_gain(glazing: WindowType | float | None) -> float:
    glazing = get_known(glazing, "The glazing of a window")
    if isinstance(glazing, WindowType):
        return _SOLAR_HEAT_GAIN[glazing]
    return _SOLAR_HEAT_GAIN[WindowType.DOUBLE_LOW_E if glazing < _COATED_BELOW_U else WindowType.DOUBLE]


def create_boundaries(zone: Zone) -> dict[str, dict]:
    """Lists the surfaces of a zone, each with its layers."""
    foundation = zone.foundation
    areas = compute_surface_areas(zone)
    foundation_wall_r = get_known(foundation.wall_r, "foundation.wall_r")
    foundation_kind = get_known(foundation.kind, "foundation.kind")
    above_ground_r = foundation_wall_r if foundation.above_ground_wall_r is None else foundation.above_ground_wall_r
    # The sides share the walls equally. Their orientation hardly matters, because little sun passes an opaque wall.
    sides = _AZIMUTHS.values()
    describe = _describe_surface
    surfaces = {
        "Exterior Wall": describe([areas.walls_ft2 / 4] * 4, sides, layers=_create_mixed_wall_layers(zone)),
        "Attic Floor": describe(
            [areas.ceiling_ft2],
            layers=_adjust_layers(get_known(zone.attic.insulation_r, "attic.insulation_r"), _ATTICS, "Attic Floor"),
        ),
        "Attic Wall": describe(
            [areas.gables_ft2 / 2] * 2,
            (90, 270),
            layers=_load_layers("Attic Wall", "WoodStud", "wood siding", "Est. R-3.1"),
        ),
        "Attic Roof": describe(
            [areas.roof_ft2 / 2] * 2,
            (0, 180),
            tilt=ROOF_PITCH_DEG,
            layers=_load_layers("Attic Roof", "Pitched", "asphalt or fiberglass shingles"),
        ),
        "Interior Wall": describe([zone.floor_area_ft2], layers=_load_layers("Interior Wall")),
        "Indoor Furniture": describe([0.4 * zone.floor_area_ft2], layers=_load_layers("Indoor Furniture")),
    }
    if areas.windows_ft2:
        surfaces["Window"] = _describe_windows(areas)
    if areas.doors_ft2:
        surfaces["Door"] = describe([areas.doors_ft2], [0], layers=_load_layers("Door", insulation="R-2.1"))
    if areas.shared_wall_ft2:
        surfaces["Adjacent Wall"] = describe([areas.shared_wall_ft2], layers=_load_layers("Adjacent Wall", "WoodStud"))

    if foundation_kind is FoundationType.SLAB:
        surfaces["Floor"] = describe([zone.footprint_ft2], layers=_adjust_layers(foundation_wall_r, _SLABS, "Floor"))
    else:
        kind = _FOUNDATION_NAMES[foundation_kind]
        surfaces |= {
            "Foundation Ceiling": describe(
                [zone.footprint_ft2],
                layers=_adjust_layers(
                    get_known(foundation.floor_insulation_r, "foundation.floor_insulation_r"),
                    _FLOORS,
                    "Foundation Ceiling",
                ),
            ),
            "Foundation Floor": describe(
                [zone.footprint_ft2], layers=_load_layers("Foundation Floor", insulation="Uninsulated")
            ),
            "Foundation Wall": describe(
                [areas.foundation_wall_ft2],
                layers=_adjust_layers(foundation_wall_r, _FOUNDATION_WALLS, "Foundation Wall", kind),
            ),
            # OCHRE has no foundation wall above the ground. It treats that part as the edge of the floor framing.
            "Rim Joist": describe(
                [areas.rim_ft2 / 4] * 4,
                sides,
                layers=_adjust_layers(above_ground_r, _RIM_JOISTS, "Rim Joist", finish="wood siding"),
            ),
            "Foundation Furniture": describe([0.4 * zone.footprint_ft2], layers=_load_layers("Foundation Furniture")),
        }
    for name, surface in surfaces.items():
        surface["Exterior Zone"] = "Outdoor" if name in OUTDOOR_SURFACES else "Elsewhere"
    return surfaces


def _describe_windows(areas: SurfaceAreas) -> dict:
    """Describes all windows as one surface, with the average of their properties."""
    by_glazing, window_ft2 = areas.windows_by_glazing_ft2, areas.windows_ft2
    u_value = sum(area * _get_u_value(glazing) for glazing, area in by_glazing) / window_ft2
    solar_heat_gain = sum(area * _get_solar_heat_gain(glazing) for glazing, area in by_glazing) / window_ft2
    by_side = {side: areas.windows_by_side_ft2[side] for side in _AZIMUTHS if areas.windows_by_side_ft2[side]}
    return _describe_surface(
        by_side.values(),
        [_AZIMUTHS[side] for side in by_side],
        u_value=u_value * W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F,
        solar_heat_gain=solar_heat_gain,
        shading=_SHADING,
    )


def _get_u_value(glazing: WindowType | float | None) -> float:
    glazing = get_known(glazing, "The glazing of a window")
    return WINDOW_U_VALUES[glazing] if isinstance(glazing, WindowType) else glazing


def create_spaces(zone: Zone, air_changes_at_50_pa: float) -> dict[str, dict]:
    """Describes the volume and air leakage of the rooms, the attic and the space below the floor."""
    foundation, foundation_kind = zone.foundation, get_known(zone.foundation.kind, "foundation.kind")
    attic_height_ft = compute_attic_height(zone)
    footprint_m2 = zone.footprint_ft2 * M2_PER_FT2
    construction = {
        "Conditioned Volume (m^3)": zone.volume_ft3 * M_PER_FT**3,
        "Indoor Floor Area (m^2)": zone.floor_area_ft2 * M2_PER_FT2,
        "Ceiling Height (m)": get_known(zone.ceiling_height_ft, "ceiling_height_ft") * M_PER_FT,
        "Indoor Floors": zone.stories,
        # OCHRE spreads the leaks of a house on a vented crawlspace differently.
        "Foundation Type": "Crawlspace" if foundation_kind is FoundationType.VENTED_CRAWLSPACE else None,
    }
    spaces = {
        "Indoor": {
            "Zone Area (m^2)": construction["Indoor Floor Area (m^2)"],
            "Volume (m^3)": construction["Conditioned Volume (m^3)"],
            **_compute_infiltration(zone, construction, air_changes_at_50_pa),
        },
        "Attic": {
            "Zone Area (m^2)": footprint_m2,
            "Volume (m^3)": footprint_m2 * attic_height_ft * M_PER_FT / 2,
            "Infiltration Method": "ELA",
            "ELA (cm^2)": _ATTIC_VENT_SHARE * footprint_m2 * 1e4,
            **envelope_utils.calculate_ela_coefficients("Attic", attic_height_ft * M_PER_FT, zone.height_ft * M_PER_FT),
        },
    }
    if foundation_kind is not FoundationType.SLAB:
        floor_height_ft = get_known(foundation.floor_height_ft, "foundation.floor_height_ft")
        height_ft = floor_height_ft + get_known(foundation.depth_ft, "foundation.depth_ft")
        spaces["Foundation"] = {
            "Zone Type": _FOUNDATION_NAMES[foundation_kind],
            "Zone Area (m^2)": footprint_m2,
            "Volume (m^3)": footprint_m2 * height_ft * M_PER_FT,
            "Infiltration Method": "ACH",
            "Air Changes (1/hour)": _AIR_CHANGES_BELOW.get(foundation_kind, _USUAL_AIR_CHANGES_BELOW),
        }
    return spaces


def _compute_infiltration(zone: Zone, construction: dict, air_changes_at_50_pa: float) -> dict:
    return envelope_utils.calculate_ashrae_infiltration_params(
        {
            "HousePressure": 50,
            "BuildingAirLeakage": {"UnitofMeasure": "ACH", "AirLeakage": air_changes_at_50_pa},
            "InfiltrationHeight": zone.height_ft,
        },
        construction,
        site={},
        has_flue_or_chimney=False,
    )
