"""Houses: their description, their heat loss and their simulation. See docs/house-model.md.

  building      Building and its parts, which describe a house whether or not everything about it is known.
  weather       Site, the weather around it.
  simulation    HouseSimulation and ZoneSimulation, which step it through the hours.
  heat_loss     Its steady heat loss, and how it responds to heat.
  ochre_model   Translation of a zone into the terms of OCHRE, which simulates it.
  ochre_loader  Import of OCHRE.

All but the first need the extra "house". They are loaded when first used, because OCHRE takes a second to import.
"""

import importlib

from birches.house.building import (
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

_SIMULATOR_MODULES = {
    "ZoneLoss": "heat_loss",
    "ZoneResponse": "heat_loss",
    "compute_buildings_ua": "heat_loss",
    "compute_zone_loss": "heat_loss",
    "compute_zone_response": "heat_loss",
    "HouseResult": "simulation",
    "HouseSimulation": "simulation",
    "ZoneSimulation": "simulation",
    "Site": "weather",
}

__all__ = [
    "AtticConstruction",
    "Building",
    "FoundationConstruction",
    "FoundationType",
    "HouseResult",
    "HouseSimulation",
    "Opening",
    "OpeningType",
    "Side",
    "Site",
    "UnlistedWindows",
    "WallConstruction",
    "WindowType",
    "Zone",
    "ZoneHeating",
    "ZoneLoss",
    "ZoneResponse",
    "ZoneSimulation",
    "compute_buildings_ua",
    "compute_zone_loss",
    "compute_zone_response",
]


def __getattr__(name: str):
    if name not in _SIMULATOR_MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    importlib.import_module("birches.house.ochre_loader")  # Explains what to install if OCHRE is missing.
    return getattr(importlib.import_module(f"birches.house.{_SIMULATOR_MODULES[name]}"), name)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
