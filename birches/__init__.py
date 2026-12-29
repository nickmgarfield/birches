"""Building Insulation, Resilience, Carbon and Heating Equipment Simulator.

Physics-based performance models of houses and their heating equipment. The main classes can be used from here, such as
birches.HeatPump. Everything else is in the submodule named after it:

  heat_pump        Heat pumps in the laboratory and in homes, their cycle and their refrigerant.
  boiler           Oil boilers and condensing boilers.
  furnace          Propane furnaces and ducts.
  stove            Wood stoves.
  electric_heater  Baseboards and other resistance heaters.
  heater           What all heating equipment has in common.
  fuel             Propane, natural gas and oil, and the heat that their flue gas carries away.
  emissions        Greenhouse gases.
  house            Description, heat loss and simulation of houses.
  common           Units, checks and other tools that the models share.
"""

from birches import house
from birches.boiler import BoilerControl, CondensingBoiler, OilBoiler
from birches.common.checks import CalibrationWarning
from birches.electric_heater import ElectricHeater
from birches.emissions import WoodCarbon, compute_emissions
from birches.fuel import NATURAL_GAS, PROPANE, Fuel
from birches.furnace import DuctLocation, DuctSystem, PropaneFurnace
from birches.heat_pump import HeatPump, HeatPumpConstants, HeatPumpSystemType, InstalledHeatPump
from birches.heater import EnergySource, Heater, HeaterGroup, OperatingPoint
from birches.house import (
    AtticConstruction,
    Building,
    FoundationConstruction,
    FoundationType,
    Opening,
    OpeningType,
    Side,
    UnlistedWindows,
    WallConstruction,
    WindowType,
    Zone,
    ZoneHeating,
)
from birches.stove import StoveType, WoodStove

# These need OCHRE, so they are loaded when first used.
_SIMULATOR_NAMES = ("HouseSimulation", "Site", "ZoneSimulation")

__all__ = [
    "AtticConstruction", "BoilerControl", "Building", "CalibrationWarning", "CondensingBoiler", "DuctLocation",
    "DuctSystem", "ElectricHeater", "EnergySource", "FoundationConstruction", "FoundationType", "Fuel", "HeatPump",
    "HeatPumpConstants", "HeatPumpSystemType", "Heater", "HeaterGroup", "HouseSimulation", "InstalledHeatPump",
    "NATURAL_GAS", "OilBoiler", "Opening", "OpeningType", "OperatingPoint", "PROPANE", "PropaneFurnace", "Side", "Site",
    "StoveType", "UnlistedWindows", "WallConstruction", "WindowType", "WoodCarbon", "WoodStove", "Zone", "ZoneHeating",
    "ZoneSimulation", "compute_emissions",
]  # fmt: skip


def __getattr__(name: str):
    if name not in _SIMULATOR_NAMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(house, name)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
