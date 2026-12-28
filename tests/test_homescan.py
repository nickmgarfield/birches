"""Tests of the house scan, on an artificial house. They need no network."""

import dataclasses
import json
import pathlib
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import numpy as np
import pandas as pd
import pytest
import shapely

from birches.building import (
    Building,
    FoundationConstruction,
    FoundationType,
    Opening,
    OpeningType,
    Side,
    UnlistedWindows,
    Zone,
)
from homescan import construction, details, scan, server, shape, sources

ANGLE = np.radians(17)


def _make_house(seed=0):
    """Creates laser points of a two-story house with an ell and a tree, turned by ANGLE, and a misplaced outline."""
    rng = np.random.default_rng(seed)
    x, y = rng.uniform(-90, 90, (2, 12_000))
    z = rng.normal(0, 0.1, len(x))
    kind = np.full(len(x), 2)
    ell = (x > -40) & (x <= -14) & (abs(y) < 8)
    main = (abs(x) < 14) & (abs(y) < 19)
    z[ell] = 20 - 0.8 * abs(y[ell]) + rng.normal(0, 0.1, ell.sum())
    z[main] = 34 - 0.9 * abs(x[main]) + rng.normal(0, 0.1, main.sum())
    tree = np.hypot(x - 14, y - 18) < 14
    z[tree] = rng.uniform(30, 60, tree.sum())
    kind[ell | main | tree] = 1
    outline = shapely.union(shapely.box(-14, -19, 14, 19), shapely.box(-40, -8, -14, 8))
    outline = shapely.affinity.translate(outline, 3, -2)
    x, y = shape.rotate(x, y, ANGLE)
    return pd.DataFrame({"x": x, "y": y, "z": z + 100, "kind": kind}), shape.rotate_outline(outline, ANGLE)


@pytest.fixture(scope="module")
def sections():
    """The sections found on the artificial house."""
    points, outline = _make_house()
    angle = shape.compute_rotation(outline)
    assert np.cos(4 * (angle + ANGLE)) == pytest.approx(1, abs=1e-4)
    points["x"], points["y"] = shape.rotate(points["x"].to_numpy(), points["y"].to_numpy(), angle)
    outline = shape.rotate_outline(outline, angle)
    ground, _ = shape.compute_ground_height(outline, points)
    assert ground == pytest.approx(100, abs=0.1)
    points["height"] = points["z"] - ground
    aligned, shift = shape.align_outline(outline, points)
    assert np.hypot(shift[0] + 3, shift[1] - 2) < 2.5
    return sorted(shape.divide_outline(aligned, points), key=lambda section: -section.area)


def test_shape_is_recovered_despite_a_tree_and_a_misplaced_outline(sections):
    main, ell = sections
    assert (main.roof, ell.roof) == ("gable", "gable")
    assert (main.axis, ell.axis) == (0, 1)
    assert main.slope == pytest.approx(0.9, abs=0.03)
    assert ell.slope == pytest.approx(0.8, abs=0.04)
    assert main.ridge_height == pytest.approx(34, abs=0.4)
    assert ell.ridge_height == pytest.approx(20, abs=0.4)
    assert main.east - main.west == pytest.approx(28, abs=1.5)
    assert main.north - main.south == pytest.approx(38, abs=1.5)
    assert (main.stories, ell.stories) == (2, 1)


def test_neighboring_walls_meet(sections):
    main, ell = sections
    assert ell.wall_box.bounds[2] == pytest.approx(main.wall_box.bounds[0])
    walls = shape.compute_walls(sections)
    width = ell.wall_box.bounds[3] - ell.wall_box.bounds[1]
    for index in (0, 1):
        assert sum(length for length, _ in walls[index]["shared"]) == pytest.approx(width, abs=0.1)


@pytest.mark.parametrize("roof", ["flat", "shed", "hip"])
def test_other_roofs_are_recognized(roof):
    true = shape.Section(0, 0, 30, 40, roof, 0, 0.0 if roof == "flat" else 0.5, reference_height=18)
    rng = np.random.default_rng(1)
    x, y = rng.uniform(0, 30, 600), rng.uniform(0, 40, 600)
    points = pd.DataFrame({"x": x, "y": y, "height": true.compute_height(x, y) + rng.normal(0, 0.1, 600)})
    found = shape.fit_roof(shape.Section(0, 0, 30, 40), points)
    assert found.roof == roof
    assert found.reference_height == pytest.approx(18, abs=0.3)


def _make_homes(count=200):
    rng = np.random.default_rng(2)
    return pd.DataFrame(
        {
            "in.geometry_building_type_recs": "Single-Family Detached",
            "in.vacancy_status": "Occupied",
            "in.vintage": rng.choice(["<1940", "1980s"], count),
            "in.geometry_wall_type": "Wood Frame",
            "in.insulation_wall": rng.choice(["Wood Stud, Uninsulated", "Wood Stud, R-11"], count),
            "in.insulation_ceiling": rng.choice(["R-19", "R-38", "None"], count),
            "in.insulation_roof": "Unfinished, Uninsulated",
            "in.insulation_floor": "Uninsulated",
            "in.insulation_foundation_wall": "Uninsulated",
            "in.windows": rng.choice(["Single, Clear, Non-metal", "Double, Low-E, Non-metal, Air, M-Gain"], count),
            "in.window_areas": "F12 B12 L12 R12",
            "in.infiltration": rng.choice(["7 ACH50", "15 ACH50"], count),
            "in.geometry_foundation_type": rng.choice(["Unheated Basement", "Slab", "Ambient"], count),
        }
    )


def _estimate(sections, homes, year_built=1900, metered_loss=None, zones=()):
    building = construction.describe_building(sections, Building(tuple(zones), year_built=year_built))
    return construction.estimate(building, homes, metered_loss).summary


def test_meter_pulls_the_estimate_and_favors_insulation(sections):
    homes = _make_homes()
    free = _estimate(sections, homes)
    low = 0.6 * free["heat_loss"]["middle"]
    metered = _estimate(sections, homes, metered_loss=low)
    assert metered["uses_meter"]
    assert low < metered["heat_loss"]["middle"] < free["heat_loss"]["middle"]

    def find_empty_share(result):
        odds = result["construction"]["Walls"]["odds"]
        return next((item["share"] for item in odds if "Empty" in item["label"]), 0)

    assert find_empty_share(metered) < find_empty_share(free)
    assert sum(free["section_shares"]) == pytest.approx(1)


def test_impossible_meter_value_is_not_used(sections):
    assert not _estimate(sections, _make_homes(), metered_loss=20_000)["uses_meter"]


def test_known_foundation_replaces_the_odds(sections):
    homes = _make_homes()
    foundation = FoundationConstruction(FoundationType.SEALED_CRAWLSPACE, floor_height_ft=3, wall_r=13)
    zones = [Zone(name, foundation=foundation) for name in ("Main house", "Ell")]
    building = construction.describe_building(sections, Building(tuple(zones)))
    assert building.zones[0].foundation.floor_height_ft == 3
    for guess in construction.draw_constructions(homes, np.random.default_rng(0))[:20]:
        filled = construction.fill_with_guess(building, guess).zones[0].foundation
        assert (filled.kind, filled.wall_r, filled.depth_ft) == (FoundationType.SEALED_CRAWLSPACE, 13, 2)
    # Nobody insulates the floor above a crawlspace whose walls are insulated.
    assert filled.floor_insulation_r == 0
    result = _estimate(sections, homes, zones=zones)
    assert result["construction"]["Below the floor"]["known"]
    (label,) = result["construction"]["Below the floor"]["odds"]
    assert label["share"] == pytest.approx(1) and "R-13 walls" in label["label"]
    assert result["parts"]["Foundation"] < _estimate(sections, homes)["parts"]["Foundation"]


def test_wrong_number_of_parts_is_explained(sections):
    with pytest.raises(ValueError, match="has 2 parts, but 1 were described"):
        construction.describe_building(sections, Building((Zone("house"),)))


def _make_details():
    """Creates a section with laser points of a porch roof, a deck, a chimney, a bush and a tree."""
    rng = np.random.default_rng(3)
    house = shape.Section(-15, -20, 15, 20, "gable", 0, 0.9, reference_height=34)

    def scatter(count, x0, x1, y0, y1, height, noise=0.1):
        x, y = rng.uniform(x0, x1, count), rng.uniform(y0, y1, count)
        z = height(x, y) if callable(height) else np.full(count, float(height))
        return pd.DataFrame({"x": x, "y": y, "height": z + rng.normal(0, noise, count), "kind": 1})

    return [house], pd.concat(
        [
            scatter(600, -15, 15, -20, 20, house.compute_height),
            scatter(80, 14, 21, -10, 8, lambda x, y: 12 - 0.15 * (x - 14)),
            scatter(120, -26, -14, -5, 12, 3),
            scatter(5, -4, -2, 9, 11, 39),
            scatter(80, -10, 5, -27, -19, 3, noise=1.5),
            scatter(80, 4, 14, -18, -8, 38, noise=4),
        ],
        ignore_index=True,
    )


def test_porch_deck_and_chimney_are_found_but_not_plants():
    sections, points = _make_details()
    deck, porch = sorted(details.find_platforms(sections, points), key=lambda item: item.kind)
    assert (deck.kind, deck.side, porch.kind, porch.side) == ("deck", "west", "porch", "east")
    assert (deck.west, deck.south, deck.north) == pytest.approx((-26, -5, 12), abs=1)
    assert deck.wall_height == pytest.approx(3, abs=0.2)
    assert (porch.east, porch.south, porch.north) == pytest.approx((21, -10, 8), abs=1)
    assert porch.wall_height == pytest.approx(12, abs=0.4)
    (chimney,) = details.find_chimneys(sections, points)
    assert (chimney["x"], chimney["y"], chimney["height"]) == pytest.approx((-3, 10, 39), abs=1)


def test_windows_stay_on_exposed_walls(sections):
    main, ell = sections
    windows = details.place_windows(sections, construction.describe_building(sections).zones, [20, 5])
    assert len(windows) == 25
    ell_south, ell_north = ell.wall_box.bounds[1::2]
    for window in windows:
        on_shared_wall = window["side"] == "west" and window["x"] > main.west - 2
        assert not (on_shared_wall and window["bottom"] < 9 and ell_south < window["y"] < ell_north)


def _count_windows(*counts):
    """Creates zones whose number of windows is known, but not their places."""
    return [
        Zone(
            name,
            openings=(Opening(OpeningType.WINDOW, 2.5, 5, count=count),),
            unlisted_windows=UnlistedWindows(window_share=0),
        )
        for name, count in zip(("Main house", "Ell"), counts, strict=True)
    ]


def test_more_windows_lose_more_heat(sections):
    homes = _make_homes()
    few, many = (_estimate(sections, homes, zones=_count_windows(*counts)) for counts in ((5, 2), (40, 12)))
    assert many["parts"]["Windows and doors"] > 2 * few["parts"]["Windows and doors"]
    assert many["heat_loss"]["middle"] > few["heat_loss"]["middle"]
    assert many["windows"] == [40, 12]
    # Entering the assumed number must not change the result by much.
    free = _estimate(sections, homes)
    same = _estimate(sections, homes, zones=_count_windows(*free["windows"]))
    assert same["heat_loss"]["middle"] == pytest.approx(free["heat_loss"]["middle"], rel=0.03)


def test_street_names_match_across_spellings():
    place = sources.Place("", "12", "OAK ST", "ME", -70.0, 44.0)
    rows = [
        {"number": "12", "street": "Elm Street", "geometry": shapely.to_wkb(shapely.Point(-70.1, 44.0))},
        {"number": "12", "street": "Oak Street", "geometry": shapely.to_wkb(shapely.Point(-70.001, 44.0))},
    ]
    found, is_surveyed = sources.refine_place(place, rows)
    assert is_surveyed and found.longitude == pytest.approx(-70.001)
    assert sources.refine_place(place, rows[:1]) == (place, False)


def test_page_cannot_be_broken_by_its_data():
    page = scan.build_page({"address": "</script><script>alert(1)</script>"})
    assert "<script>alert(1)" not in page
    assert "__" not in page.split("importmap")[0]


@pytest.fixture(scope="module")
def base_url():
    """Address of a running dashboard."""
    dashboard = server.create_server(0)
    threading.Thread(target=dashboard.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{dashboard.server_port}"
    dashboard.shutdown()
    dashboard.server_close()


def _post(url, value, **headers):
    request = urllib.request.Request(
        url + "/api/scan", json.dumps(value).encode(), {"Content-Type": "application/json"} | headers
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(request, timeout=10)


@pytest.mark.parametrize(
    "value",
    [
        {"address": ""},
        {"address": "1 Oak St, Town", "building": {"year_built": 3000}},
        {"address": "1 Oak St, Town", "meter": "x"},
        {"address": "1 Oak St, Town", "overhang": 9},
        {"address": "1 Oak St, Town", "building": {"zones": [{"name": "a", "stories": 9}]}},
        {"address": "1 Oak St, Town", "building": {"zones": [{"name": "a", "seen_sides": ["up"]}]}},
        {"address": "1 Oak St, Town", "building": {"zones": [{"name": "a", "openings": [{"kind": "window"}]}]}},
        {"address": "1 Oak St, Town", "building": []},
        {"address": "1 Oak St, Town", "building": "house"},
        [],
    ],
)
def test_dashboard_rejects_bad_values(base_url, value):
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(base_url, value)
    assert error.value.code == 400


def test_dashboard_rejects_other_sites(base_url):
    with pytest.raises(urllib.error.HTTPError):
        _post(base_url, {"address": "1 Oak St, Town"}, Host="example.com")


def test_dashboard_reports_the_result_of_a_scan(base_url, monkeypatch):
    def fail(address, **_):
        raise sources.ScanError(f"Unknown: {address}")

    monkeypatch.setattr(scan, "scan", fail)
    key = json.load(_post(base_url, {"address": "1 Oak St, Town"}))["id"]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(50):
        job = json.load(opener.open(f"{base_url}/api/scan/{key}", timeout=10))
        if "error" in job:
            break
        threading.Event().wait(0.05)
    assert job["error"] == "Unknown: 1 Oak St, Town"


def test_browser_code():
    """Runs the tests of the browser code that measures photos and describes the house."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed.")
    result = subprocess.run(
        [node, "--test", *map(str, pathlib.Path(__file__).parent.glob("*.mjs"))],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout


def test_seen_wall_replaces_the_assumed_windows(sections):
    window, door = (
        Opening(OpeningType.WINDOW, 3, 5, 1, None, Side.EAST, 0, 4),
        Opening(OpeningType.DOOR, 3, 7, 1, None, Side.EAST, 6, 2),
    )
    zones = [Zone("Main house", openings=(window, door), seen_sides=(Side.EAST,)), Zone("Ell")]
    building = construction.describe_building(sections, Building(tuple(zones)))
    windows = details.place_windows(sections, building.zones, [20, 5])
    on_east = [item for item in windows if item["section"] == 0 and item["side"] == "east"]
    assert [(item["kind"], item["known"]) for item in on_east] == [("window", True), ("door", True)]
    assert sum(item["kind"] == "window" and item["section"] == 0 for item in windows) == 20
    assert 0.5 < building.zones[0].unlisted_windows.wall_share < 0.9
    assert building.zones[1].unlisted_windows.wall_share == 1
    # The door of the main house is known, while the ell gets an assumed one.
    assert [sum(item.kind is OpeningType.DOOR for item in zone.openings) for zone in building.zones] == [1, 1]

    large = dataclasses.replace(window, width_ft=20, height_ft=10)
    small, big = (
        _estimate(sections, _make_homes(), zones=[dataclasses.replace(zones[0], openings=(item,)), zones[1]])
        for item in (window, large)
    )
    assert big["parts"]["Windows and doors"] > small["parts"]["Windows and doors"]


def test_every_wall_seen_leaves_nothing_assumed(sections):
    zones = [Zone(name, seen_sides=tuple(Side)) for name in ("Main house", "Ell")]
    building = construction.describe_building(sections, Building(tuple(zones)))
    assert [zone.unlisted_windows.wall_share for zone in building.zones] == [0, 0]
    assert _estimate(sections, _make_homes(), zones=zones)["windows"] == [0, 0]


def test_walls_are_described_as_seen_from_outside(sections):
    walls = {(wall["section"], wall["side"]): wall for wall in details.describe_walls(sections, 0.0)}
    assert (1, "east") not in walls
    assert walls[0, "west"]["covered"] and not walls[0, "east"]["covered"]
    south = walls[0, "south"]
    assert south["label"] == "Main house, south side"
    assert len(south["profile"]) == 3 and south["profile"][1][1] == pytest.approx(34, abs=0.5)


def test_overhang_moves_the_walls(sections):
    main = dataclasses.replace(sections[0], overhang=2.0)
    assert main.wall_box.bounds[0] == pytest.approx(main.west + 2)
