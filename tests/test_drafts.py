"""Tests of the drafts through old windows."""

import dataclasses

import pytest

from birches.house import (
    Building,
    Opening,
    OpeningType,
    WindowType,
    Zone,
    compute_sash_leak_flow,
    compute_sash_leak_share,
)

WINDOW = Opening(OpeningType.WINDOW, width_ft=3, height_ft=5)
HOUSE = Building(
    (Zone("house", 28, 32, stories=2, ceiling_height_ft=8, openings=(dataclasses.replace(WINDOW, count=14),)),),
    air_changes_at_50_pa=14,
)


def _replace_glazing(glazing):
    return HOUSE.replace_zones(lambda zone: dataclasses.replace(zone, glazing=glazing))


def test_flow_is_that_of_the_measured_leakage_area():
    # 2.19 in2 at 4 Pa, by the orifice equation, and then to 50 Pa with the exponent of leaks.
    area_m2 = 2.19 * 0.0254**2
    flow_cfm = area_m2 * (2 * 4 / 1.2) ** 0.5 * 2118.88 * (50 / 4) ** 0.65
    assert compute_sash_leak_flow(WINDOW, WindowType.SINGLE) == pytest.approx(flow_cfm, rel=1e-3)


def test_storm_windows_stop_close_to_half():
    bare = compute_sash_leak_flow(WINDOW, WindowType.SINGLE)
    for glazing in (WindowType.SINGLE_WITH_STORM, WindowType.SINGLE_WITH_LOW_E_STORM):
        assert compute_sash_leak_flow(WINDOW, glazing) == pytest.approx(0.54 * bare)
    assert compute_sash_leak_flow(dataclasses.replace(WINDOW, glazing=WindowType.SINGLE_WITH_STORM)) < bare


def test_flow_follows_the_length_of_the_crack():
    one = compute_sash_leak_flow(WINDOW, WindowType.SINGLE)
    assert compute_sash_leak_flow(dataclasses.replace(WINDOW, count=3), WindowType.SINGLE) == pytest.approx(3 * one)
    wide = dataclasses.replace(WINDOW, width_ft=6)
    assert compute_sash_leak_flow(wide, WindowType.SINGLE) == pytest.approx(one * 28 / 19)


@pytest.mark.parametrize("glazing", [WindowType.DOUBLE, WindowType.DOUBLE_LOW_E, 0.3, None])
def test_unmeasured_windows_are_refused(glazing):
    with pytest.raises(ValueError, match="one pane"):
        compute_sash_leak_flow(WINDOW, glazing)
    with pytest.raises(ValueError, match="one pane"):
        compute_sash_leak_share(_replace_glazing(glazing))


def test_doors_are_refused():
    with pytest.raises(ValueError, match="doors"):
        compute_sash_leak_flow(dataclasses.replace(WINDOW, kind=OpeningType.DOOR), WindowType.SINGLE)


def test_share_is_that_of_the_whole_house():
    house_cfm = 14 * 2 * 28 * 32 * 8 / 60
    share = compute_sash_leak_share(_replace_glazing(WindowType.SINGLE))
    assert share == pytest.approx(14 * compute_sash_leak_flow(WINDOW, WindowType.SINGLE) / house_cfm)
    assert 0.05 < share < 0.3
    assert compute_sash_leak_share(_replace_glazing(WindowType.SINGLE_WITH_STORM)) == pytest.approx(0.54 * share)
    # Sealing done since does not change what the sashes leaked of the house as it was.
    sealed = dataclasses.replace(_replace_glazing(WindowType.SINGLE), sealed_leak_share=0.5)
    assert compute_sash_leak_share(sealed) == pytest.approx(share)
    door = Opening(OpeningType.DOOR, 3, 6.7)
    with_door = HOUSE.replace_zones(
        lambda zone: dataclasses.replace(zone, glazing=WindowType.SINGLE, openings=(*zone.openings, door))
    )
    assert compute_sash_leak_share(with_door) == pytest.approx(share)


def test_windows_cannot_leak_more_than_the_house():
    tight = dataclasses.replace(_replace_glazing(WindowType.SINGLE), air_changes_at_50_pa=1)
    with pytest.raises(ValueError, match="more than the whole building"):
        compute_sash_leak_share(tight)
