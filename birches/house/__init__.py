"""Houses: their description, their heat loss and their simulation. See docs/house-model.md.

  building         Building and its parts, which describe a house whether or not everything about it is known.
  geometry         Areas of its walls, windows, roof and foundation.
  weather          Site, the weather around it.
  simulation       HouseSimulation, which steps a house and its heaters through the hours.
  zone_simulation  ZoneSimulation, which does so for one zone.
  heat_loss        Its steady heat loss, and how it responds to heat.
  ochre_model      Translation of a zone into the terms of OCHRE, which simulates it.
  ochre_loader     Import of OCHRE.

All but the first two need the extra "house". They are loaded when first used, because OCHRE takes a second to import.
"""

import importlib
import importlib.util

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
)
from birches.house.geometry import SurfaceAreas, compute_surface_areas

_SIMULATOR_MODULES = {
    "ZoneLoss": "heat_loss",
    "ZoneResponse": "heat_loss",
    "compute_buildings_ua": "heat_loss",
    "compute_zone_loss": "heat_loss",
    "compute_zone_response": "heat_loss",
    "HouseResult": "simulation",
    "HouseSimulation": "simulation",
    "ZoneSimulation": "zone_simulation",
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
    "SurfaceAreas",
    "UnlistedWindows",
    "WallConstruction",
    "WindowType",
    "Zone",
    "ZoneLoss",
    "ZoneResponse",
    "ZoneSimulation",
    "compute_buildings_ua",
    "compute_surface_areas",
    "compute_zone_loss",
    "compute_zone_response",
]
# `from birches.house import *` asks for every name here, so those that need OCHRE are left out where it is missing.
if importlib.util.find_spec("ochre") is None:
    __all__ = [name for name in __all__ if name not in _SIMULATOR_MODULES]


def __getattr__(name: str) -> object:
    if name not in _SIMULATOR_MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    importlib.import_module("birches.house.ochre_loader")  # Explains what to install if OCHRE is missing.
    return getattr(importlib.import_module(f"birches.house.{_SIMULATOR_MODULES[name]}"), name)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
