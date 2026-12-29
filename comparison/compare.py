"""Compares the yearly cost and greenhouse gases of heating a house in different ways.

Usage: python -m comparison.compare "address" [--year 1900] [--wood-carbon neutral|regrowth|stack]

The web page of homescan shows the same costs, with prices that can be changed. Electricity is counted as in New
England. For the ways to count wood, see docs/emissions-model.md.
"""

import argparse
import io
from typing import NamedTuple

import numpy as np
import pandas as pd

from birches.building import Building
from birches.emissions import WoodCarbon, compute_emissions
from birches.heater import EnergySource
from comparison.demand import Demand, compute_demands, convert_typical_year
from comparison.systems import FUEL_UNITS, SYSTEMS
from studies import DATA_DIR

# The survey has no price for wood. This is a usual one for a cord of seasoned hardwood in New England.
_WOOD_CORD = 350.0
FUELS = ("electricity_kwh", "gas_therm", "oil_gallon", "propane_gallon", "wood_cord")
RANGE = ("low", "middle", "high")
_REGIONS = (
    "United States", "New England", "Central Atlantic", "Lower Atlantic", "Midwest", "Gulf Coast", "Rocky Mountain",
)  # fmt: skip


class LocalPrices(NamedTuple):
    """Average prices for homes in a state.

    Attributes:
        dollars: Price of each unit of the bill, by the names in FUELS.
        areas: The larger region that a price comes from, where the state itself is not surveyed.
        notes: Origin and date of the prices.
    """

    dollars: dict[str, float]
    areas: dict[str, str]
    notes: list[str]


def load_prices(state: str) -> LocalPrices:
    """Loads the average prices of a state.

    Args:
        state (str): Two letters.

    Returns:
        LocalPrices: Prices, the wider area that some of them stand for, and notes on their sources.

    Raises:
        ValueError: There are no prices for the state.
    """
    text = (DATA_DIR / "fuel_prices.csv").read_text()
    notes = [line[2:] for line in text.splitlines() if line.startswith("#")]
    table = pd.read_csv(io.StringIO(text), comment="#", index_col="state")
    if state not in table.index:
        raise ValueError(f"There are no prices for {state}.")
    row = table.loc[state]
    areas = {
        fuel: row[area]
        for fuel, area in (("oil_gallon", "oil_area"), ("propane_gallon", "propane_area"), ("gas_therm", "gas_area"))
        if row[area] in _REGIONS
    }
    dollars = {fuel: float(row[fuel]) for fuel in FUELS if fuel in row} | {"wood_cord": _WOOD_CORD}
    return LocalPrices(dollars, areas, notes)


def compute_cost(amounts: dict[str, float], dollars: dict[str, float]) -> float:
    """Computes the cost of energy.

    Args:
        amounts (dict[str, float]): Energy used, by the names in FUELS.
        dollars (dict[str, float]): Price of one unit of each.

    Returns:
        float: Cost in dollars.
    """
    return sum(amount * dollars[fuel] for fuel, amount in amounts.items())


def compute_greenhouse_gases(amounts: dict[str, float], wood_carbon: WoodCarbon = WoodCarbon.REGROWTH) -> float:
    """Computes the greenhouse gases from energy used in New England.

    Args:
        amounts (dict[str, float]): Energy used, by the names in FUELS.
        wood_carbon (WoodCarbon): How to count the CO2 from wood.

    Returns:
        float: Emissions in lb of equivalent CO2.
    """
    total = compute_emissions(EnergySource.ELECTRICITY, 0.0, amounts.get("electricity_kwh", 0.0))
    for source, (unit, btu) in FUEL_UNITS.items():
        total += compute_emissions(source, amounts.get(unit, 0.0) * btu, wood_carbon=wood_carbon)
    return float(total)


def describe_systems(demands: dict[str, Demand]) -> list[dict]:
    """Computes what each system would use in a year.

    Args:
        demands (dict[str, Demand]): Heat needed by the house if it loses little, a middling amount or much, by the
            names in RANGE.

    Returns:
        list[dict]: For each system its name, its size and the energy it uses. Heat pumps also get a good and a poor
        installation.
    """
    described = []
    for system in SYSTEMS:
        uses = {name: system.run(demand, 50) for name, demand in demands.items()}
        entry = {
            "key": system.key,
            "name": system.name,
            "size": uses["middle"].size,
            "backup_share": uses["middle"].backup_share,
            "amounts": {name: use.amounts for name, use in uses.items()},
        }
        if system.has_spread:
            entry["good_install"] = system.run(demands["middle"], 75).amounts
            entry["poor_install"] = system.run(demands["middle"], 25).amounts
        described.append(entry)
    return described


def compare(buildings: dict[str, Building], typical_year: pd.DataFrame, latitude: float, longitude: float, state: str):
    """Compares all systems for one house.

    Args:
        buildings (dict[str, Building]): Likely versions of the house that lose little, a middling amount or much heat,
            by the names in RANGE.
        typical_year (pd.DataFrame): Weather file of ResStock for the county.
        latitude (float): Latitude in degrees.
        longitude (float): Longitude in degrees.
        state (str): Two letters.

    Returns:
        dict: A dictionary that can be written as JSON, for the web page.
    """
    weather = convert_typical_year(typical_year, latitude, longitude)
    demands = dict(zip(buildings, compute_demands(list(buildings.values()), weather, latitude, longitude), strict=True))
    prices = load_prices(state)
    return {
        "heat_btu": {name: demand.total_btu for name, demand in demands.items()},
        "design_temp_f": demands["middle"].design_temp_f,
        "design_heat_btu_per_h": demands["middle"].design_heat_btu_per_h,
        "average_winter_temp_f": float(np.mean(weather["outdoor_temp_f"][weather.index.month.isin((12, 1, 2))])),
        "systems": describe_systems(demands),
        "prices": prices._asdict(),
    }


def main() -> None:
    """Prints the comparison for an address.

    Raises:
        SystemExit: There is no weather file for the county.
    """
    from homescan import scan  # Only this program needs to look up addresses.

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("address")
    parser.add_argument("--year", type=int, help="year built")
    parser.add_argument(
        "--wood-carbon", type=WoodCarbon, default=WoodCarbon.REGROWTH, help="neutral, regrowth or stack"
    )
    options = parser.parse_args()
    result = scan.scan(options.address, Building(zones=(), year_built=options.year))["heating"]
    if result is None:
        raise SystemExit("There is no weather file for this county.")
    dollars = result["prices"]["dollars"]
    heat = result["heat_btu"]
    low, middle, high = (heat[name] / 1e6 for name in RANGE)
    print(f"Heat needed in a year: {middle:.0f} million Btu ({low:.0f} to {high:.0f})")
    rows = [
        (
            entry["name"],
            compute_greenhouse_gases(entry["amounts"]["middle"], options.wood_carbon),
            *(compute_cost(entry["amounts"][name], dollars) for name in ("middle", "low", "high")),
        )
        for entry in result["systems"]
    ]
    for name, gases_lb, middle, low, high in sorted(rows, key=lambda row: row[2]):
        print(f"{name:22} ${middle:6,.0f} a year   (${low:,.0f} to ${high:,.0f})   {gases_lb:7,.0f} lb CO2")


if __name__ == "__main__":
    main()
