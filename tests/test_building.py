"""Tests of the description of a house by its attributes."""

import dataclasses
import tomllib

import pytest

from birches.building import (
    AtticConstruction,
    Building,
    FoundationConstruction,
    FoundationType,
    Opening,
    OpeningType,
    Side,
    WindowType,
    Zone,
    estimate_air_changes,
)
from heating import envelope

KNOWN = Building(
    zones=(
        Zone(
            name="house",
            foundation=FoundationConstruction(kind=FoundationType.SEALED_CRAWLSPACE, wall_r=13),
            openings=(
                Opening(OpeningType.WINDOW, 2, 2, count=2, glazing=WindowType.DOUBLE),
                Opening(OpeningType.WINDOW, 3, 5, side=Side.NORTH, along_ft=-4.5, bottom_ft=5),
                Opening(OpeningType.WINDOW, 3, 5, side=Side.NORTH, along_ft=0, bottom_ft=25),
                Opening(OpeningType.DOOR, 3, 7),
            ),
            glazing=0.3,
            seen_sides=(Side.NORTH,),
        ),
    ),
    air_changes_at_50_pa=8.0,
)


def test_building_survives_being_written_and_read():
    assert Building.from_dict(KNOWN.to_dict()) == KNOWN
    assert Building.from_dict(tomllib.loads(KNOWN.to_toml())["building"]) == KNOWN


def test_meter_covers_the_house_only_if_every_zone_has_a_value():
    main, ell = Zone("main", metered_ua_btu_per_h_per_f=420), Zone("ell", metered_ua_btu_per_h_per_f=180)
    assert Building((main, ell)).metered_ua_btu_per_h_per_f == 600
    assert Building((main, Zone("ell"))).metered_ua_btu_per_h_per_f is None
    assert Building(()).metered_ua_btu_per_h_per_f is None
    uas = envelope.compute_zone_ua(Building((main, Zone("ell"))))
    assert uas["main"] == 420 and uas["ell"] > 100


def test_only_places_may_be_negative():
    with pytest.raises(ValueError, match="cannot be -2"):
        Building.from_dict({"zones": [{"name": "house", "shared_wall_ft": -2}]})
    assert KNOWN.zones[0].openings[1].along_ft == -4.5


def test_filling_keeps_what_is_known():
    assert "house: attic.insulation_r" in KNOWN.list_unknowns()
    with pytest.raises(ValueError, match=r"attic\.insulation_r"):
        envelope.compute_heat_loss(KNOWN)
    full = envelope.fill_with_typical(KNOWN)
    assert full.list_unknowns() == []
    zone = full.zones[0]
    assert zone.foundation.kind is FoundationType.SEALED_CRAWLSPACE and zone.foundation.wall_r == 13
    assert (zone.glazing, zone.openings) == (0.3, KNOWN.zones[0].openings)
    assert zone.foundation.floor_height_ft == envelope.TYPICAL.foundation.floor_height_ft


def test_better_attic_lowers_the_loss():
    full = envelope.fill_with_typical(KNOWN)
    better = full.replace_zones(lambda zone: dataclasses.replace(zone, attic=AtticConstruction(insulation_r=60)))
    losses = [envelope.compute_heat_loss(house).loc["ceilings", "house"] for house in (full, better)]
    assert losses[1] < 0.7 * losses[0]


def test_newer_and_blower_door_tested_houses_leak_less():
    old, new = (estimate_air_changes(year, 1600, 16, 12_800) for year in (1900, 2005))
    assert new < 0.6 * old
    zone = Zone("house")
    tested = Building((zone,), year_built=1900, air_changes_at_50_pa=8.0, sealed_leak_share=0.25)
    assert tested.compute_air_changes(zone) == 6.0


@pytest.mark.parametrize(
    ("zone", "message"),
    [
        ({"walls": {"r": 11}}, "has no attribute r"),
        ({"stories": -1}, "stories cannot be -1"),
        ({"stories": float("nan")}, "stories cannot be nan"),
        ({"stories": True}, "stories cannot be True"),
        ({"glazing": "triple"}, "must be one of single"),
        ({"openings": [{"kind": "window"}]}, "lacks an attribute"),
        ({"openings": [{"kind": "hatch", "width_ft": 2, "height_ft": 2}]}, "must be one of window, door"),
        ({"seen_sides": ["up"]}, "must be one of west, south, east, north"),
        ({"foundation": "slab"}, "must be a table"),
    ],
)
def test_mistakes_in_a_file_are_explained(zone, message):
    with pytest.raises(ValueError, match=message):
        Building.from_dict({"zones": [{"name": "house"} | zone]})
