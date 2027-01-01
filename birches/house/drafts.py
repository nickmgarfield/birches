"""Drafts through the sashes of old windows, and how much of them storm windows stop.

  compute_sash_leak_flow   The air that leaks through the sashes of a window in a blower door test.
  compute_sash_leak_share  The share of a building's leaks that pass through the sashes of its windows.

The leaks were measured on 64 old double-hung wood windows with one pane, in Vermont (James, Shapiro, Flanders and
Hemenway, Testing the Energy Performance of Wood Windows in Cold Climates, 1996,
https://www.nps.gov/subjects/ncptt/upload/1996-08.pdf). Nothing comparable was measured on windows with two panes, so
those are refused.

A storm window on the outside does not stop the air that leaks around the frame of a window, which the study also
measured. That air is part of the leaks of the house and stays there.
"""

import dataclasses

from birches.common.units import CFM_PER_M3_PER_S, M_PER_FT
from birches.house.building import (
    _AIR_DENSITY_KG_PER_M3,
    _BLOWER_DOOR_PRESSURE_PA,
    _LEAK_FLOW_EXPONENT,
    Building,
    Opening,
    OpeningType,
    WindowType,
)

# Effective leakage area of the sashes, in in2 for each foot of crack around and between them. Table 4 of the study
# gives 2.19 in2 for a window of 36 by 60 inches without a storm window, which has 19 ft of crack: the average of 47
# windows.
_SASH_LEAK_IN2_PER_FT = 2.19 / 19
# Share of that leak that a closed storm window stops. Table 6 of the study: 24 windows measured with their storm
# windows open and closed.
_STORM_REDUCTION = 0.46
# The pressure at which the study gives its leakage areas, 0.016 inches of water.
_LEAK_AREA_PRESSURE_PA = 4.0
_M_PER_IN = M_PER_FT / 12

_SHARE_LEFT_BY_GLAZING = {
    WindowType.SINGLE: 1.0,
    WindowType.SINGLE_WITH_STORM: 1 - _STORM_REDUCTION,
    WindowType.SINGLE_WITH_LOW_E_STORM: 1 - _STORM_REDUCTION,
}


def compute_sash_leak_flow(window: Opening, glazing: WindowType | float | None = None) -> float:
    """Computes the air that leaks through the sashes of double-hung windows in a blower door test.

    Args:
        window (Opening): The window, or several alike.
        glazing (WindowType | float | None): Kind of window, if the window does not say.

    Returns:
        float: Flow at 50 Pa in cfm, for all of them together.

    Raises:
        ValueError: The opening is a door, or its glazing is not a single pane with or without a storm window.

    Example:
        >>> window = Opening(OpeningType.WINDOW, width_ft=3, height_ft=5)
        >>> round(compute_sash_leak_flow(window, WindowType.SINGLE))
        40
        >>> round(compute_sash_leak_flow(window, WindowType.SINGLE_WITH_STORM))
        22
    """
    if window.kind is not OpeningType.WINDOW:
        raise ValueError("Only the leaks of windows were measured, not those of doors.")
    glazing = window.glazing or glazing
    if glazing not in _SHARE_LEFT_BY_GLAZING:
        raise ValueError(f"Sash leaks were measured only on windows with one pane, not on {glazing}.")
    # The sashes of a double-hung window meet its frame all around, and each other across the middle.
    crack_ft = window.count * (2 * (window.width_ft + window.height_ft) + window.width_ft)
    area_m2 = _SHARE_LEFT_BY_GLAZING[glazing] * _SASH_LEAK_IN2_PER_FT * crack_ft * _M_PER_IN**2
    # A leakage area is the hole that passes the same air at its pressure.
    flow_m3_per_s = area_m2 * (2 * _LEAK_AREA_PRESSURE_PA / _AIR_DENSITY_KG_PER_M3) ** 0.5
    return CFM_PER_M3_PER_S * flow_m3_per_s * (_BLOWER_DOOR_PRESSURE_PA / _LEAK_AREA_PRESSURE_PA) ** _LEAK_FLOW_EXPONENT


def compute_sash_leak_share(building: Building) -> float:
    """Computes the share of the leaks of a building that pass through the sashes of its listed windows.

    The difference between the shares with and without storm windows is the sealed_leak_share of a Building whose
    windows get them. Sealing already done does not count: the share is that of the leaks before it.

    Args:
        building (Building): The building. Its windows must be listed one by one and have a single pane.

    Returns:
        float: Share of the flow at 50 Pa, between 0 and 1.

    Raises:
        ValueError: A window has another glazing, the leakage or the volume of the building is unknown, or the
            windows would leak more than the whole building.
    """
    sash_cfm = building_cfm = 0.0
    unsealed = dataclasses.replace(building, sealed_leak_share=0.0)
    for zone in building.zones:
        building_cfm += unsealed.compute_air_changes(zone) * zone.volume_ft3 / 60
        windows = [item for item in zone.openings if item.kind is OpeningType.WINDOW]
        sash_cfm += sum(compute_sash_leak_flow(window, zone.glazing) for window in windows)
    if sash_cfm > building_cfm:
        raise ValueError(
            f"The sashes of the windows would leak {sash_cfm:.0f} cfm at 50 Pa, more than the whole building, which "
            f"leaks {building_cfm:.0f}."
        )
    return sash_cfm / building_cfm
