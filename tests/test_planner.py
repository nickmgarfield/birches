"""Tests of the settings, the cost of heat and the planner."""

import dataclasses
import tomllib

import numpy as np
import pytest

from birches.common import records
from birches.common.units import BTU_PER_KWH
from heating.costs import build_cost_tables
from heating.house import House
from heating.planner import Fire, Planner, compute_wood_heat_price, find_breakeven_temp
from heating.sensitivity import evaluate
from heating.settings import DEFAULT_PATH, Settings, System, ZoneHeating


@pytest.fixture(scope="module")
def settings():
    return Settings.load()


def change(part, **values):
    """Replaces attributes by path, such as comfort__usual."""
    for path, value in values.items():
        name, _, rest = path.partition("__")
        part = dataclasses.replace(part, **{name: change(getattr(part, name), **{rest: value}) if rest else value})
    return part


@pytest.fixture(params=System, ids=lambda system: system.name.lower())
def any_system(request, settings):
    return change(settings, system=request.param)


def test_mistakes_in_the_settings_are_explained():
    values = tomllib.loads(DEFAULT_PATH.read_text())
    for table, key, wrong, message in (
        (values, "system", "campfire", "must be one of heat_pumps"),
        (values["comfort"], "usual", "warm", "comfort.usual cannot be"),
        (values["comfort"], "awake", [74, 67], "lowest and a highest"),
        (values["prices"]["electricity"], "rate", "free", "not a delivery rate"),
        (values["stove"], "colour", "red", "stove has no attribute colour"),
    ):
        right = table.get(key)
        table[key] = wrong
        with pytest.raises(ValueError, match=message):
            records.from_dict(Settings, values, "settings")
        if right is None:
            del table[key]
        else:
            table[key] = right


def test_missing_equipment_is_explained(settings):
    with pytest.raises(ValueError, match="oil boiler"):
        change(settings, system=System.OIL_BOILER, oil_boiler=None).create_heaters()
    with pytest.raises(ValueError, match="addition has no heat pump"):
        change(settings, zone_heating={"main house": ZoneHeating(outdoor_units=2)}).create_heaters()


def test_heating_of_zones_that_do_not_exist_is_refused(settings):
    with pytest.raises(ValueError, match="names attic, but the zones are main house, addition"):
        change(settings, zone_heating={"attic": ZoneHeating(outdoor_units=1)})
    with pytest.raises(ValueError, match="outdoor_units"):
        ZoneHeating(outdoor_units=-1)


def test_every_system_can_heat_the_house(any_system):
    plan = Planner(any_system, House(any_system).create_constant_day(14)).solve()
    assert plan.cost > 0
    efficiency = plan.heat_btu_per_h.sum() / plan.energy_btu_per_h.sum()
    assert 1.5 < efficiency < 3.5 if any_system.system is System.HEAT_PUMPS else 0.6 < efficiency < 0.95


@pytest.mark.parametrize("duration_h", [0, 15])
def test_optimized_plan_costs_no_more_than_holding_the_setpoint(any_system, duration_h):
    planner = Planner(
        any_system, House(any_system).create_constant_day(0)._replace(outdoor_temp_f=np.linspace(-2, 20, 24))
    )
    fire = planner.light_fire(1, duration_h)
    assert planner.solve(fire).cost <= planner.hold(fire).cost + 0.05


def test_segments_get_steeper_and_never_exceed_the_true_cost(any_system):
    table, _ = build_cost_tables(any_system, [5.0, 40.0])[0]
    for hour in range(2):
        widths, slopes = table.compute_segments(hour)
        assert np.all(np.diff(slopes) > -1e-12)
        assert widths.sum() == pytest.approx(table.heat_btu_per_h[hour, -1])
        corners = np.r_[0, np.cumsum(widths)]
        costs = table.cost[hour, 0] + np.r_[0, np.cumsum(widths * slopes)]
        assert np.all(np.interp(table.heat_btu_per_h[hour], corners, costs) <= table.cost[hour] + 1e-9)


def test_cost_table_matches_the_heat_pump_model(settings):
    heat, temps_f = np.array([17_000.0, 31_000.0]), np.array([25.0, 5.0])
    table, _ = build_cost_tables(settings, temps_f)[0]
    heater, _ = settings.create_heaters()[0]
    power_kw = heater.run_at_load(heat, outdoor_temp_f=temps_f, room_temp_f=settings.comfort.usual).power_kw
    assert table.interpolate("energy_btu_per_h", heat) == pytest.approx(power_kw * BTU_PER_KWH, rel=0.01)
    assert table.interpolate("cost", heat) == pytest.approx(power_kw * settings.electricity_price, rel=0.01)


def test_better_installation_uses_less_energy(settings):
    energy = [
        build_cost_tables(change(settings, heat_pumps__percentile=percentile), [17.0])[0][0]
        .interpolate("energy_btu_per_h", [20_000])
        .item()
        for percentile in (25, 50, 75)
    ]
    assert energy[0] > energy[1] > energy[2]


def test_stove_burns_the_wood_it_is_given(settings):
    steady = settings.stove.compute_steady_fire()
    dry_lb_per_h = 3 * 4.0 / 1.5 * 0.8
    assert steady.fuel_btu_per_h / dry_lb_per_h == pytest.approx(8510, rel=0.02)
    assert 0.55 < steady.heat_btu_per_h / steady.fuel_btu_per_h < 0.75


def test_short_fires_and_open_air_inlets_waste_wood(settings):
    assert compute_wood_heat_price(settings, 3) > compute_wood_heat_price(settings, 10)
    closed = change(settings, stove__closes_air_when_out=True)
    assert compute_wood_heat_price(closed) < compute_wood_heat_price(settings)


def test_fire_warms_up_and_tapers_off(settings):
    heat = Fire.light(settings.stove, 24, 10, 6).heat_btu_per_h
    assert heat[:10].sum() == 0 and heat[10] < heat[11] and heat[17] > 0 and heat[18] == 0


def test_plan_stays_comfortable_and_holding_costs_what_the_house_loses(settings):
    house = House(settings)
    planner = Planner(settings, house.create_constant_day(25))
    plan, held = planner.solve(), planner.hold()
    assert plan.room_temp_f.min() >= settings.comfort.asleep[0] - 1e-6
    assert plan.cost <= held.cost
    lost = settings.building.metered_ua_btu_per_h_per_f * (68 - 25) - settings.internal_gain_btu_per_h
    assert held.heat_btu_per_h.sum(axis=0) == pytest.approx(np.full(24, lost), rel=0.01)
    assert held.leftover_btu == pytest.approx(0, abs=1)


def test_cooler_day_leaves_a_debt_that_is_charged(settings):
    planner = Planner(settings, House(settings).create_constant_day(30))
    plan = planner.solve()
    energy_prices = settings.electricity_price / BTU_PER_KWH
    assert plan.leftover_btu < 0
    assert plan.cost > (plan.energy_btu_per_h.sum() * energy_prices)


def test_stove_used_when_cold_not_when_mild(settings):
    assert Planner(settings, House(settings).create_constant_day(0)).optimize()[1].fire.duration_h > 0
    assert Planner(settings, House(settings).create_constant_day(50)).optimize()[1].fire.duration_h == 0


def test_thermostat_is_not_raised_while_coasting_down_from_the_stove(settings):
    planner = Planner(settings, House(settings).create_constant_day(14))
    plan = planner.solve(planner.light_fire(3, 13))
    is_falling = np.diff(plan.room_temp_f[0], prepend=68.0) < 0
    assert planner.compute_thermostat(plan)[is_falling].max() <= settings.comfort.usual


def test_rates_and_breakeven(settings):
    electricity = settings.prices.electricity
    seasonal = change(electricity, rate="seasonal_heat_pump")
    assert seasonal.compute_price(1) < electricity.compute_price(1) < seasonal.compute_price(7)
    # Cheaper power makes wood worthwhile only in deeper cold, or never.
    cheaper = find_breakeven_temp(House(change(settings, prices__electricity=seasonal)))
    assert (cheaper or -99) < find_breakeven_temp(House(settings))


def test_tighter_house_wastes_more_stove_heat(settings):
    building = settings.building.replace_zones(
        lambda zone: change(zone, metered_ua_btu_per_h_per_f=zone.metered_ua_btu_per_h_per_f * 150 / 650)
    )
    tight = change(settings, building=building)
    leaky, tight = (evaluate(house, [House(house).create_constant_day(18)]) for house in (settings, tight))
    assert tight.used_share < leaky.used_share and tight.every_night < leaky.every_night


def test_house_without_meter_uses_its_construction(settings):
    unmetered = settings.building.replace_zones(lambda zone: change(zone, metered_ua_btu_per_h_per_f=None))
    measured, computed = (
        Planner(house, House(house).create_constant_day(14)).hold()
        for house in (settings, change(settings, building=unmetered))
    )
    assert computed.cost == pytest.approx(measured.cost, rel=0.2) and computed.cost != measured.cost


def test_stove_shuts_off_the_pumps_in_its_zone_until_the_setpoint_returns(settings):
    planner = Planner(settings, House(settings).create_constant_day(20))
    plan = planner.hold(planner.light_fire(8, 8))
    main, addition = plan.heat_btu_per_h
    assert main[:7].min() > 0  # running before the fire
    assert main[9:16].max() < 1  # off while it burns
    assert plan.room_temp_f[0][main > 1] == pytest.approx(68)  # back on only at the setpoint
    assert main[-1] > 0
    # No stove heat reaches the addition.
    assert addition == pytest.approx(planner.hold().heat_btu_per_h[1], abs=1) and addition.min() > 0


def test_house_cools_when_the_pumps_are_too_small_and_a_fire_helps(settings):
    planner = Planner(settings, House(settings).create_constant_day(-25))
    alone = planner.hold()
    assert alone.room_temp_f[0].min() < 67
    assert planner.solve(planner.light_fire(2, 12)).room_temp_f[0].min() >= alone.room_temp_f[0].min() - 0.01
    assert planner.optimize()[1] is not None
