"""Building Insulation, Resilience, Carbon and Heating Equipment Simulator.

Physics-based performance models of houses and their heating equipment. The main classes can be used from here, such as
birches.HeatPump. Everything else is in the submodule named after it:

  heat_pump        Heat pumps in the laboratory and in homes, their cycle and their refrigerant.
  boiler           Oil boilers and condensing boilers.
  furnace          Furnaces and ducts.
  stove            Wood stoves.
  electric_heater  Baseboards and other resistance heaters.
  heater           What all heating equipment has in common.
  fuel             Oil, propane, natural gas and wood, and the heat that the flue gas carries away.
  emissions        Greenhouse gases.
  house            Description, heat loss and simulation of houses.
  common           Units, checks and other tools that the models share.
"""

from birches import house
from birches.boiler import Boiler, BoilerControl, CondensingBoiler, OilBoiler
from birches.common.checks import CalibrationWarning
from birches.electric_heater import ElectricHeater
from birches.emissions import WoodCarbon, compute_emissions
from birches.fuel import NATURAL_GAS, OIL, PROPANE, WOOD, Fuel
from birches.furnace import DuctLocation, DuctSystem, Furnace
from birches.heat_pump import HeatPump, HeatPumpConstants, HeatPumpSystemType, InstalledHeatPump
from birches.heater import EnergySource, Heater, HeaterGroup, OperatingPoint, ZoneHeater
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
)
from birches.stove import InstalledWoodStove, StoveType, WoodStove

# These need OCHRE, so they are loaded when first used.
_SIMULATOR_NAMES = ("HouseSimulation", "Site", "ZoneSimulation")

__all__ = [
    "AtticConstruction", "Boiler", "BoilerControl", "Building", "CalibrationWarning", "CondensingBoiler",
    "DuctLocation", "DuctSystem", "ElectricHeater", "EnergySource", "FoundationConstruction", "FoundationType", "Fuel",
    "Furnace", "Heater", "HeaterGroup", "HeatPump", "HeatPumpConstants", "HeatPumpSystemType", "HouseSimulation",
    "InstalledHeatPump", "InstalledWoodStove", "NATURAL_GAS", "OIL", "OilBoiler", "Opening", "OpeningType",
    "OperatingPoint", "PROPANE", "Side", "Site", "StoveType", "UnlistedWindows", "WallConstruction", "WindowType",
    "WOOD", "WoodCarbon", "WoodStove", "Zone", "ZoneHeater", "ZoneSimulation", "compute_emissions",
]  # fmt: skip
# Left out where OCHRE is missing, as in birches.house.
__all__ = [name for name in __all__ if name not in _SIMULATOR_NAMES or name in house.__all__]


def __getattr__(name: str) -> object:
    if name not in _SIMULATOR_NAMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(house, name)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
