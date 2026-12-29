"""Compares the yearly cost and greenhouse gases of heating a house in different ways.

Usage: python -m comparison.compare ME [--config house.toml] [--wood-carbon neutral|regrowth|stack]

The house and its weather are those of heating/README.md, and the prices are the averages of the given state. Greenhouse
gases from electricity are counted as in New England. For the ways to count wood, see docs/emissions-model.md.
"""

import argparse
import io
from typing import NamedTuple

import pandas as pd

from birches.emissions import WoodCarbon, compute_emissions
from birches.heater import EnergySource
from comparison.demand import Demand
from comparison.systems import FUELS, SYSTEMS
from heating.data import load_weather
from heating.house import House
from heating.settings import Settings
from studies import DATA_DIR

# The survey has no price for wood. This is a usual one for a cord of seasoned hardwood in New England.
_WOOD_CORD = 350.0
ENERGY_NAMES = ("electricity_kwh", *FUELS)
_REGIONS = (
    "United States", "New England", "Central Atlantic", "Lower Atlantic", "Midwest", "Gulf Coast", "Rocky Mountain",
)  # fmt: skip


class LocalPrices(NamedTuple):
    """Average prices for homes in a state.

    Attributes:
        dollars: Price of each unit of the bill, by the names in ENERGY_NAMES.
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
    dollars = {fuel: float(row[fuel]) for fuel in ENERGY_NAMES if fuel in row} | {"wood_cord": _WOOD_CORD}
    return LocalPrices(dollars, areas, notes)


def compute_cost(amounts: dict[str, float], dollars: dict[str, float]) -> float:
    """Computes the cost of energy.

    Args:
        amounts (dict[str, float]): Energy used, by the names in ENERGY_NAMES.
        dollars (dict[str, float]): Price of one unit of each.

    Returns:
        float: Cost in dollars.
    """
    return sum(amount * dollars[fuel] for fuel, amount in amounts.items())


def compute_greenhouse_gases(amounts: dict[str, float], wood_carbon: WoodCarbon = WoodCarbon.REGROWTH) -> float:
    """Computes the greenhouse gases from energy used in New England.

    Args:
        amounts (dict[str, float]): Energy used, by the names in ENERGY_NAMES.
        wood_carbon (WoodCarbon): How to count the CO2 from wood.

    Returns:
        float: Emissions in lb of equivalent CO2.
    """
    total = compute_emissions(EnergySource.ELECTRICITY, 0.0, amounts.get("electricity_kwh", 0.0))
    for name, fuel in FUELS.items():
        fuel_btu = amounts.get(name, 0.0) * fuel.btu_per_unit
        total += compute_emissions(fuel.source, fuel_btu, wood_carbon=wood_carbon)
    return float(total)


class SystemYear(NamedTuple):
    """What one system would use in a year.

    Attributes:
        name: Name of the system.
        size: Description of the equipment.
        backup_share: Share of the heat that electric baseboards have to deliver.
        amounts: Energy used, by the names in ENERGY_NAMES, with an average installation.
        good_install: The same with a good installation, at the 75th percentile. None where no spread was measured.
        poor_install: The same with a poor one, at the 25th percentile.
    """

    name: str
    size: str
    backup_share: float
    amounts: dict[str, float]
    good_install: dict[str, float] | None = None
    poor_install: dict[str, float] | None = None


def compare_systems(demand: Demand) -> list[SystemYear]:
    """Computes what each system would use in a year.

    Args:
        demand (Demand): Heat needed by the house.

    Returns:
        list[SystemYear]: One entry for each of SYSTEMS, in their order.
    """
    years = []
    for system in SYSTEMS:
        use = system.run(demand, 50)
        spread = [system.run(demand, percentile).amounts for percentile in (75, 25)] if system.has_spread else []
        years.append(SystemYear(system.name, use.size, use.backup_share, use.amounts, *spread))
    return years


def main() -> None:
    """Prints the comparison for the house of the settings."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("state", help="two letters, for the prices of energy")
    parser.add_argument("--config", help="settings file to use instead of house.toml")
    parser.add_argument(
        "--wood-carbon", type=WoodCarbon, default=WoodCarbon.REGROWTH, help="neutral, regrowth or stack"
    )
    options = parser.parse_args()
    dollars = load_prices(options.state.upper()).dollars
    demand = Demand.from_house(House(Settings.load(options.config)), load_weather())
    print(f"Heat needed in a year: {demand.total_btu / 1e6:.0f} million Btu")
    for year in sorted(compare_systems(demand), key=lambda year: compute_cost(year.amounts, dollars)):
        gases_lb = compute_greenhouse_gases(year.amounts, options.wood_carbon)
        line = f"{year.name:22} ${compute_cost(year.amounts, dollars):6,.0f} a year   {gases_lb:7,.0f} lb CO2"
        if year.good_install:
            good, poor = (compute_cost(amounts, dollars) for amounts in (year.good_install, year.poor_install))
            line += f"   (${good:,.0f} to ${poor:,.0f}, by quality of installation)"
        print(line)


if __name__ == "__main__":
    main()
