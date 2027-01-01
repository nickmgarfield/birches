"""Shows what replacing the heaters of an old Maine house has cost and saved since 2020, and will by 2035.

Usage: python examples/replace_old_heaters.py

The house is that of examples/renovate_old_house.py as it is today. Until 2020, kerosene heaters on the outside walls
and electric space heaters kept it warm. Then three ductless heat pumps went in for $16,000 and a wood stove for
$4,000, which burns two cords of hardwood a year. The program compares three ways the years since could have gone:

- the heat pumps and the stove,
- the old kerosene heaters, which would have cost nothing to keep,
- a propane boiler, the usual choice for a new house where there is no gas.

Each winter is priced at what energy cost in Maine that winter. From the winter of 2026-27 on, every price rises by
the same small share a year. The program also asks what somebody would have expected in 2020, by letting the prices of
the winter before rise the same way, and compares that with what happened.

What the numbers leave out: every winter has the weather of the same year, the equipment does not age, nothing is
repaired or cleaned, money costs no interest, and there are no rebates. The grid stays as clean as it was in 2023.
"""

import numpy as np

import birches
from birches import EnergySource, HeatPumpSystemType, StoveType
from birches.common.units import BTU_PER_KWH

# Hours of a year in each 5 F of outdoor temperature, by the middle of the step. Counted at the airport of Augusta,
# Maine, from July 2024 to June 2025, as in examples/compare_heaters.py.
OUTDOOR_TEMPS_F = np.arange(-7.5, 60, 5)
HOURS = np.array([1, 21, 26, 89, 240, 452, 543, 413, 642, 773, 644, 507, 788, 752])
# Heat loss of the house at the outdoor temperature beside it, as examples/renovate_old_house.py prints it.
DESIGN_LOAD_BTU_PER_H, DESIGN_TEMP_F = 49_800, 5
ROOM_TEMP_F = 68
# ASSUMED: sun, people and appliances heat the house in warmer weather than this.
BALANCE_TEMP_F = 60

# The first winter with the new heaters ended in 2021. Winters are named by the year in which they end.
FIRST_WINTER, LAST_KNOWN_WINTER, LAST_WINTER = 2021, 2026, 2035
# Prices for homes in Maine from October to March, from the US Energy Information Administration. Electricity in
# dollars per kWh is the revenue divided by the sales of form EIA-861M
# (https://www.eia.gov/electricity/data/eia861m/). Heating oil and propane in dollars per gallon are the averages of the
# weekly survey (https://www.eia.gov/petroleum/heatingoilpropane/).
WINTERS = (2020, 2021, 2022, 2023, 2024, 2025, 2026)
ELECTRICITY_PRICES = (0.173, 0.165, 0.195, 0.248, 0.268, 0.263, 0.294)
OIL_PRICES = (2.63, 2.18, 3.51, 4.60, 3.89, 3.43, 3.73)
PROPANE_PRICES = (2.47, 2.73, 3.34, 3.32, 3.13, 3.37, 3.29)
# ASSUMED: kerosene costs this much more than heating oil. The state's survey had it $0.42 higher in February 2014 and
# $1.00 higher in late 2026 (https://www.maine.gov/energy/heating-fuel-prices).
KEROSENE_PREMIUM = 0.80
# ASSUMED: dollars for a cord of split hardwood, delivered, rising evenly from 2020 to 2026.
WOOD_PRICES = tuple(np.linspace(250, 350, len(WINTERS)).round())
# ASSUMED: what every price rises by in a year once the known winters end.
YEARLY_RISE = 0.02

FUELS = {fuel.source: fuel for fuel in (birches.KEROSENE, birches.PROPANE, birches.WOOD)}
# Dollars to install. ASSUMED: the propane boiler, with its tank, piping and radiators.
INSTALL_COSTS = {"Heat pumps and wood stove": 16_000 + 4_000, "Kerosene heaters": 0, "Propane boiler": 15_000}

# ASSUMED: two kerosene heaters of this size with an efficiency of 87%, and electric space heaters that gave this share
# of the heat, in the rooms that the kerosene heaters did not reach.
KEROSENE_HEATERS = birches.HeaterGroup(birches.Furnace(30_000, 0.87, fuel=birches.KEROSENE), 2)
SPACE_HEATER_SHARE = 0.15
# ASSUMED: the size of the heat pumps. Electric space heaters make up for what they cannot deliver.
HEAT_PUMPS = birches.HeaterGroup(
    birches.InstalledHeatPump.from_system_type(birches.HeatPump(22_000), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE), 3
)
# ASSUMED: the stove burns in the coldest hours of the year, at its usual fire in lb of dry wood per hour.
STOVE = birches.InstalledWoodStove.from_type(StoveType.NONCATALYTIC)
CORDS_A_YEAR = 2
STOVE_BURN_RATE_LB_PER_H = 3
PROPANE_BOILER = birches.CondensingBoiler(85_000, fuel=birches.PROPANE)


def compute_load() -> np.ndarray:
    """Computes the heat that the house needs, which grows with the cold.

    Returns:
        np.ndarray: Heat in Btu/h at each of OUTDOOR_TEMPS_F.
    """
    return DESIGN_LOAD_BTU_PER_H * (BALANCE_TEMP_F - OUTDOOR_TEMPS_F) / (ROOM_TEMP_F - DESIGN_TEMP_F)


def _run(heater: birches.Heater, load: np.ndarray, hours: np.ndarray) -> tuple[float, float]:
    """Runs a heater through some hours of the year. Returns the fuel in Btu and the electricity in kWh."""
    result = heater.run_at_load(load, outdoor_temp_f=OUTDOOR_TEMPS_F)
    # Electric space heaters make up for what the heater cannot deliver.
    electricity_kw = result.power_kw + result.unmet_load_btu_per_h / BTU_PER_KWH
    return float(hours @ result.fuel_btu_per_h), float(hours @ electricity_kw)


def compute_yearly_use() -> dict[str, dict[EnergySource, float]]:
    """Runs each set of heaters through a year.

    Returns:
        dict[str, dict[EnergySource, float]]: The kWh, gallons and cords that a year takes, by the name of the heaters.
    """
    load = compute_load()
    kerosene_btu, electricity_kwh = _run(KEROSENE_HEATERS, (1 - SPACE_HEATER_SHARE) * load, HOURS)
    electricity_kwh += HOURS @ (SPACE_HEATER_SHARE * load) / BTU_PER_KWH
    old = {
        EnergySource.ELECTRICITY: electricity_kwh,
        EnergySource.KEROSENE: kerosene_btu / birches.KEROSENE.btu_per_unit,
    }

    # The stove burns through its wood in the coldest hours, and the heat pumps give the rest of the heat.
    fire = STOVE.run_at_burn_rate(STOVE_BURN_RATE_LB_PER_H)
    fire_hours = CORDS_A_YEAR * birches.WOOD.btu_per_unit / float(fire.fuel_btu_per_h)
    hours_before = np.concatenate([[0], np.cumsum(HOURS)[:-1]])
    stove_hours = np.clip(fire_hours - hours_before, 0, HOURS)
    beside_stove = np.maximum(load - float(fire.heat_btu_per_h), 0)
    electricity_kwh = _run(HEAT_PUMPS, beside_stove, stove_hours)[1] + _run(HEAT_PUMPS, load, HOURS - stove_hours)[1]
    new = {EnergySource.ELECTRICITY: electricity_kwh, EnergySource.WOOD: float(CORDS_A_YEAR)}

    propane_btu, electricity_kwh = _run(PROPANE_BOILER, load, HOURS)
    boiler = {
        EnergySource.ELECTRICITY: electricity_kwh,
        EnergySource.PROPANE: propane_btu / birches.PROPANE.btu_per_unit,
    }
    return dict(zip(INSTALL_COSTS, (new, old, boiler), strict=True))


def list_prices(last_known_winter: int = LAST_KNOWN_WINTER) -> dict[EnergySource, np.ndarray]:
    """Lists the price of each kind of energy in every winter from FIRST_WINTER to LAST_WINTER.

    Args:
        last_known_winter (int): The last winter whose prices are taken as they were. Later winters cost YEARLY_RISE
            more each year. 2020 gives what somebody would have expected when the heaters were replaced.

    Returns:
        dict[EnergySource, np.ndarray]: Dollars per kWh, gallon or cord, with a value for each winter.

    Raises:
        ValueError: The prices of that winter are not in WINTERS.
    """
    if last_known_winter not in WINTERS:
        raise ValueError(f"last_known_winter must be one of {WINTERS}, not {last_known_winter}.")
    known = {
        EnergySource.ELECTRICITY: np.array(ELECTRICITY_PRICES),
        EnergySource.KEROSENE: np.array(OIL_PRICES) + KEROSENE_PREMIUM,
        EnergySource.PROPANE: np.array(PROPANE_PRICES),
        EnergySource.WOOD: np.array(WOOD_PRICES),
    }
    winters = np.arange(FIRST_WINTER, LAST_WINTER + 1)
    last = WINTERS.index(last_known_winter)
    years_after = np.maximum(winters - last_known_winter, 0)
    return {
        source: prices[np.minimum(winters - WINTERS[0], last)] * (1 + YEARLY_RISE) ** years_after
        for source, prices in known.items()
    }


def compute_yearly_emissions(use: dict[EnergySource, float]) -> float:
    """Computes the greenhouse gases of a year of heating.

    Args:
        use (dict[EnergySource, float]): The kWh, gallons and cords of a year.

    Returns:
        float: Emissions in lb of equivalent CO2.
    """
    emissions_lb = 0.0
    for source, amount in use.items():
        if source is EnergySource.ELECTRICITY:
            emissions_lb += float(birches.compute_emissions(source, 0.0, amount))
        else:
            emissions_lb += float(birches.compute_emissions(source, amount * FUELS[source].btu_per_unit))
    return emissions_lb


def replace_old_heaters(last_known_winter: int = LAST_KNOWN_WINTER) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Adds up the money spent and the greenhouse gases emitted by each set of heaters, winter after winter.

    Args:
        last_known_winter (int): The last winter whose prices are taken as they were, as in list_prices().

    Returns:
        dict[str, tuple[np.ndarray, np.ndarray]]: By the name of the heaters, the dollars spent by the end of each
        winter from FIRST_WINTER to LAST_WINTER, with the installation, and the lb of equivalent CO2 emitted by then.
    """
    prices = list_prices(last_known_winter)
    winter_count = LAST_WINTER - FIRST_WINTER + 1
    totals = {}
    for name, use in compute_yearly_use().items():
        yearly_cost = sum(amount * prices[source] for source, amount in use.items())
        emissions_lb = compute_yearly_emissions(use) * np.arange(1, winter_count + 1)
        totals[name] = INSTALL_COSTS[name] + np.cumsum(yearly_cost), emissions_lb
    return totals


def main() -> None:
    """Prints what each set of heaters uses in a year, and what it has cost and emitted by now and by 2035."""
    use = compute_yearly_use()
    totals, expected = replace_old_heaters(), replace_old_heaters(WINTERS[0])
    today, end = LAST_KNOWN_WINTER - FIRST_WINTER, LAST_WINTER - FIRST_WINTER
    units = {EnergySource.ELECTRICITY: "kWh", EnergySource.WOOD: "cords"}
    print("A year of heat takes:")
    for name, amounts in use.items():
        parts = [
            f"{amount:,.0f} {units.get(source, 'gallons of ' + source.value)}" for source, amount in amounts.items()
        ]
        print(f"{name:<27}{' and '.join(parts)}")
    print()
    header = f"{'':<27}{'spent by ' + str(LAST_KNOWN_WINTER):>15}{'expected in 2020':>18}{'by ' + str(LAST_WINTER):>10}"
    print(header + f"{'tons of CO2 a year':>20}")
    for name, (dollars, emissions_lb) in totals.items():
        print(
            f"{name:<27}{f'${round(dollars[today], -2):,.0f}':>15}{f'${round(expected[name][0][today], -2):,.0f}':>18}",
            end="",
        )
        print(f"{f'${round(dollars[end], -2):,.0f}':>10}{emissions_lb[0] / 2000:20.1f}")
    print()
    new, old = (totals[name][0] for name in ("Heat pumps and wood stove", "Kerosene heaters"))
    winters = np.arange(FIRST_WINTER, LAST_WINTER + 1)
    paid = winters[new < old]
    if not len(paid):
        print(f"Against the kerosene heaters, the heat pumps and the stove do not pay for themselves by {LAST_WINTER}.")
    else:
        verb = "paid" if paid[0] <= LAST_KNOWN_WINTER else "will have paid"
        print(f"Against the kerosene heaters, the heat pumps and the stove {verb} for themselves by the end of the")
        print(f"winter of {paid[0] - 1}-{paid[0] % 100}.")
    saved = round(old[end] - new[end], -2)
    saved_tons = (totals["Kerosene heaters"][1][end] - totals["Heat pumps and wood stove"][1][end]) / 2000
    print(f"By {LAST_WINTER} they will have saved ${saved:,.0f} and {saved_tons:.0f} tons of CO2.")


if __name__ == "__main__":
    main()
