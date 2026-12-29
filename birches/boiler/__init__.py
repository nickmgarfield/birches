"""Boilers that supply hot water to baseboards or radiators.

base        Boiler, with what all kinds share: idle losses, hot water, baseboards and electricity.
oil         OilBoiler. See docs/oil-boiler-model.md.
condensing  CondensingBoiler, for propane or natural gas. See docs/duct-propane-model.md.
"""

from birches.boiler.base import Boiler
from birches.boiler.condensing import CondensingBoiler
from birches.boiler.oil import BoilerControl, OilBoiler

__all__ = ["Boiler", "BoilerControl", "CondensingBoiler", "OilBoiler"]
