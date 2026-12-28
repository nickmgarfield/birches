"""The ways to heat a house that are compared, each sized for the house as an installer would.

A system must hold the house at temperature in all but the coldest 1% of hours. What a heat pump cannot deliver in the
rest comes from electric baseboards.
"""

import math
from collections.abc import Callable
from typing import NamedTuple

from birches.boiler import BTU_PER_GALLON_OIL, CondensingBoiler, OilBoiler
from birches.combustion import BTU_PER_GALLON_PROPANE, NATURAL_GAS, PROPANE
from birches.electric_heater import ElectricHeater
from birches.heat_pump import HeatPump
from birches.heater import EnergySource, Heater, HeaterGroup
from birches.installed_heat_pump import HeatPumpSystemType, InstalledHeatPump
from birches.stove import CERTIFIED_HOME_FACTOR, StoveType, WoodStove
from birches.units import BTU_PER_KWH
from comparison.demand import Demand

BTU_PER_THERM = 100_000
# Gross heat in a cord of mixed hardwood, as state energy offices count it.
BTU_PER_CORD = 22_000_000

# Highest output at 47 F of a typical single-zone ductless unit, and of the largest ducted unit for homes.
_DUCTLESS_BTU_PER_H = 22_000.0
_LARGEST_DUCTED_BTU_PER_H = 60_000.0
# ASSUMED: boilers are 40% larger than needed, and not made smaller than this.
_BOILER_MARGIN = 1.4
_SMALLEST_OIL_BOILER_BTU_PER_H = 85_000.0
_SMALLEST_GAS_BOILER_BTU_PER_H = 60_000.0
# ASSUMED: a stove's usual fire, in lb of dry wood per hour.
_BURN_RATE_LB_PER_H = 3.0

# The unit on the bill, and the energy in it.
FUEL_UNITS = {
    EnergySource.OIL: ("oil_gallon", BTU_PER_GALLON_OIL),
    EnergySource.PROPANE: ("propane_gallon", BTU_PER_GALLON_PROPANE),
    EnergySource.NATURAL_GAS: ("gas_therm", BTU_PER_THERM),
    EnergySource.WOOD: ("wood_cord", BTU_PER_CORD),
}


def _count_units(demand: Demand, unit: Heater) -> int:
    at_design = float(unit.compute_max_heat(demand.design_temp_f))
    # Below its lowest temperature a heat pump is no help, however many there are.
    at_design = at_design or float(unit.compute_max_heat(0.0))
    return max(1, math.ceil(demand.design_heat_btu_per_h / at_design))


def _create_ductless(demand: Demand, percentile: float) -> tuple[Heater, str]:
    unit = InstalledHeatPump.from_system_type(
        HeatPump(_DUCTLESS_BTU_PER_H), HeatPumpSystemType.DUCTLESS_SINGLE_ZONE, percentile
    )
    count = _count_units(demand, unit)
    return HeaterGroup(unit, count), f"{count} outdoor {'unit' if count == 1 else 'units'}, each with one indoor unit"


def _create_ducted(demand: Demand, percentile: float) -> tuple[Heater, str]:
    count = _count_units(demand, HeatPump(_LARGEST_DUCTED_BTU_PER_H))
    share = demand.design_heat_btu_per_h / count
    fraction = float(HeatPump(1.0).compute_max_heat(max(demand.design_temp_f, 0.0)))
    unit = InstalledHeatPump.from_system_type(HeatPump(share / fraction), HeatPumpSystemType.DUCTED, percentile)
    size = f"{count} central {'unit' if count == 1 else 'units'}"
    return HeaterGroup(unit, count), f"{size}, with ducts inside the heated rooms"


def _create_oil_boiler(demand: Demand, _) -> tuple[Heater, str]:
    size = max(_SMALLEST_OIL_BOILER_BTU_PER_H, _BOILER_MARGIN * demand.design_heat_btu_per_h)
    return OilBoiler(size), "typical boiler already in the house, kept warm all winter"


def _create_gas_boiler(fuel) -> Callable:
    def create(demand: Demand, _) -> tuple[Heater, str]:
        size = max(_SMALLEST_GAS_BOILER_BTU_PER_H, _BOILER_MARGIN * demand.design_heat_btu_per_h)
        return CondensingBoiler(size, fuel=fuel), "new condensing boiler with ordinary baseboards"

    return create


def _create_baseboards(demand: Demand, _) -> tuple[Heater, str]:
    return ElectricHeater(2 * demand.design_heat_btu_per_h), "a thermostat in every room"


class Use(NamedTuple):
    """What a system uses in a year.

    Attributes:
        amounts: Energy in the units on the bill: electricity_kwh, oil_gallon, propane_gallon, gas_therm and wood_cord.
        size: Description of the equipment.
        backup_share: Share of the heat that electric baseboards have to deliver.
    """

    amounts: dict[str, float]
    size: str
    backup_share: float = 0.0


def _run_heater(create: Callable, demand: Demand, percentile: float) -> Use:
    heater, size = create(demand, percentile)
    # A boiler that nobody needs is off, so days without heating do not count.
    is_on = demand.heat_btu_per_h.reshape(-1, 24).sum(axis=1).repeat(24) > 0
    heat, temp_f = demand.heat_btu_per_h[is_on], demand.outdoor_temp_f[is_on]
    point = heater.run_at_load(heat, temp_f)
    unmet_btu = float(point.unmet_load_btu_per_h.sum())
    amounts = {"electricity_kwh": float(point.power_kw.sum()) + unmet_btu / BTU_PER_KWH}
    if heater.energy_source in FUEL_UNITS:
        unit, btu = FUEL_UNITS[heater.energy_source]
        amounts[unit] = float(point.fuel_btu_per_h.sum()) / btu
    return Use(amounts, size, unmet_btu / max(demand.total_btu, 1.0))


def _burn_wood(demand: Demand, _) -> Use:
    point = WoodStove.from_type(StoveType.NONCATALYTIC).run_at_burn_rate(_BURN_RATE_LB_PER_H, wood_moisture=0.2)
    efficiency = float(point.efficiency) * CERTIFIED_HOME_FACTOR
    return Use({"wood_cord": demand.total_btu / efficiency / BTU_PER_CORD}, "if stoves could heat the whole house")


class System(NamedTuple):
    """A way to heat a house.

    Attributes:
        key: Short name for programs.
        name: Name for people.
        run: Computes the use of energy for a demand and a percentile of the quality of installation.
        has_spread: Whether that quality makes a measured difference.
    """

    key: str
    name: str
    run: Callable[[Demand, float], Use]
    has_spread: bool = False


def _create_system(key: str, name: str, create: Callable, **options) -> System:
    return System(key, name, lambda demand, percentile: _run_heater(create, demand, percentile), **options)


SYSTEMS = (
    _create_system("ductless", "Ductless heat pumps", _create_ductless, has_spread=True),
    _create_system("ducted", "Central heat pump", _create_ducted, has_spread=True),
    _create_system("gas", "Natural gas boiler", _create_gas_boiler(NATURAL_GAS)),
    _create_system("oil", "Oil boiler", _create_oil_boiler),
    _create_system("propane", "Propane boiler", _create_gas_boiler(PROPANE)),
    System("wood", "Wood stove", _burn_wood),
    _create_system("baseboard", "Electric baseboards", _create_baseboards),
)
