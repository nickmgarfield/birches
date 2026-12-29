"""Settings of the programs in this folder, with one class for each table of house.toml.

Typical usage example:

  settings = Settings.load(month=1)
  settings.prices.electricity.compute_price(month=1)
  with_boiler = dataclasses.replace(settings, system=System.OIL_BOILER)
  for heater, zones in with_boiler.create_heaters():
      ...

To add a heating system, write a class with a create_heater method, and add it to Settings and System.
"""

import dataclasses
import enum
import functools
import os
import pathlib
import tomllib
from typing import NamedTuple

import numpy as np

from birches import (
    BoilerControl,
    Building,
    CondensingBoiler,
    DuctLocation,
    DuctSystem,
    EnergySource,
    Heater,
    HeaterGroup,
    HeatPump,
    HeatPumpSystemType,
    InstalledHeatPump,
    OilBoiler,
    OperatingPoint,
    PropaneFurnace,
    StoveType,
    WoodStove,
)
from birches.common import records
from birches.common.checks import check_not_negative
from birches.common.units import BTU_PER_MMBTU
from birches.fuel import BTU_PER_GALLON_OIL, BTU_PER_GALLON_PROPANE
from birches.stove import (
    CERTIFIED_HOME_FACTOR,
    CHIMNEY_LOSS_AIR_CLOSED_BTU,
    CHIMNEY_LOSS_AIR_OPEN_BTU,
    CONVENTIONAL_HOME_FACTOR,
)


def _find_house_dir() -> pathlib.Path:
    """Finds the folder that describes the house: $HOUSE_DIR, my-house/ if there is one, or else the example."""
    if chosen := os.environ.get("HOUSE_DIR"):
        return pathlib.Path(chosen)
    root = pathlib.Path(__file__).parents[1]
    return root / "my-house" if (root / "my-house" / "house.toml").exists() else root / "example"


HOUSE_DIR = _find_house_dir()
DEFAULT_PATH = HOUSE_DIR / "house.toml"
WINTER_MONTHS = (11, 12, 1, 2, 3, 4)


class System(enum.Enum):
    """What heats the house besides the stove."""

    HEAT_PUMPS = "heat pumps"
    OIL_BOILER = "oil boiler"
    PROPANE_FURNACE = "propane furnace"
    PROPANE_BOILER = "propane boiler"


@dataclasses.dataclass(frozen=True)
class DeliveryRate:
    """What the utility charges to deliver electricity.

    Attributes:
        fixed: Dollars per month.
        winter: Dollars per kWh from November to April.
        summer: Dollars per kWh from May to October.
        free_kwh: Electricity included in the fixed charge each month.
    """

    fixed: float
    winter: float
    summer: float
    free_kwh: float = 0.0

    def get_price(self, month: int) -> float:
        """Returns the price per kWh in a month.

        Args:
            month (int): Month from 1 to 12.

        Returns:
            float: Price in dollars.
        """
        return self.winter if month in WINTER_MONTHS else self.summer

    def compute_bill(self, kwh: float, month: int) -> float:
        """Computes the charge for one month.

        Args:
            kwh (float): Electricity used in the month.
            month (int): Month from 1 to 12.

        Returns:
            float: Charge in dollars.
        """
        return self.fixed + max(0.0, kwh - self.free_kwh) * self.get_price(month)


@dataclasses.dataclass(frozen=True)
class ElectricityPrices:
    """The electricity bill.

    Attributes:
        rate: The delivery rate in use, one of the keys of delivery.
        supply: Dollars per kWh for the electricity itself.
        sales_tax: Tax as a fraction of the bill.
        delivery: Delivery rates to choose from.
    """

    rate: str
    supply: float
    sales_tax: float
    delivery: dict[str, DeliveryRate]

    def __post_init__(self):
        if self.rate not in self.delivery:
            raise ValueError(f'"{self.rate}" is not a delivery rate. Use one of {", ".join(self.delivery)}.')

    def compute_price(self, month: int) -> float:
        """Computes what one more kWh costs. Fixed charges do not affect daily decisions.

        Args:
            month (int): Month from 1 to 12.

        Returns:
            float: Price in dollars.
        """
        return (self.supply + self.delivery[self.rate].get_price(month)) * (1 + self.sales_tax)


@dataclasses.dataclass(frozen=True)
class Prices:
    """Prices of energy, in dollars per unit on the bill.

    Attributes:
        electricity: The electricity bill.
        wood_cord: Price of a cord of wood.
        wood_mmbtu: Energy in a cord, in million Btu.
        oil_gallon: Price of heating oil.
        propane_gallon: Price of propane.
    """

    electricity: ElectricityPrices
    wood_cord: float
    wood_mmbtu: float
    oil_gallon: float
    propane_gallon: float

    def compute_wood_cost(self, wood_btu: float) -> float:
        """Computes the cost of wood with the given energy content.

        Args:
            wood_btu (float): Energy in the wood, on the higher heating value.

        Returns:
            float: Cost in dollars.
        """
        return wood_btu / BTU_PER_MMBTU / self.wood_mmbtu * self.wood_cord

    def compute_running_cost(self, source: EnergySource, point: OperatingPoint, month: int) -> np.ndarray:
        """Computes the cost of running a heater.

        Args:
            source (EnergySource): What the heater burns or uses.
            point (OperatingPoint): Performance of the heater.
            month (int): Month from 1 to 12.

        Returns:
            np.ndarray: Cost in dollars per hour.
        """
        fuel_price_per_btu = {
            EnergySource.ELECTRICITY: 0.0,
            EnergySource.OIL: self.oil_gallon / BTU_PER_GALLON_OIL,
            EnergySource.PROPANE: self.propane_gallon / BTU_PER_GALLON_PROPANE,
        }[source]
        return point.power_kw * self.electricity.compute_price(month) + point.fuel_btu_per_h * fuel_price_per_btu


@dataclasses.dataclass(frozen=True)
class Location:
    """Where the house is, for the angle of the sun. Longitudes in America are negative."""

    latitude: records.Signed
    longitude: records.Signed


@dataclasses.dataclass(frozen=True)
class Comfort:
    """Indoor temperatures that the people in the house accept.

    Attributes:
        usual: Usual thermostat setting.
        awake: Lowest and highest temperature during the day.
        asleep: Lowest and highest temperature at night.
        wake_hour: Hour at which the day starts.
        bedtime: Hour at which it ends.
    """

    usual: float
    awake: tuple[float, ...]
    asleep: tuple[float, ...]
    wake_hour: int
    bedtime: int

    def __post_init__(self):
        for limits in (self.awake, self.asleep):
            if len(limits) != 2 or limits[0] > limits[1]:
                raise ValueError("awake and asleep need a lowest and a highest temperature.")

    def compute_limits(self, hours) -> tuple[np.ndarray, np.ndarray]:
        """Computes the lowest and highest temperature allowed at the end of each hour.

        Args:
            hours (list[int): | np.ndarray] Hours of the day, from 0 to 23.

        Returns:
            tuple[np.ndarray, np.ndarray]: The lowest and the highest temperatures, in F.
        """
        end = (np.asarray(hours) + 1) % 24
        is_awake = (end >= self.wake_hour) & (end < self.bedtime)
        low, high = (np.where(is_awake, self.awake[i], self.asleep[i]).astype(float) for i in (0, 1))
        return low, high


@dataclasses.dataclass(frozen=True)
class HeatPumpRatings:
    """Data sheet of an outdoor unit: highest and lowest output, and COP, at each outdoor temperature."""

    outdoor_temps_f: tuple[records.Signed, ...]
    max_heat_btu_per_h: tuple[float, ...]
    max_cop: tuple[float, ...]
    min_heat_btu_per_h: tuple[float, ...]
    min_cop: tuple[float, ...]

    @functools.lru_cache  # noqa: B019, because there are only a few data sheets.
    def create_heat_pump(self) -> HeatPump:
        """Creates the laboratory model of the unit. Calibration takes a moment, so the result is kept.

        Returns:
            HeatPump: The model, calibrated to the ratings.
        """
        coldest_first = np.argsort(self.outdoor_temps_f)
        temps_f = np.array(self.outdoor_temps_f)[coldest_first]
        nominal, min_heat = (
            float(np.interp(47, temps_f, np.array(heats)[coldest_first]))
            for heats in (self.max_heat_btu_per_h, self.min_heat_btu_per_h)
        )
        return HeatPump(nominal, min_heat_fraction=min_heat / nominal).calibrate_to_tests(
            np.tile(self.outdoor_temps_f, 2),
            [*self.max_heat_btu_per_h, *self.min_heat_btu_per_h],
            [*self.max_cop, *self.min_cop],
            max_heat_outdoor_temp_f=self.outdoor_temps_f,
            max_heat_btu_per_h=self.max_heat_btu_per_h,
        )


@dataclasses.dataclass(frozen=True)
class HeatPumps:
    """The heat pumps, all of one kind. ZoneHeating holds how many each zone has.

    Attributes:
        system_type: How they deliver heat to the rooms.
        ratings: Data sheet of one outdoor unit.
        percentile: Quality of the installation, from 25 (poor) to 75 (good).
    """

    system_type: HeatPumpSystemType
    ratings: HeatPumpRatings
    percentile: float = 50.0

    def create_heater(self) -> InstalledHeatPump:
        """Creates one outdoor unit as it performs in a home.

        Returns:
            InstalledHeatPump: The unit with the losses of its installation.
        """
        return InstalledHeatPump.from_system_type(self.ratings.create_heat_pump(), self.system_type, self.percentile)


@dataclasses.dataclass(frozen=True)
class OilBoilerSettings:
    """An oil boiler, from its label and service tag. The attributes are those of OilBoiler.from_inspection."""

    max_heat_btu_per_h: float
    combustion_efficiency: float
    control: BoilerControl

    def create_heater(self) -> OilBoiler:
        """Creates the boiler.

        Returns:
            OilBoiler: The boiler.
        """
        return OilBoiler.from_inspection(self.max_heat_btu_per_h, self.combustion_efficiency, self.control)


@dataclasses.dataclass(frozen=True)
class DuctSettings:
    """The ducts of a furnace. The attributes are those of DuctSystem.from_house."""

    floor_area_ft2: float
    location: DuctLocation
    is_sealed: bool = False
    insulation_r: float = 0.0


@dataclasses.dataclass(frozen=True)
class PropaneFurnaceSettings:
    """A propane furnace, or a room heater if it has no ducts."""

    max_heat_btu_per_h: float
    label_efficiency: float
    ducts: DuctSettings | None = None

    def create_heater(self) -> PropaneFurnace:
        """Creates the furnace and its ducts.

        Returns:
            PropaneFurnace: The furnace.
        """
        ducts = DuctSystem.from_house(**vars(self.ducts)) if self.ducts else None
        return PropaneFurnace(self.max_heat_btu_per_h, self.label_efficiency, ducts=ducts)


@dataclasses.dataclass(frozen=True)
class PropaneBoilerSettings:
    """A condensing propane boiler. The efficiency depends on how cool the water returns."""

    max_heat_btu_per_h: float
    return_water_temp_f: float

    def create_heater(self) -> CondensingBoiler:
        """Creates the boiler.

        Returns:
            CondensingBoiler: The boiler.
        """
        return CondensingBoiler(self.max_heat_btu_per_h, self.return_water_temp_f)


@dataclasses.dataclass(frozen=True)
class StoveCertification:
    """Results of the certification tests of a stove. The attributes are those of WoodStove.from_certification."""

    burn_rates_lb_per_h: tuple[float, ...]
    air_fuel_ratios: tuple[float, ...]
    combustion_efficiencies: tuple[float, ...]


class SteadyFire(NamedTuple):
    """The stove at its usual burn rate.

    Attributes:
        heat_btu_per_h: Heat given to the room.
        fuel_btu_per_h: Energy in the wood it burns.
    """

    heat_btu_per_h: float
    fuel_btu_per_h: float


@dataclasses.dataclass(frozen=True)
class Stove:
    """The wood stove and how its owner uses it.

    Attributes:
        type: Kind of stove.
        pieces: Pieces of wood added at a time.
        interval_h: Hours between loads.
        lb_per_piece: Weight of a piece.
        moisture: Share of that weight that is water.
        coals_h: Hours of tapering heat after the last load.
        earliest_start: Hour of the day from which the owner is willing to tend it. Bedtime is the latest.
        min_hours: Shortest fire worth lighting.
        radiant_share: Share of the heat that is radiated to walls and furniture. The air receives the rest.
        closes_air_when_out: Whether the air inlet is closed once the coals are dead, which saves heat.
        certification: Its test results. None uses averages for the type.
    """

    type: StoveType
    pieces: float
    interval_h: float
    lb_per_piece: float
    moisture: float
    coals_h: int
    earliest_start: int
    min_hours: int
    radiant_share: float = 0.5
    closes_air_when_out: bool = False
    certification: StoveCertification | None = None

    @property
    def chimney_loss_btu(self) -> float:
        """Heat that the warm chimney draws from the house after each fire."""
        return CHIMNEY_LOSS_AIR_CLOSED_BTU if self.closes_air_when_out else CHIMNEY_LOSS_AIR_OPEN_BTU

    def compute_steady_fire(self) -> SteadyFire:
        """Computes the heat of the stove at the burn rate that the owner's loads imply.

        Returns:
            SteadyFire: Heat given to the room and energy in the wood burned.
        """
        if self.certification:
            stove = WoodStove.from_certification(*vars(self.certification).values())
        else:
            stove = WoodStove.from_type(self.type)
        wood_lb_per_h = self.pieces * self.lb_per_piece / self.interval_h
        result = stove.run_at_burn_rate(wood_lb_per_h * (1 - self.moisture), self.moisture)
        is_certified = self.type in (StoveType.NONCATALYTIC, StoveType.CATALYTIC)
        home_factor = CERTIFIED_HOME_FACTOR if is_certified else CONVENTIONAL_HOME_FACTOR
        return SteadyFire(home_factor * float(result.heat_btu_per_h), float(result.fuel_btu_per_h))


@dataclasses.dataclass(frozen=True)
class ZoneHeating:
    """Heating equipment that serves one zone only. A boiler or furnace serves the whole house.

    Attributes:
        outdoor_units: Number of heat pumps.
        has_stove: Whether the wood stove stands here.
    """

    outdoor_units: float = 0.0
    has_stove: bool = False

    def __post_init__(self):
        check_not_negative(outdoor_units=self.outdoor_units)


@dataclasses.dataclass(frozen=True)
class Settings:
    """Everything in house.toml.

    Attributes:
        system: What heats the house besides the stove.
        prices: Prices of energy.
        location: Where the house is.
        comfort: Indoor temperatures that people accept.
        internal_gain_btu_per_h: Heat from people and appliances. Zones share it in proportion to their heat loss.
        building: The house itself.
        stove: The wood stove.
        zone_heating: Heat pumps and stove in each zone, by the name of the zone. Others have neither.
        heat_pumps: The heat pumps, if any.
        oil_boiler: The oil boiler, if any.
        propane_furnace: The propane furnace, if any.
        propane_boiler: The propane boiler, if any.
        month: Month that decides the price of electricity, from 1 to 12.
    """

    system: System
    prices: Prices
    location: Location
    comfort: Comfort
    internal_gain_btu_per_h: float
    building: Building
    stove: Stove
    zone_heating: dict[str, ZoneHeating] = dataclasses.field(default_factory=dict)
    heat_pumps: HeatPumps | None = None
    oil_boiler: OilBoilerSettings | None = None
    propane_furnace: PropaneFurnaceSettings | None = None
    propane_boiler: PropaneBoilerSettings | None = None
    month: int = 1

    def __post_init__(self):
        names = [zone.name for zone in self.building.zones]
        if extra := set(self.zone_heating) - set(names):
            raise ValueError(f"zone_heating names {', '.join(sorted(extra))}, but the zones are {', '.join(names)}.")

    @classmethod
    def load(cls, path: pathlib.Path | str | None = None, month: int = 1) -> "Settings":
        """Loads the settings from a TOML file.

        Args:
            path (pathlib.Path | str | None): The file. None takes house.toml in the folder of the house.
            month (int): Month from 1 to 12 in which prices are wanted.

        Returns:
            Settings: The settings.
        """
        with open(path or DEFAULT_PATH, "rb") as file:
            return dataclasses.replace(records.from_dict(cls, tomllib.load(file), "settings"), month=month)

    @property
    def electricity_price(self) -> float:
        """What one more kWh costs this month, in dollars."""
        return self.prices.electricity.compute_price(self.month)

    @property
    def outdoor_units(self) -> np.ndarray:
        """Number of heat pumps in each zone, in the order of the zones."""
        return np.array([self._get_zone_heating(zone.name).outdoor_units for zone in self.building.zones])

    @property
    def has_stove(self) -> np.ndarray:
        """Whether the wood stove stands in each zone, in the order of the zones."""
        return np.array([self._get_zone_heating(zone.name).has_stove for zone in self.building.zones])

    def _get_zone_heating(self, name: str) -> ZoneHeating:
        return self.zone_heating.get(name, ZoneHeating())

    def create_heaters(self) -> list[tuple[Heater, list[int]]]:
        """Creates the equipment that heats the house.

        Returns:
            list[tuple[Heater, list[int]]]: Each heater with the indices of the zones that it heats. Every zone has its
            own heat pumps, whereas a boiler or furnace heats them all.

        Raises:
            ValueError: The settings lack the table of the chosen system, or a zone has no heat pump.
        """
        equipment = getattr(self, self.system.name.lower())
        if equipment is None:
            raise ValueError(f"The settings do not describe the {self.system.value}.")
        heater = equipment.create_heater()
        if self.system is not System.HEAT_PUMPS:
            return [(heater, list(range(len(self.building.zones))))]
        for zone, count in zip(self.building.zones, self.outdoor_units, strict=True):
            if not count:
                raise ValueError(f"The {zone.name} has no heat pump. Set outdoor_units for it under zone_heating.")
        return [(HeaterGroup(heater, float(count)), [index]) for index, count in enumerate(self.outdoor_units)]
