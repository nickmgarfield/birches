"""Shows how seven ways to heat an average Maine house get through a power outage on a cold day.

Usage: python examples/ride_out_outage.py

It needs only `pip install birches`. For another house, outage or backup supply, change the numbers in capital letters.

The table says what each heater draws while it runs, how warm it keeps the house on a home battery once the house has
cooled as far as it will, and how long the battery lasts. When it is empty, the house cools as it does without heat. The
electricity is that of running: motors draw several times more for a moment as they start, which the battery's inverter
must also supply.
"""

import birches
from birches import HeatPumpSystemType, StoveType

# Average heat loss of homes in a study of heat pumps in Maine, at the outdoor temperature beside it.
# https://www.efficiencymaine.com/docs/Efficiency_Maine_Whole_Home_Heat_Pump_Study_2026.pdf
DESIGN_LOAD_BTU_PER_H, DESIGN_TEMP_F = 25_700, 5
# ASSUMED: sun, people and appliances heat the house in warmer weather than this. In an outage they are left out.
BALANCE_TEMP_F = 60

# ASSUMED: the weather of the outage, and the setting of the thermostat.
OUTDOOR_TEMP_F = 5
SETTING_F = 68

# ASSUMED: a home battery, by the electricity that it holds and the most that it gives at once.
BATTERY_KWH = 13.5
BATTERY_KW = 5.0

# ASSUMED: the size of each heater, about what an installer would choose for this house.
HEATERS = {
    "Ductless heat pumps": birches.HeaterGroup(
        birches.InstalledHeatPump.from_system_type(birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE), 2
    ),
    "Central heat pump": birches.InstalledHeatPump.from_system_type(
        birches.HeatPump(41_000), HeatPumpSystemType.DUCTED
    ),
    "Natural gas boiler": birches.CondensingBoiler(60_000, fuel=birches.NATURAL_GAS),
    "Propane furnace": birches.Furnace(60_000, rated_efficiency=0.95),
    "Oil boiler": birches.OilBoiler(85_000),
    "Electric baseboards": birches.ElectricHeater(60_000),
}
# ASSUMED: a stove's usual fire, in lb of dry wood per hour.
STOVE_BURN_RATE_LB_PER_H = 3


def ride_out_outage() -> dict[str, tuple[float, float, float]]:
    """Runs every heater on the battery.

    Returns:
        dict[str, tuple[float, float, float]]: By the name of the heater: the kW that it draws while it heats the house
        on the grid, the temperature in F at which the house settles on the battery, and the hours that the battery
        lasts there.
    """
    loss_btu_per_h_per_f = DESIGN_LOAD_BTU_PER_H / (BALANCE_TEMP_F - DESIGN_TEMP_F)
    load_btu_per_h = loss_btu_per_h_per_f * (SETTING_F - OUTDOOR_TEMP_F)
    house = {
        "heat_loss_btu_per_h_per_f": loss_btu_per_h_per_f,
        "outdoor_temp_f": OUTDOOR_TEMP_F,
        "setting_f": SETTING_F,
    }
    rows = {}
    for name, heater in HEATERS.items():
        draw_kw = heater.compute_running_power(load_btu_per_h, outdoor_temp_f=OUTDOOR_TEMP_F, room_temp_f=SETTING_F)
        on_battery = birches.HeaterOnBackup(heater, max_power_kw=BATTERY_KW)
        room_temp_f = birches.compute_holding_temp(on_battery, **house)
        held = on_battery.run_at_load(
            loss_btu_per_h_per_f * (room_temp_f - OUTDOOR_TEMP_F),
            outdoor_temp_f=OUTDOOR_TEMP_F,
            room_temp_f=room_temp_f,
        )
        rows[name] = (float(draw_kw), float(room_temp_f), birches.compute_supply_hours(held.power_kw, BATTERY_KWH))
    # A stove needs no electricity, so its heat is a gain.
    stove = birches.InstalledWoodStove.from_type(StoveType.NONCATALYTIC)
    stove_btu_per_h = stove.run_at_burn_rate(STOVE_BURN_RATE_LB_PER_H).heat_btu_per_h
    rows["Wood stove"] = (0.0, float(birches.compute_holding_temp(None, gains_btu_per_h=stove_btu_per_h, **house)), 0.0)
    rows["No heat"] = (0.0, float(birches.compute_holding_temp(None, **house)), 0.0)
    return rows


def main() -> None:
    """Prints the table, warmest house first."""
    print(f"{OUTDOOR_TEMP_F} F outdoors, and a battery of {BATTERY_KWH} kWh that gives {BATTERY_KW:.0f} kW.")
    print(f"{'':<22}{'draws':>8}{'holds':>8}{'for':>11}")
    for name, (draw_kw, room_temp_f, hours) in sorted(
        ride_out_outage().items(), key=lambda item: (-item[1][1], -item[1][2])
    ):
        lasts = f"{hours:5.0f} hours" if draw_kw else "as long as the wood" if "stove" in name else ""
        draw = f"{draw_kw:5.1f} kW" if draw_kw else "-"
        print(f"{name:<22}{draw:>8}{room_temp_f:6.0f} F  {lasts}".rstrip())


if __name__ == "__main__":
    main()
