"""Compares a year of heating an average Maine house with heat pumps, oil, propane, gas, wood and electric baseboards.

Usage: python examples/compare_heaters.py

It needs only `pip install birches`. To compare heaters in another house, change the numbers in capital letters.

The costs are those of energy alone, without equipment, installation or service. The greenhouse gases of electricity are
those of the average power plant in New England. compute_emissions() accepts another figure for other grids, and offers
two more ways to count the carbon in wood.
"""

import numpy as np

import birches
from birches import EnergySource, HeatPumpSystemType, StoveType
from birches.common.units import BTU_PER_KWH

# Hours of a year in each 5 F of outdoor temperature, by the middle of the step. Counted at the airport of Augusta,
# Maine, from July 2024 to June 2025, in data/augusta_weather.csv. In warmer hours the heating is off.
OUTDOOR_TEMPS_F = np.arange(-7.5, 60, 5)
HOURS = np.array([1, 21, 26, 89, 240, 452, 543, 413, 642, 773, 644, 507, 788, 752])

# Average heat loss of homes in a study of heat pumps in Maine, at the outdoor temperature beside it.
# https://www.efficiencymaine.com/docs/Efficiency_Maine_Whole_Home_Heat_Pump_Study_2026.pdf
DESIGN_LOAD_BTU_PER_H, DESIGN_TEMP_F = 25_700, 5
# ASSUMED: sun, people and appliances heat the house in warmer weather than this.
BALANCE_TEMP_F = 60

# Dollars per kWh, gallon, therm or cord. Averages for homes in Maine from the US Energy Information Administration: the
# week of December 21, 2026 for oil and propane, January to October 2026 for electricity
# (https://www.eia.gov/electricity/monthly/), and the winter to March 2026 for gas. The oil and propane are from
# https://www.eia.gov/petroleum/heatingoilpropane/, and the gas from
# https://www.eia.gov/dnav/ng/ng_pri_sum_dcu_nus_m.htm.
# ASSUMED: the price of wood.
PRICES = {
    EnergySource.ELECTRICITY: 0.303,
    EnergySource.OIL: 4.71,
    EnergySource.PROPANE: 3.61,
    EnergySource.NATURAL_GAS: 1.69,
    EnergySource.WOOD: 350,
}
FUELS = {fuel.source: fuel for fuel in (birches.OIL, birches.PROPANE, birches.NATURAL_GAS, birches.WOOD)}

# ASSUMED: the size of each heater, about what an installer would choose for this house.
HEATERS = {
    "Ductless heat pumps": birches.HeaterGroup(
        birches.InstalledHeatPump.from_system_type(birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE), 2
    ),
    "Central heat pump": birches.InstalledHeatPump.from_system_type(
        birches.HeatPump(41_000), HeatPumpSystemType.DUCTED
    ),
    "Natural gas boiler": birches.CondensingBoiler(60_000, fuel=birches.NATURAL_GAS),
    "Propane boiler": birches.CondensingBoiler(60_000, fuel=birches.PROPANE),
    "Oil boiler": birches.OilBoiler(85_000),
    "Electric baseboards": birches.ElectricHeater(60_000),
}
# ASSUMED: a stove's usual fire, in lb of dry wood per hour.
STOVE_BURN_RATE_LB_PER_H = 3


def compute_load() -> np.ndarray:
    """Computes the heat that the house needs, which grows with the cold.

    Returns:
        np.ndarray: Heat in Btu/h at each of OUTDOOR_TEMPS_F.
    """
    return DESIGN_LOAD_BTU_PER_H * (BALANCE_TEMP_F - OUTDOOR_TEMPS_F) / (BALANCE_TEMP_F - DESIGN_TEMP_F)


def compute_bill(source: EnergySource, fuel_btu: float, electricity_kwh: float) -> tuple[float, float]:
    """Computes the cost and the greenhouse gases of a year.

    Args:
        source (EnergySource): Main source of energy.
        fuel_btu (float): Fuel burned.
        electricity_kwh (float): Electricity used, including that of pumps and fans.

    Returns:
        tuple[float, float]: Dollars, and lb of equivalent CO2.
    """
    dollars = electricity_kwh * PRICES[EnergySource.ELECTRICITY]
    if source in FUELS:
        dollars += fuel_btu / FUELS[source].btu_per_unit * PRICES[source]
    return dollars, float(birches.compute_emissions(source, fuel_btu, electricity_kwh))


def compare_heaters() -> dict[str, tuple[float, float]]:
    """Runs every heater through the year.

    Returns:
        dict[str, tuple[float, float]]: Dollars and lb of equivalent CO2 a year, by the name of the heater.
    """
    load = compute_load()
    bills = {}
    for name, heater in HEATERS.items():
        result = heater.run_at_load(load, outdoor_temp_f=OUTDOOR_TEMPS_F)
        # Electric baseboards make up for what the heater cannot deliver.
        electricity_kw = result.power_kw + result.unmet_load_btu_per_h / BTU_PER_KWH
        bills[name] = compute_bill(heater.energy_source, HOURS @ result.fuel_btu_per_h, HOURS @ electricity_kw)
    # A stove follows its fire instead of the load, so its efficiency alone says how much wood the heat takes.
    stove = birches.InstalledWoodStove.from_type(StoveType.NONCATALYTIC)
    efficiency = float(stove.run_at_burn_rate(STOVE_BURN_RATE_LB_PER_H).efficiency)
    bills["Wood stove"] = compute_bill(EnergySource.WOOD, HOURS @ load / efficiency, 0.0)
    return bills


def main() -> None:
    """Prints the cost and the greenhouse gases of each heater, cheapest first."""
    print(f"The house needs {HOURS @ compute_load() / 1e6:.0f} million Btu of heat a year.")
    for name, (dollars, emissions_lb) in sorted(compare_heaters().items(), key=lambda item: item[1]):
        print(f"{name:<22}${dollars:6,.0f}{emissions_lb:8,.0f} lb CO2")


if __name__ == "__main__":
    main()
