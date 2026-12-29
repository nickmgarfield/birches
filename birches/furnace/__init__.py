"""Furnaces and the ducts that carry their heat. See docs/duct-propane-model.md.

furnace  Furnace, which is also a room heater if it has no ducts.
ducts    DuctSystem, and the heat that ducts lose.
"""

from birches.furnace.ducts import DuctLocation, DuctOperatingPoint, DuctSystem
from birches.furnace.furnace import Furnace

__all__ = ["DuctLocation", "DuctOperatingPoint", "DuctSystem", "Furnace"]
