"""Simulates a house with OCHRE, the residential model of the National Renewable Energy Laboratory.

OCHRE (https://doi.org/10.1016/j.apenergy.2021.116732) divides every wall, floor and ceiling into layers that store
heat. It traces the sun through each window to the surfaces it strikes, exchanges radiation among the surfaces, and
models the attic and the basement or crawlspace as spaces of their own. This module builds such a model from each zone
of a birches.building.Building, and heats it with the equipment models of this package or with a stove.

  Site                   Weather and position, for OCHRE.
  ZoneSimulation         One zone, stepped through the weather with heat from any source.
  HouseSimulation        All zones, with heaters that follow the thermostats.
  compute_zone_loss      The steady heat loss of a zone, by part.
  compute_buildings_ua   The same per degree, for all zones of one or many buildings.
  compute_zone_response  The heat loss of a zone, and how its temperature responds to heat.

Typical usage example:

  site = Site.from_weather(hours, latitude=44.32, longitude=-69.8)
  house = HouseSimulation(building, site, start, end, heaters=[(HeatPump(24_000), [0])])
  result = house.run_hours(setting_f=np.full((1, 24), 68.0))

Zones exchange no heat with each other. Walls get layers for their studs, insulation and foam. For the other surfaces,
the insulation of OCHRE's assemblies is adjusted to the value given.

OCHRE works in metric units. They stay inside this module.
"""

import contextlib
import datetime
import functools
import importlib.util
import math
import pathlib
import sys
import tempfile
import types
from typing import NamedTuple

import numpy as np


@contextlib.contextmanager
def _replace_missing_tkinter():
    """Lets OCHRE be imported without tkinter, which it needs only for windows that nobody opens here.

    The substitute is removed again, because other libraries take any module of that name for the real one.
    """
    if importlib.util.find_spec("tkinter") is not None:
        yield
        return
    names = ("tkinter", "tkinter.filedialog")
    for name in names:
        sys.modules[name] = types.ModuleType(name)
    sys.modules["tkinter"].filedialog = sys.modules["tkinter.filedialog"]
    try:
        yield
    finally:
        for name in names:
            del sys.modules[name]


try:
    import pandas as pd
    import pvlib

    with _replace_missing_tkinter():
        from ochre.Models import Envelope
        from ochre.utils import envelope as ochre_envelope
        from ochre.utils.base import load_csv
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        f"Simulating a house needs {error.name}, which is not installed. Install this package with its 'house' extra, "
        "on Python 3.11 or 3.12.",
        name=error.name,
    ) from error

from birches.building import WINDOW_U_VALUES, Building, FoundationType, OpeningType, Side, WindowType, Zone
from birches.checks import check_finite, check_not_negative, check_positive, check_share
from birches.heater import Heater, OperatingPoint
from birches.parallel import run_in_parallel

# Conditions of a typical winter day in Maine, for the steady heat loss.
OUTDOOR_TEMP_F = 25.0
WIND_MPH = 7.0
HELD_ROOM_TEMP_F = 68.0

# Hours that the heat of the season needs to settle in the walls, before a simulation can be trusted.
WARMUP_H = 21 * 24

_M_PER_FT = 0.3048
_M2_PER_FT2 = _M_PER_FT**2
_W_PER_BTU_PER_H = 0.293071
_U_METRIC_PER_US = 5.678
_M_PER_S_PER_MPH = 0.44704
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

# ASSUMED: pitch of the roof, and the vents of the attic over its floor area.
_ROOF_PITCH_DEG = 35.0
_ATTIC_VENT_SHARE = 1 / 300
# ASSUMED: air changes per hour below the floor.
_AIR_CHANGES_BELOW = {FoundationType.VENTED_CRAWLSPACE: 2.0, FoundationType.HEATED_BASEMENT: 0.1}
_USUAL_AIR_CHANGES_BELOW = 0.3
# Share of the heat that goes to a heated basement, as OCHRE assumes.
_BASEMENT_HEAT_SHARE = 0.2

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

# Surfaces that the sun can reach.
_OUTDOOR_SURFACES = ("Exterior Wall", "Window", "Door", "Attic Wall", "Attic Roof", "Rim Joist")
# Columns that Site.from_weather needs.
WEATHER_COLUMNS = ("outdoor_temp_f", "wind_mph", "relative_humidity_percent", "cloud_share")
_SUN_COLUMNS = ("GHI (W/m^2)", "DNI (W/m^2)", "DHI (W/m^2)")


class Site(NamedTuple):
    """Weather and position of the house.

    Attributes:
        weather: Hourly metric weather with the names that OCHRE expects. The index is in UTC.
        location: Latitude, longitude and the averages that OCHRE uses for the films of air on surfaces.
    """

    weather: pd.DataFrame
    location: dict

    @classmethod
    def from_weather(cls, hours: pd.DataFrame, latitude: float, longitude: float) -> "Site":
        """Turns hourly observations into weather for OCHRE.

        The sun and the sky are estimated from the cloud cover, because weather stations rarely measure them. The
        clear-sky strength and its dimming by clouds are those of Kasten and Czeplak, and the split into direct and
        diffuse light is that of Erbs. The sky temperature is that of EnergyPlus.

        Args:
            hours (pd.DataFrame): Hourly weather with the columns outdoor_temp_f, wind_mph, relative_humidity_percent
                and cloud_share, the share of the sky that is covered. The soil temperature follows from the seasons in
                it, so a year or more is best. If the sun was measured, sun_global_w_per_m2, sun_direct_w_per_m2 and
                sun_diffuse_w_per_m2 replace the estimate.
            latitude (float): Latitude in degrees.
            longitude (float): Longitude in degrees.

        Returns:
            Site: Weather in the form that OCHRE reads.
        """
        table = hours[list(WEATHER_COLUMNS)].interpolate(limit_direction="both")
        temp_c = (table["outdoor_temp_f"] - 32) / 1.8
        sun = pvlib.solarposition.get_solarposition(table.index + pd.Timedelta(minutes=30), latitude, longitude)
        sun.index = table.index
        clear = np.clip(910 * np.sin(np.radians(sun["apparent_elevation"])) - 30, 0, None)
        if "sun_global_w_per_m2" in hours:
            global_w = hours["sun_global_w_per_m2"]
            split = {"dni": hours["sun_direct_w_per_m2"], "dhi": hours["sun_diffuse_w_per_m2"]}
        else:
            global_w = clear * (1 - 0.75 * table["cloud_share"] ** 3.4)
            split = pvlib.irradiance.erbs(global_w, sun["zenith"], table.index)

        # Magnus formula for the pressure of water vapor.
        vapor_pa = table["relative_humidity_percent"] / 100 * 610.94 * np.exp(17.625 * temp_c / (temp_c + 243.04))
        ratio = np.log(vapor_pa.clip(lower=1) / 610.94)
        dew_point_k = 243.04 * ratio / (17.625 - ratio) + 273.15
        tenths = 10 * table["cloud_share"]
        cloudiness = 1 + 0.0224 * tenths - 0.0035 * tenths**2 + 0.00028 * tenths**3
        emissivity = (0.787 + 0.764 * np.log(dew_point_k / 273.15)) * cloudiness

        weather = pd.DataFrame(
            {
                "Ambient Dry Bulb (C)": temp_c,
                "Ambient Humidity Ratio (-)": 0.622 * vapor_pa / (101325 - vapor_pa),
                "Ambient Pressure (kPa)": 101.325,
                "Wind Speed (m/s)": table["wind_mph"] * _M_PER_S_PER_MPH,
                "Sky Temperature (C)": emissivity.clip(upper=1) ** 0.25 * (temp_c + 273.15) - 273.15,
                "GHI (W/m^2)": global_w,
                "DNI (W/m^2)": split["dni"],
                "DHI (W/m^2)": split["dhi"],
                "Ground Temperature (C)": (_compute_ground_temp_f(table["outdoor_temp_f"]) - 32) / 1.8,
            }
        )
        return cls(weather, _create_location(weather, latitude, longitude))

    @classmethod
    def from_constant_weather(cls, outdoor_temp_f: float, wind_mph: float = WIND_MPH, hour_count: int = 500) -> "Site":
        """Creates unchanging weather without sun, with the soil and the sky as warm as the air.

        Args:
            outdoor_temp_f (float): Outdoor temperature.
            wind_mph (float): Wind speed.
            hour_count (int): Hours of weather to create.

        Returns:
            Site: Weather in the form that OCHRE reads.
        """
        temp_c = (outdoor_temp_f - 32) / 1.8
        values = {
            "Ambient Dry Bulb (C)": temp_c,
            "Ambient Humidity Ratio (-)": 0.002,
            "Ambient Pressure (kPa)": 101.325,
            "Wind Speed (m/s)": wind_mph * _M_PER_S_PER_MPH,
            "Sky Temperature (C)": temp_c,
            "Ground Temperature (C)": temp_c,
        } | dict.fromkeys(_SUN_COLUMNS, 0.0)
        weather = pd.DataFrame(values, index=pd.date_range("2025-01-01", periods=hour_count, freq="h", tz="UTC"))
        return cls(weather, _create_location(weather, 45.0, -70.0))


def _create_location(weather: pd.DataFrame, latitude: float, longitude: float) -> dict:
    means = weather.mean()
    return {
        "latitude": latitude,
        "longitude": longitude,
        "Average Wind Speed (m/s)": float(means["Wind Speed (m/s)"]),
        "Average Ambient Temperature (C)": float(means["Ambient Dry Bulb (C)"]),
        "Average Ground Temperature (C)": float(means["Ground Temperature (C)"]),
    }


def _compute_ground_temp_f(temps_f: pd.Series) -> np.ndarray:
    """Computes the temperature of the soil with the correlation of DOE-2 that OCHRE uses, but without monthly steps."""
    monthly = temps_f.groupby(temps_f.index.month).mean()
    swing_f = (monthly.max() - monthly.min()) / 2
    beta = math.sqrt(math.pi / (8760 * 0.025)) * 10
    x = math.exp(-beta)
    damping = math.sqrt((x**2 - 2 * x * math.cos(beta) + 1) / (2 * beta**2))
    z = (1 - x * (math.cos(beta) + math.sin(beta))) / (1 - x * (math.cos(beta) - math.sin(beta)))
    phase = 2 * np.pi / 365 * temps_f.index.day_of_year.to_numpy() - 0.6 - math.atan(z)
    return monthly.mean() - swing_f * damping * np.cos(phase)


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
        _Layer(resistance * _U_METRIC_PER_US, capacity)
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


def _write_library(surfaces: dict[str, dict], folder: pathlib.Path) -> dict[str, str]:
    """Writes the layers of the surfaces as a library that holds nothing else, and returns OCHRE's names for its files.

    This is how OCHRE accepts assemblies that its own library lacks.
    """
    layers = [(name, layer) for name, surface in surfaces.items() for layer in surface.get("Layers", ())]
    materials = pd.DataFrame(
        {
            "Boundary Name": [name for name, _ in layers],
            "Boundary Type": "custom",
            _RESISTANCE: [layer.insulation_r / _U_METRIC_PER_US for _, layer in layers],
            _CAPACITY: [layer.capacity_kj_per_m2_k for _, layer in layers],
        }
    )
    totals = materials.groupby("Boundary Name", as_index=False)[_RESISTANCE].sum()
    assemblies = pd.DataFrame(
        {
            "Boundary Name": totals["Boundary Name"],
            "Boundary Type": "custom",
            "Assembly R Value": totals[_RESISTANCE] * _U_METRIC_PER_US,
        }
    )
    files = {"boundary_types_file": assemblies, "materials_file": materials}
    for name, table in files.items():
        table.to_csv(folder / f"{name}.csv", index=False)
    return {name: str(folder / f"{name}.csv") for name in files}


def _describe_surface(areas_ft2, azimuths=None, **properties) -> dict:
    surface = {"Area (m^2)": [area * _M2_PER_FT2 for area in areas_ft2]}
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


def _get_solar_heat_gain(glazing: WindowType | float) -> float:
    if isinstance(glazing, WindowType):
        return _SOLAR_HEAT_GAIN[glazing]
    return _SOLAR_HEAT_GAIN[WindowType.DOUBLE_LOW_E if glazing < _COATED_BELOW_U else WindowType.DOUBLE]


def _create_boundaries(zone: Zone) -> dict[str, dict]:
    """Lists the surfaces of a zone, each with its layers."""
    foundation = zone.foundation
    windows = [(item, item.glazing or zone.glazing) for item in zone.heated_openings if item.kind is OpeningType.WINDOW]
    door_ft2 = sum(item.area_ft2 for item in zone.heated_openings if item.kind is OpeningType.DOOR)
    unlisted_ft2 = zone.unlisted_windows.share_of_walls * zone.gross_wall_area_ft2
    # Windows whose side is unknown count as spread over all sides.
    spread_ft2 = unlisted_ft2 + sum(item.area_ft2 for item, _ in windows if item.side is None)
    by_side = dict.fromkeys(_AZIMUTHS, spread_ft2 / 4)
    for item, _ in windows:
        if item.side is not None:
            by_side[item.side] += item.area_ft2
    window_ft2 = sum(by_side.values())
    wall_ft2 = zone.gross_wall_area_ft2 - door_ft2 - window_ft2
    if wall_ft2 <= 0:
        raise ValueError(f"The windows and doors of the {zone.name} are larger than its walls.")

    width_ft = min(zone.width_ft, zone.length_ft)
    gable_ft2 = (width_ft / 2) ** 2 * math.tan(math.radians(_ROOF_PITCH_DEG))
    roof_ft2 = zone.footprint_ft2 / math.cos(math.radians(_ROOF_PITCH_DEG))
    # The sides share the walls equally. Their orientation hardly matters, because little sun passes an opaque wall.
    sides = _AZIMUTHS.values()
    describe = _describe_surface
    walls = zone.walls
    surfaces = {
        "Exterior Wall": describe(
            [wall_ft2 / 4] * 4,
            sides,
            layers=_create_wall_layers(walls.cavity_r, walls.stud_depth_in, walls.foam_board_r),
        ),
        "Attic Floor": describe(
            [zone.footprint_ft2], layers=_adjust_layers(zone.attic.insulation_r, _ATTICS, "Attic Floor")
        ),
        "Attic Wall": describe(
            [gable_ft2] * 2, (90, 270), layers=_load_layers("Attic Wall", "WoodStud", "wood siding", "Est. R-3.1")
        ),
        "Attic Roof": describe(
            [roof_ft2 / 2] * 2,
            (0, 180),
            tilt=_ROOF_PITCH_DEG,
            layers=_load_layers("Attic Roof", "Pitched", "asphalt or fiberglass shingles"),
        ),
        "Interior Wall": describe([zone.floor_area_ft2], layers=_load_layers("Interior Wall")),
        "Indoor Furniture": describe([0.4 * zone.floor_area_ft2], layers=_load_layers("Indoor Furniture")),
    }
    if window_ft2:
        weighted = [(item.area_ft2, glazing) for item, glazing in windows]
        if unlisted_ft2:
            weighted.append((unlisted_ft2, zone.glazing))
        u_value = sum(area * _get_u_value(glazing) for area, glazing in weighted) / window_ft2
        solar_heat_gain = sum(area * _get_solar_heat_gain(glazing) for area, glazing in weighted) / window_ft2
        used = {side: area for side, area in by_side.items() if area}
        surfaces["Window"] = describe(
            used.values(),
            [_AZIMUTHS[side] for side in used],
            u_value=u_value * _U_METRIC_PER_US,
            solar_heat_gain=solar_heat_gain,
            shading=_SHADING,
        )
    if door_ft2:
        surfaces["Door"] = describe([door_ft2], [0], layers=_load_layers("Door", insulation="R-2.1"))
    if zone.shared_wall_ft:
        neighbor_ft2 = zone.shared_wall_ft * zone.height_ft - zone.wall_above_neighbor_ft2
        surfaces["Adjacent Wall"] = describe([neighbor_ft2], layers=_load_layers("Adjacent Wall", "WoodStud"))

    if foundation.kind is FoundationType.SLAB:
        surfaces["Floor"] = describe([zone.footprint_ft2], layers=_adjust_layers(foundation.wall_r, _SLABS, "Floor"))
    else:
        kind = _FOUNDATION_NAMES[foundation.kind]
        surfaces |= {
            "Foundation Ceiling": describe(
                [zone.footprint_ft2],
                layers=_adjust_layers(foundation.floor_insulation_r, _FLOORS, "Foundation Ceiling"),
            ),
            "Foundation Floor": describe(
                [zone.footprint_ft2], layers=_load_layers("Foundation Floor", insulation="Uninsulated")
            ),
            "Foundation Wall": describe(
                [zone.exposed_perimeter_ft * foundation.depth_ft],
                layers=_adjust_layers(foundation.wall_r, _FOUNDATION_WALLS, "Foundation Wall", kind),
            ),
            # OCHRE has no foundation wall above the ground. It treats that part as the edge of the floor framing.
            "Rim Joist": describe(
                [zone.exposed_perimeter_ft * foundation.floor_height_ft / 4] * 4,
                sides,
                layers=_adjust_layers(foundation.wall_r, _RIM_JOISTS, "Rim Joist", finish="wood siding"),
            ),
            "Foundation Furniture": describe([0.4 * zone.footprint_ft2], layers=_load_layers("Foundation Furniture")),
        }
    for name, surface in surfaces.items():
        surface["Exterior Zone"] = "Outdoor" if name in _OUTDOOR_SURFACES else "Elsewhere"
    return surfaces


def _get_u_value(glazing: WindowType | float) -> float:
    return WINDOW_U_VALUES[glazing] if isinstance(glazing, WindowType) else glazing


def _create_spaces(zone: Zone, air_changes_at_50_pa: float) -> dict[str, dict]:
    """Describes the volume and air leakage of the rooms, the attic and the space below the floor."""
    foundation = zone.foundation
    width_ft = min(zone.width_ft, zone.length_ft)
    attic_height_ft = width_ft / 2 * math.tan(math.radians(_ROOF_PITCH_DEG))
    footprint_m2 = zone.footprint_ft2 * _M2_PER_FT2
    construction = {
        "Conditioned Volume (m^3)": zone.volume_ft3 * _M_PER_FT**3,
        "Indoor Floor Area (m^2)": zone.floor_area_ft2 * _M2_PER_FT2,
        "Ceiling Height (m)": zone.ceiling_height_ft * _M_PER_FT,
        "Indoor Floors": zone.stories,
        # OCHRE spreads the leaks of a house on a vented crawlspace differently.
        "Foundation Type": "Crawlspace" if foundation.kind is FoundationType.VENTED_CRAWLSPACE else None,
    }
    spaces = {
        "Indoor": {
            "Zone Area (m^2)": construction["Indoor Floor Area (m^2)"],
            "Volume (m^3)": construction["Conditioned Volume (m^3)"],
            **_compute_infiltration(zone, construction, air_changes_at_50_pa),
        },
        "Attic": {
            "Zone Area (m^2)": footprint_m2,
            "Volume (m^3)": footprint_m2 * attic_height_ft * _M_PER_FT / 2,
            "Infiltration Method": "ELA",
            "ELA (cm^2)": _ATTIC_VENT_SHARE * footprint_m2 * 1e4,
            **ochre_envelope.calculate_ela_coefficients(
                "Attic", attic_height_ft * _M_PER_FT, zone.height_ft * _M_PER_FT
            ),
        },
    }
    if foundation.kind is not FoundationType.SLAB:
        spaces["Foundation"] = {
            "Zone Type": _FOUNDATION_NAMES[foundation.kind],
            "Zone Area (m^2)": footprint_m2,
            "Volume (m^3)": footprint_m2 * (foundation.floor_height_ft + foundation.depth_ft) * _M_PER_FT,
            "Infiltration Method": "ACH",
            "Air Changes (1/hour)": _AIR_CHANGES_BELOW.get(foundation.kind, _USUAL_AIR_CHANGES_BELOW),
        }
    return spaces


def _compute_infiltration(zone: Zone, construction: dict, air_changes_at_50_pa: float) -> dict:
    return ochre_envelope.calculate_ashrae_infiltration_params(
        {
            "HousePressure": 50,
            "BuildingAirLeakage": {"UnitofMeasure": "ACH", "AirLeakage": air_changes_at_50_pa},
            "InfiltrationHeight": zone.height_ft,
        },
        construction,
        site={},
        has_flue_or_chimney=False,
    )


class ZoneSimulation:
    """A zone that is stepped through the weather hour by hour.

    Each hour has two halves. begin_hour() takes the gains and says how much heat the thermostat asks for. end_hour()
    takes the heat that the equipment delivers. A single run_hour() does both for equipment of any size.

    Attributes:
        index: Start of each hour.
        room_temp_f: Current temperature of the rooms.
    """

    def __init__(self, zone: Zone, air_changes_at_50_pa: float, site: Site, start=None, end=None):
        """Creates the zone in balance with the weather at the start, at the usual room temperature.

        Args:
            zone: The zone.
            air_changes_at_50_pa: Its air leakage, such as from Building.compute_air_changes().
            site: Its weather.
            start: First hour, or None for that of the weather.
            end: Last hour, or None for that of the weather.

        Raises:
            ValueError: Something about the zone is unknown, or the weather has no hours or lacks values.
        """
        if unknowns := zone.list_unknowns():
            raise ValueError(f"These attributes of the {zone.name} are unknown: " + ", ".join(unknowns))
        boundaries = _create_boundaries(zone)
        weather = site.weather.loc[start:end]
        self.index = weather.index
        if self.index.empty:
            raise ValueError("The weather has no hours between the start and the end.")
        check_finite(weather=weather)
        self._hours_left = len(self.index)
        weather = weather.tz_localize(None)
        if (weather[list(_SUN_COLUMNS)] > 0).any(axis=None):
            weather = ochre_envelope.calculate_solar_irradiance(weather, "UTC", site.location, boundaries, verbosity=1)
        else:
            dark = {f"{name} Irradiance (W)": 0.0 for name in boundaries if name in _OUTDOOR_SURFACES}
            weather = weather.assign(**dark)
        # People are part of the gains given to begin_hour.
        weather["Occupancy (Persons)"] = 0.0
        # OCHRE leaves out the last hour that it is given.
        weather = pd.concat([weather, weather.iloc[-1:]])
        # OCHRE cannot simulate across New Year's Day, and once the sun is known, the date no longer matters.
        weather.index = pd.date_range("2001-01-01", periods=len(weather), freq="h")
        with tempfile.TemporaryDirectory() as folder:
            self._envelope = Envelope(
                zones=_create_spaces(zone, air_changes_at_50_pa),
                boundaries=boundaries,
                location=site.location,
                schedule=weather,
                initial_schedule=weather.iloc[0].to_dict(),
                initial_temp_setpoint=(HELD_ROOM_TEMP_F - 32) / 1.8,
                start_time=weather.index[0].to_pydatetime(),
                time_res=datetime.timedelta(hours=1),
                duration=datetime.timedelta(hours=len(weather) - 1),
                save_results=False,
                main_sim_name="house",
                verbosity=0,
                **_write_library(boundaries, pathlib.Path(folder)),
            )
        self._rooms = self._envelope.indoor_zone
        self._rooms.open_window_area = None  # Nobody opens a window.
        self._basement = (
            self._envelope.zones.get("Foundation") if (zone.foundation.kind is FoundationType.HEATED_BASEMENT) else None
        )
        self.room_temp_f = HELD_ROOM_TEMP_F

    @property
    def has_heated_basement(self) -> bool:
        """Whether part of the heat goes to a basement."""
        return self._basement is not None

    def begin_hour(
        self,
        setting_f: float = HELD_ROOM_TEMP_F,
        gain_btu_per_h: float = 0.0,
        stove_btu_per_h: float = 0.0,
        radiant_share: float = 0.5,
    ) -> float:
        """Starts an hour, and computes the heat that a perfect thermostat asks for during it.

        Args:
            setting_f (float): Setting of the thermostat.
            gain_btu_per_h (float): Heat from people and appliances, given to the air.
            stove_btu_per_h (float): Heat from a stove.
            radiant_share (float): Share of the stove heat that is radiated to the walls, floor and furniture.

        Returns:
            float: Heat in Btu/h that brings the rooms to the setting by the end of the hour. Zero if they need none.

        Raises:
            ValueError: The weather has no more hours.
        """
        if not self._hours_left:
            raise ValueError(f"The weather ends after {len(self.index)} hours.")
        self._hours_left -= 1
        envelope, rooms = self._envelope, self._rooms
        envelope.update_inputs()
        inputs = envelope.inputs_init
        radiant_w = stove_btu_per_h * radiant_share * _W_PER_BTU_PER_H
        inputs[rooms.h_idx] += (gain_btu_per_h + stove_btu_per_h) * _W_PER_BTU_PER_H - radiant_w
        if radiant_w:
            # As OCHRE does for sunlight: each surface absorbs its share, and passes part of it on to the air.
            for surface in rooms.surfaces:
                absorbed_w = radiant_w * surface.window_view_factor
                if surface.h_idx is not None and surface.t_idx is not None:
                    inputs[surface.h_idx] += absorbed_w * surface.radiation_frac
                    absorbed_w *= 1 - surface.radiation_frac
                inputs[rooms.h_idx] += absorbed_w
        target_c = (setting_f - 32) / 1.8
        if self._basement:
            shares = {rooms.h_idx: 1 - _BASEMENT_HEAT_SHARE, self._basement.h_idx: _BASEMENT_HEAT_SHARE}
            needed_w = envelope.solve_for_inputs(rooms.t_idx, list(shares), target_c, u_ratios=list(shares.values()))
        else:
            needed_w = envelope.solve_for_inputs(rooms.t_idx, [rooms.h_idx], target_c)
        return max(0.0, float(needed_w) / _W_PER_BTU_PER_H)

    def end_hour(self, heat_btu_per_h: float) -> float:
        """Ends the hour with the given heat.

        Args:
            heat_btu_per_h (float): Average heat from the equipment during the hour.

        Returns:
            float: Temperature of the rooms at the end of the hour, in F.
        """
        heat_w = heat_btu_per_h * _W_PER_BTU_PER_H
        if self._basement:
            self._basement.hvac_sens_gain = _BASEMENT_HEAT_SHARE * heat_w
            heat_w *= 1 - _BASEMENT_HEAT_SHARE
        self._rooms.hvac_sens_gain = heat_w
        self._envelope.update_model()
        self._envelope.update_results()
        self.room_temp_f = float(self._rooms.temperature) * 1.8 + 32
        return self.room_temp_f

    def run_hour(
        self,
        heat_btu_per_h: float | None = None,
        *,
        setting_f: float = HELD_ROOM_TEMP_F,
        gain_btu_per_h: float = 0.0,
        stove_btu_per_h: float = 0.0,
        radiant_share: float = 0.5,
    ) -> float:
        """Advances one hour.

        Args:
            heat_btu_per_h (float | None): Heat to supply. None supplies all that the thermostat asks for.
            setting_f (float): Setting of the thermostat.
            gain_btu_per_h (float): Heat from people and appliances, given to the air.
            stove_btu_per_h (float): Heat from a stove.
            radiant_share (float): Share of the stove heat that is radiated to the walls, floor and furniture.

        Returns:
            float: Heat supplied, in Btu/h.
        """
        needed = self.begin_hour(setting_f, gain_btu_per_h, stove_btu_per_h, radiant_share)
        heat = needed if heat_btu_per_h is None else heat_btu_per_h
        self.end_hour(heat)
        return heat

    def run_until_steady(self) -> float:
        """Brings the zone at 68 F in balance with the current weather.

        Within an hour OCHRE's equations are linear, so its steady state can be solved for. Radiation and air leakage
        depend on that state, so the hour is repeated until nothing changes.

        Returns:
            float: Heat in Btu/h that holds the zone there.
        """
        envelope, rooms = self._envelope, self._rooms
        heat_share = np.zeros(envelope.nu)
        heat_share[rooms.h_idx] = 1.0
        if self._basement:
            heat_share[rooms.h_idx], heat_share[self._basement.h_idx] = 1 - _BASEMENT_HEAT_SHARE, _BASEMENT_HEAT_SHARE
        # states = A states + B (inputs + extra heat), with the room at 68 F
        count = len(envelope.states)
        system = np.zeros((count + 1, count + 1))
        system[:count, :count] = np.eye(count) - envelope.A
        system[:count, count] = -envelope.B @ heat_share
        system[count, :count] = envelope.C[rooms.t_idx]
        heat = 0.0
        for _ in range(_SETTLING_STEPS):
            heat = self.run_hour()
            target = np.append(envelope.B @ envelope.inputs, (HELD_ROOM_TEMP_F - 32) / 1.8)
            # Halfway, because the attic of a wide house without insulation would otherwise swing ever more.
            envelope.next_states = (envelope.states + np.linalg.solve(system, target)[:count]) / 2
            envelope.next_outputs = envelope.C @ envelope.next_states + envelope.D @ envelope.inputs
            envelope.update_results()
        for _ in range(2):
            heat = self.run_hour()
        return heat

    def compute_air_leakage(self) -> float:
        """Computes the heat lost with leaking air in the last hour.

        Returns:
            float: Heat loss in Btu/h.
        """
        return -float(self._rooms.inf_heat) / _W_PER_BTU_PER_H

    def compute_conduction(self) -> dict[str, float]:
        """Computes the heat that flows from the rooms into the inner layers of each surface.

        Returns:
            dict[str, float]: Heat flow in Btu/h, by OCHRE's name of the surface.
        """
        states = self._envelope.get_states()
        flows = {}
        for surface in self._envelope.boundaries:
            if surface.int_zone_label == self._rooms.label and len(surface.all_nodes) > 1:
                inner, outer = surface.all_nodes[-1], surface.all_nodes[-2]
                if (outer, inner) in surface.resistors:
                    heat_w = (states[f"T_{inner}"] - states[f"T_{outer}"]) / surface.resistors[(outer, inner)]
                    flows[surface.name] = float(heat_w) / _W_PER_BTU_PER_H
        return flows


class ZoneLoss(NamedTuple):
    """Steady heat loss of a zone, by part.

    Attributes:
        walls_btu_per_h: Heat lost through the walls.
        ceilings_btu_per_h: Heat lost to the attic.
        openings_btu_per_h: Heat lost through windows and doors.
        foundation_btu_per_h: Heat lost to the basement, the crawlspace or the slab.
        air_leakage_btu_per_h: Heat lost with leaking air.
    """

    walls_btu_per_h: float
    ceilings_btu_per_h: float
    openings_btu_per_h: float
    foundation_btu_per_h: float
    air_leakage_btu_per_h: float

    @property
    def total_btu_per_h(self) -> float:
        """Heat lost through all parts."""
        return sum(self)


class ZoneResponse(NamedTuple):
    """How a zone behaves around its steady state on a cold day without sun.

    The response functions are changes of the room temperature at the end of each hour, per Btu/h supplied during the
    first hour alone. The response to heat over many hours is the sum of such responses, because the house is nearly
    linear.

    Attributes:
        loss: Heat loss by part.
        heat_response_f: Response to heat given to the air.
        stove_response_f: Response to heat from a stove.
    """

    loss: ZoneLoss
    heat_response_f: np.ndarray
    stove_response_f: np.ndarray


# Surfaces that make up each part of the heat loss.
_PARTS = {
    "Exterior Wall": "walls",
    "Attic Floor": "ceilings",
    "Foundation Ceiling": "foundation",
    "Floor": "foundation",
}
PARTS = tuple(name.removesuffix("_btu_per_h") for name in ZoneLoss._fields)

_SETTLING_STEPS = 12
# Losses that were computed before, in this process or in another. Zones cannot change, so theirs do not either.
_known_losses: dict[tuple, ZoneLoss] = {}
_MAX_KNOWN_LOSSES = 4096
# Fewer zones than this are simulated sooner than another process starts.
_MANY_ZONES = 20
# Large enough to rise above rounding, and small enough for the house to stay nearly linear.
_PULSE_BTU_PER_H = 10_000.0
RESPONSE_H = 72

# Room temperatures at which the most heat of each heater is computed. Interpolating between them is off by about
# 0.1% and much faster than asking the heater anew in every hour.
_INLET_TEMPS_F = np.arange(40.0, 91.0, 10.0)


def _settle(zone: Zone, air_changes_at_50_pa: float, site: Site) -> tuple[ZoneSimulation, float]:
    simulation = ZoneSimulation(zone, air_changes_at_50_pa, site)
    return simulation, simulation.run_until_steady()


def compute_zone_loss(
    zone: Zone, air_changes_at_50_pa: float, outdoor_temp_f: float = OUTDOOR_TEMP_F, wind_mph: float = WIND_MPH
) -> ZoneLoss:
    """Computes the steady heat loss of a zone at 68 F by part. The soil is as cold as the air.

    Args:
        zone (Zone): The zone.
        air_changes_at_50_pa (float): Its air leakage, such as from Building.compute_air_changes().
        outdoor_temp_f (float): Outdoor temperature.
        wind_mph (float): Wind speed.

    Returns:
        ZoneLoss: The heat loss of each part. It is remembered, so asking for the same one again takes no time.

    Raises:
        ValueError: Something about the zone is unknown.
    """
    case = (zone, air_changes_at_50_pa, outdoor_temp_f, wind_mph)
    if case not in _known_losses:
        _remember_loss(case, _simulate_loss(*case))
    return _known_losses[case]


def _remember_loss(case: tuple, loss: ZoneLoss) -> None:
    _known_losses[case] = loss
    if len(_known_losses) > _MAX_KNOWN_LOSSES:
        _known_losses.pop(next(iter(_known_losses)))


def _simulate_loss(zone: Zone, air_changes_at_50_pa: float, outdoor_temp_f: float, wind_mph: float) -> ZoneLoss:
    site = Site.from_constant_weather(outdoor_temp_f, wind_mph, _SETTLING_STEPS + 3)
    simulation, heat = _settle(zone, air_changes_at_50_pa, site)
    return _divide_loss(simulation, heat)


def _divide_loss(simulation: ZoneSimulation, heat_btu_per_h: float) -> ZoneLoss:
    losses = dict.fromkeys(PARTS, 0.0) | {"air_leakage": simulation.compute_air_leakage()}
    if simulation.has_heated_basement:
        losses["foundation"] = _BASEMENT_HEAT_SHARE * heat_btu_per_h
    for name, flow in simulation.compute_conduction().items():
        if name in _PARTS:
            losses[_PARTS[name]] += flow
    # OCHRE's windows have no layers, so theirs is found by difference.
    losses["openings"] = heat_btu_per_h - sum(losses.values())
    return ZoneLoss(**{f"{part}_btu_per_h": float(loss) for part, loss in losses.items()})


@functools.lru_cache(maxsize=256)
def compute_zone_response(zone: Zone, air_changes_at_50_pa: float, radiant_share: float = 0.5) -> ZoneResponse:
    """Computes the heat loss of a zone and its responses to heat.

    Args:
        zone (Zone): The zone.
        air_changes_at_50_pa (float): Its air leakage, such as from Building.compute_air_changes().
        radiant_share (float): Share of the stove heat that is radiated to the walls, floor and furniture.

    Returns:
        ZoneResponse: The heat loss and the responses, whose arrays cannot be changed because later callers get the same
        ones.

    Raises:
        ValueError: Something about the zone is unknown.
    """
    site = Site.from_constant_weather(OUTDOOR_TEMP_F, WIND_MPH, _SETTLING_STEPS + RESPONSE_H + 3)
    histories = []
    for heat_pulse, stove_pulse in ((0.0, 0.0), (_PULSE_BTU_PER_H, 0.0), (0.0, _PULSE_BTU_PER_H)):
        simulation, heat = _settle(zone, air_changes_at_50_pa, site)
        loss = _divide_loss(simulation, heat)
        temps_f = []
        for hour in range(RESPONSE_H):
            simulation.run_hour(
                heat + (heat_pulse if hour == 0 else 0.0),
                stove_btu_per_h=stove_pulse if hour == 0 else 0.0,
                radiant_share=radiant_share,
            )
            temps_f.append(simulation.room_temp_f)
        histories.append(np.array(temps_f))
    undisturbed, *disturbed = histories
    responses = [(history - undisturbed) / _PULSE_BTU_PER_H for history in disturbed]
    for response in responses:
        response.setflags(write=False)
    return ZoneResponse(loss, *responses)


def compute_buildings_ua(buildings: list[Building]) -> np.ndarray:
    """Computes the steady heat loss of many buildings with equally many zones, in Btu/h per F.

    Args:
        buildings (list[Building]): The buildings.

    Returns:
        np.ndarray: An array with one row for each building, then one for each zone, and one column for each of PARTS.
    """
    cases = [
        [(zone, house.compute_air_changes(zone), OUTDOOR_TEMP_F, WIND_MPH) for zone in house.zones]
        for house in buildings
    ]
    losses = {case: _known_losses.get(case) for zones in cases for case in zones}
    new = [case for case, loss in losses.items() if loss is None]
    simulated = (
        [_simulate_loss(*case) for case in new]
        if len(new) < _MANY_ZONES
        else run_in_parallel(_simulate_loss, new, chunk_size=8)
    )
    for case, loss in zip(new, simulated, strict=True):
        losses[case] = loss
        _remember_loss(case, loss)
    return np.array([[losses[case] for case in zones] for zones in cases]) / (HELD_ROOM_TEMP_F - OUTDOOR_TEMP_F)


class HouseResult(NamedTuple):
    """What happened in the house. Arrays have one column for each hour, and one row for each zone or heater.

    Attributes:
        heat_btu_per_h: Heat that each zone received from the heaters.
        room_temp_f: Temperature of each zone at the end of each hour.
        unmet_load_btu_per_h: Heat that the thermostat of each zone asked for in vain.
        equipment: Performance of the heaters at the heat that each supplied, one row for each heater.
    """

    heat_btu_per_h: np.ndarray
    room_temp_f: np.ndarray
    unmet_load_btu_per_h: np.ndarray
    equipment: OperatingPoint


class HouseSimulation:
    """All zones of a house, heated by equipment that follows the thermostats.

    Attributes:
        index: Start of each hour.
    """

    def __init__(
        self,
        building: Building,
        site: Site,
        start=None,
        end=None,
        heaters: list[tuple[Heater, list[int]]] | None = None,
        gains_btu_per_h: list[float] | None = None,
        sizes: list[float] | None = None,
    ):
        """Creates the house. Every attribute of the building must be known.

        Args:
            building: The house.
            site: Its weather.
            start: First hour, or None for that of the weather.
            end: Last hour, or None for that of the weather.
            heaters: Heaters, each with the indices of the zones it heats. Where several heat the same zone, the first
                in the list supplies what it can and the next ones the rest, as a heat pump and its backup do. A zone
                without a heater gets no heat. None delivers all the heat that the thermostats ask for.
            gains_btu_per_h: Heat from people and appliances in each zone.
            sizes: Heat loss of each zone relative to that of its description, such as a value derived from the meter. A
                zone of twice the size loses, stores and needs twice as much heat.

        Raises:
            ValueError: Something about the building is unknown, a heater names a zone that does not exist, or there is
                not one gain and one size for each zone.
        """
        if unknowns := building.list_unknowns():
            raise ValueError("These attributes are unknown: " + "; ".join(unknowns))
        count = len(building.zones)
        if not count:
            raise ValueError("The building has no zones.")
        self._gains = np.zeros(count) if gains_btu_per_h is None else np.asarray(gains_btu_per_h, dtype=float)
        self._sizes = np.ones(count) if sizes is None else np.asarray(sizes, dtype=float)
        if not self._gains.shape == self._sizes.shape == (count,):
            raise ValueError(f"gains_btu_per_h and sizes need one value for each of the {count} zones.")
        check_not_negative(gains_btu_per_h=self._gains)
        check_positive(sizes=self._sizes)
        if any(not 0 <= zone < count for _, zones in heaters or [] for zone in zones):
            raise ValueError(f"Heaters must name zones from 0 to {count - 1}.")
        self._zones = [
            ZoneSimulation(zone, building.compute_air_changes(zone), site, start, end) for zone in building.zones
        ]
        self.index = self._zones[0].index
        self._outdoor_temp_f = site.weather.loc[start:end, "Ambient Dry Bulb (C)"].to_numpy() * 1.8 + 32
        self._heaters = heaters
        self._hour = 0

    def warm_up(self, hour_count: int, setting_f: float = HELD_ROOM_TEMP_F) -> None:
        """Holds all zones at one temperature with as much heat as it takes, without running the heaters.

        Args:
            hour_count (int): Hours to simulate.
            setting_f (float): Temperature of all zones.

        Raises:
            ValueError: The weather has fewer hours left.
        """
        self._check_hours(hour_count)
        check_finite(setting_f=setting_f)
        for zone, gain, size in zip(self._zones, self._gains, self._sizes, strict=True):
            for _ in range(hour_count):
                zone.run_hour(setting_f=setting_f, gain_btu_per_h=gain / size)
        self._hour += hour_count

    def run_hours(
        self, setting_f: np.ndarray, stove_btu_per_h: np.ndarray | None = None, radiant_share: float = 0.5
    ) -> HouseResult:
        """Runs the coming hours.

        Each heater works at the average temperature of its zones during the hour.

        Args:
            setting_f (np.ndarray): Setting of each thermostat in each hour, one row for each zone.
            stove_btu_per_h (np.ndarray | None): Heat from the stove in each zone and hour.
            radiant_share (float): Share of the stove heat that is radiated.

        Returns:
            HouseResult: Heat, temperatures and equipment performance in each hour.

        Raises:
            ValueError: There is not one row for each zone, a value is missing, or the weather has fewer hours left.
        """
        setting_f = np.asarray(setting_f, dtype=float)
        stove = np.zeros(setting_f.shape) if stove_btu_per_h is None else np.asarray(stove_btu_per_h, dtype=float)
        if setting_f.ndim != 2 or len(setting_f) != len(self._zones):
            raise ValueError(
                f"setting_f needs {len(self._zones)} rows, one for each zone, and a column for each hour. Its shape is "
                f"{setting_f.shape}."
            )
        if stove.shape != setting_f.shape:
            raise ValueError(f"stove_btu_per_h needs the shape of setting_f, {setting_f.shape}, not {stove.shape}.")
        check_finite(setting_f=setting_f)
        check_not_negative(stove_btu_per_h=stove)
        check_share(radiant_share=radiant_share)
        self._check_hours(setting_f.shape[1])
        heat, temps_f, unmet = np.zeros((3, *setting_f.shape))
        heaters = self._heaters or []
        supplied, inlet_temps_f = np.zeros((2, len(heaters), setting_f.shape[1]))
        outdoor_temp_f = self._outdoor_temp_f[self._hour : self._hour + setting_f.shape[1]]
        max_heats = [heater.compute_max_heat(outdoor_temp_f[:, None], _INLET_TEMPS_F) for heater, _ in heaters]
        for hour in range(setting_f.shape[1]):
            start_temps_f = np.array([zone.room_temp_f for zone in self._zones])
            wanted = np.array(
                [
                    size * zone.begin_hour(setting_f[i, hour], gain / size, stove[i, hour] / size, radiant_share)
                    for i, (zone, gain, size) in enumerate(zip(self._zones, self._gains, self._sizes, strict=True))
                ]
            )
            if self._heaters is not None:
                unmet[:, hour] = wanted
            for i, (_, zones) in enumerate(heaters):
                missing = unmet[zones, hour]
                # A heater that keeps up warms its zones to their settings during the hour. One that cannot leaves them
                # about where they are.
                inlet_temp_f = _average_temp(start_temps_f[zones], missing)
                if missing.sum() <= np.interp(inlet_temp_f, _INLET_TEMPS_F, max_heats[i][hour]):
                    inlet_temp_f = _average_temp((start_temps_f[zones] + setting_f[zones, hour]) / 2, missing)
                most = np.interp(inlet_temp_f, _INLET_TEMPS_F, max_heats[i][hour])
                inlet_temps_f[i, hour] = inlet_temp_f
                supplied[i, hour] = min(missing.sum(), most)
                # A heater that serves several zones gives each the same share of what it asks for.
                unmet[zones, hour] -= missing * min(1.0, most / max(missing.sum(), 1e-9))
            heat[:, hour] = wanted - unmet[:, hour]
            for i, zone in enumerate(self._zones):
                temps_f[i, hour] = zone.end_hour(heat[i, hour] / self._sizes[i])
        self._hour += setting_f.shape[1]
        points = [
            heater.run_at_load(load, outdoor_temp_f, inlet_temp_f)
            for (heater, _), load, inlet_temp_f in zip(heaters, supplied, inlet_temps_f, strict=True)
        ]
        stacked = np.array(points).reshape(len(points), len(OperatingPoint._fields), setting_f.shape[1])
        return HouseResult(heat, temps_f, unmet, OperatingPoint(*stacked.swapaxes(0, 1)))

    def _check_hours(self, hour_count: int) -> None:
        """Makes sure that the weather lasts long enough, before any zone has moved."""
        left = len(self.index) - self._hour
        if hour_count > left:
            raise ValueError(f"The weather has {left} hours left, but {hour_count} are needed.")


def _average_temp(temps_f: np.ndarray, heat_wanted_btu_per_h: np.ndarray) -> float:
    """Averages the temperatures of the zones that share a heater, each counting as much as the heat it wants."""
    weights = heat_wanted_btu_per_h if heat_wanted_btu_per_h.sum() > 0 else None
    return float(np.average(temps_f, weights=weights))
