"""Steady heat loss of a house, and how its temperature responds to heat.

  compute_zone_loss      The steady heat loss of a zone, by part.
  compute_buildings_ua   The same per degree, for all zones of one or many buildings.
  compute_zone_response  The heat loss of a zone, and how its temperature responds to heat.

All of them simulate the house on a cold day without sun.
"""

import functools
from typing import NamedTuple

import numpy as np

from birches.common.parallel import run_in_parallel
from birches.house.building import Building, Zone
from birches.house.ochre_model import BASEMENT_HEAT_SHARE
from birches.house.weather import OUTDOOR_TEMP_F, WIND_MPH, Site
from birches.house.zone_simulation import HELD_ROOM_TEMP_F, SETTLING_STEPS, ZoneSimulation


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

# Losses that were computed before, in this process or in another. Zones cannot change, so theirs do not either.
_known_losses: dict[tuple, ZoneLoss] = {}
_MAX_KNOWN_LOSSES = 4096
# Fewer zones than this are simulated sooner than another process starts.
_MANY_ZONES = 20
# Large enough to rise above rounding, and small enough for the house to stay nearly linear.
_PULSE_BTU_PER_H = 10_000.0
RESPONSE_H = 72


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
    site = Site.from_constant_weather(outdoor_temp_f, wind_mph, SETTLING_STEPS + 3)
    simulation, heat = _settle(zone, air_changes_at_50_pa, site)
    return _divide_loss(simulation, heat)


def _divide_loss(simulation: ZoneSimulation, heat_btu_per_h: float) -> ZoneLoss:
    losses = dict.fromkeys(PARTS, 0.0) | {"air_leakage": simulation.compute_air_leakage()}
    if simulation.has_heated_basement:
        losses["foundation"] = BASEMENT_HEAT_SHARE * heat_btu_per_h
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
    site = Site.from_constant_weather(OUTDOOR_TEMP_F, WIND_MPH, SETTLING_STEPS + RESPONSE_H + 3)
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
