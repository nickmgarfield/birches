"""Tables of what heat costs in each hour of a day, from the performance models of the heaters."""

from typing import NamedTuple

import numpy as np

from heating.settings import Settings
from model.equipment import Heater

# Outputs at which each heater is evaluated, as fractions of its maximum. Closer together at low output, where the
# efficiency of a heat pump changes fastest.
_HEAT_FRACTIONS = np.array([0, 0.02, 0.04, 0.07, 0.1, 0.13, 0.17, 0.22, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])


class CostTable(NamedTuple):
    """What it costs to deliver heat in each hour of a day. Rows are hours and columns are levels of output.

    Attributes:
        heat_btu_per_h: Heat output, rising from zero to the maximum at that hour's temperature.
        cost: Cost of running for one hour, in dollars.
        energy_btu_per_h: Energy used, electricity and fuel together.
    """

    heat_btu_per_h: np.ndarray
    cost: np.ndarray
    energy_btu_per_h: np.ndarray

    @classmethod
    def from_heater(cls, heater: Heater, settings: Settings, outdoor_temp_f) -> "CostTable":
        """Computes what a heater costs to run at each outdoor temperature and output."""
        # Hours at the same temperature share one evaluation. Rounding to 0.1 F changes the cost by less than 0.1%.
        outdoor_temp_f, hour_of = np.unique(np.round(np.atleast_1d(outdoor_temp_f), 1), return_inverse=True)
        room_temp_f = settings.comfort.usual
        heat = heater.compute_max_heat(outdoor_temp_f, room_temp_f)[:, None] * _HEAT_FRACTIONS
        point = heater.run_at_load(heat, outdoor_temp_f[:, None], room_temp_f)
        cost = settings.prices.compute_running_cost(heater.energy_source, point, settings.month)
        return cls(heat[hour_of], cost[hour_of], point.energy_btu_per_h[hour_of])

    def select_hours(self, hours) -> "CostTable":
        """Builds a table from some of the rows of this one, which may repeat."""
        return CostTable(*(column[hours] for column in self))

    def interpolate(self, column: str, heat_btu_per_h) -> np.ndarray:
        """Looks up one attribute for a given heat output in each hour."""
        values = getattr(self, column)
        return np.array(
            [np.interp(heat, self.heat_btu_per_h[hour], values[hour]) for hour, heat in enumerate(heat_btu_per_h)]
        )

    def compute_segments(self, hour: int) -> tuple[np.ndarray, np.ndarray]:
        """Approximates the cost of heat in one hour by straight segments that get steadily steeper.

        A linear optimizer needs this shape. Below its minimum output a heat pump cycles and is less efficient, which
        the segments understate, so plans should be priced with interpolate().

        Returns:
            The width of each segment in Btu/h, and its cost in dollars per Btu.
        """
        heat, cost = self.heat_btu_per_h[hour], self.cost[hour]
        if heat[-1] <= 0:
            return np.zeros(1), np.zeros(1)
        corners = [0]
        while corners[-1] < len(heat) - 1:
            start = corners[-1]
            slopes = (cost[start + 1 :] - cost[start]) / (heat[start + 1 :] - heat[start])
            corners.append(start + 1 + int(np.argmin(slopes)))
        return np.diff(heat[corners]), np.diff(cost[corners]) / np.diff(heat[corners])


def build_cost_tables(settings: Settings, outdoor_temp_f) -> list[tuple[CostTable, list[int]]]:
    """Computes the cost table of each heater, with the indices of the zones that it heats."""
    return [
        (CostTable.from_heater(heater, settings, outdoor_temp_f), zones) for heater, zones in settings.create_heaters()
    ]
