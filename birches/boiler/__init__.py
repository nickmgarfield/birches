"""Boilers that supply hot water to baseboards or radiators.

oil         OilBoiler. See docs/oil-boiler-model.md.
condensing  CondensingBoiler, for propane or natural gas. See docs/duct-propane-model.md.
"""

from birches.boiler.condensing import CondensingBoiler
from birches.boiler.oil import BoilerControl, OilBoiler

__all__ = ["BoilerControl", "CondensingBoiler", "OilBoiler"]
