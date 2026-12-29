"""Fuel use of boilers that supply hot water to baseboards or radiators.

Predicts fuel and electricity use from the heating and hot water load. A boiler loses heat for as long as it is kept
hot, whether or not the house needs heat, so its efficiency depends on load. See docs/oil-boiler-model.md.

A condensing boiler burns propane or natural gas, and its efficiency depends on how cool the water returns. It is
described in docs/duct-propane-model.md.

Typical usage example:

  boiler = OilBoiler.from_inspection(
      nominal_heat_btu_per_h=100_000, combustion_efficiency=0.84, control=BoilerControl.KEPT_WARM
  )
  result = boiler.run_at_load(load_btu_per_h=14_000)
  gallons_per_hour = result.fuel_btu_per_h / BTU_PER_GALLON_OIL

Numeric arguments may be scalars or arrays, and are broadcast together. Efficiencies use the higher heating value of the
fuel, as US ratings do.
"""

import dataclasses
import enum

import numpy as np
from scipy import optimize

from birches.checks import (
    check_convergence,
    check_finite,
    check_not_negative,
    check_positive,
    check_share,
    warn_of_poor_fit,
)
from birches.combustion import PROPANE, Fuel, compute_flue_loss
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint

# Heating oil contains 138,500 Btu per US gallon (https://www.eia.gov/energyexplained/units-and-calculators/).
BTU_PER_GALLON_OIL = 138_500

# The usual high limit setting.
DESIGN_WATER_TEMP_F = 180.0

# Medians of the laboratory tests, from `python -m studies.validate_boiler`.
_COMBUSTION_TO_STEADY_LOSS = 0.047
_TYPICAL_STEADY_EFFICIENCY = 0.792
_TYPICAL_IDLE_LOSS_FRACTIONS = {"kept_warm": 0.0175, "cold_start": 0.0045, "tank": 0.0060}

# Idle loss grows with the difference between water and room temperature raised to this power. From two boilers
# tested at two temperatures each, so it is less certain than the rest of the model.
_IDLE_LOSS_TEMP_EXPONENT = 2.0

# Medians of three units (https://doi.org/10.2172/924431). For a condensing boiler of 85,000 Btu/h, the burner uses 2.0
# kWh per million Btu of fuel. Meters on condensing boilers in three homes imply 1.8 to 5.5 without standby, but one gas
# meter was suspect and one home's totals disagree (https://docs.nlr.gov/docs/fy14osti/60200.pdf, tables 12 to 22).
_TYPICAL_BURNER_POWER_KW = 0.20
_TYPICAL_CIRCULATOR_POWER_KW = 0.10

# Expected size of the calibration errors, beyond which a test counts as an outlier.
_CALIBRATION_ERROR_SCALE = 0.03
# Limits of the calibrated steady efficiency and idle loss.
_STEADY_EFFICIENCY_RANGE = (0.3, 1.0)
_IDLE_LOSS_RANGE = (1e-4, 0.2)
# Tests may exceed the nominal heat by this much, because the burner's output varies. In the laboratory it did by 5%.
_NOMINAL_HEAT_TOLERANCE = 0.10
# Least difference between the heat outputs of the tests, over nominal heat, that tells idle and steady losses apart.
_LEAST_HEAT_RANGE = 0.10

# Water of house boilers is liquid, under a pressure that keeps it so up to about 250 F.
_WATER_TEMP_RANGE_F = (32.0, 250.0)


# Fitted by validate_ducts.fit_condensing_boiler to one condensing gas boiler.
_CONDENSING_OXYGEN = 0.05
_CONDENSING_APPROACH_F = -1.9
_CONDENSING_JACKET_LOSS = 0.011
# Idle loss of the same boiler, whose water reached 180 F (https://doi.org/10.2172/924431, test 11-9).
_CONDENSING_IDLE_LOSS = 0.0060

# Baseboards sized for 180 F water, on an average winter day.
_TYPICAL_RETURN_WATER_TEMP_F = 150.0
# The usual design of baseboard loops (https://docs.nlr.gov/docs/fy13osti/57826.pdf).
_TYPICAL_WATER_TEMP_DROP_F = 20.0

# Conditions of the ratings of baseboards: the average of the water that enters and leaves, and the air that enters.
# Ratings also include 15% for the "heating effect" of warm air near the floor, which is no heat from the water. From a
# maker's catalog (https://slantfin.com/images/stories/Technical-Literature/ratings_fineline15_r.pdf).
_BASEBOARD_RATING_WATER_TEMP_F = 180.0
_BASEBOARD_RATING_AIR_TEMP_F = 65.0
_BASEBOARD_HEATING_EFFECT = 1.15
# Baseboards emit heat in proportion to the temperature difference between water and air raised to this power. Median of
# four published rating tables, from `python -m studies.validate_boiler`.
_BASEBOARD_TEMP_EXPONENT = 1.33


class BoilerControl(enum.Enum):
    """How the boiler behaves between calls for heat.

    Attributes:
        KEPT_WARM: The burner keeps the boiler hot at all times. Always the case with a tankless coil for hot water.
        COLD_START: The boiler may cool down, or its heat is purged into the house or a hot water tank.
        TANK: A water heater, or a unit that stores heating water in an insulated tank.
    """

    KEPT_WARM = "kept_warm"
    COLD_START = "cold_start"
    TANK = "tank"


@dataclasses.dataclass(frozen=True)
class OilBoiler:
    """An oil boiler and its controls.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously. Labels call this the DOE capacity.
        steady_efficiency: Efficiency with the burner on continuously, including heat lost through the jacket.
        idle_loss_fraction: Fuel needed to keep the boiler ready with no load, as a fraction of the fuel used with the
            burner on continuously. This is its value with water at 180 F in a room at 70 F. It shrinks with cooler
            water.
        burner_power_kw: Electricity used while the burner is on.
        circulator_power_kw: Electricity used while water circulates through the baseboards.
        baseboard_rating_btu_per_h: Rated heat output of all baseboards together with water at 180 F on average, which
            is about 550 to 730 Btu/h per foot. It limits the heat that reaches the rooms, more so with cooler water.
            None assumes that the baseboards emit all that the boiler gives.
        hot_water_load_btu_per_h: Average heat needed for domestic hot water, if the boiler supplies it. It comes before
            the rooms, and counts toward the fuel but not toward the heat delivered to them.
        water_temp_f: Boiler water temperature. An outdoor reset control lowers this in mild weather.
        water_temp_drop_f: How much the water cools on its way through the baseboards.

    Example:
        >>> boiler = OilBoiler.from_inspection(100_000, combustion_efficiency=0.84, control=BoilerControl.KEPT_WARM)
        >>> result = boiler.run_at_load(20_000)
        >>> round(float(result.heat_btu_per_h / result.fuel_btu_per_h), 2)
        0.74
    """

    nominal_heat_btu_per_h: float
    steady_efficiency: float = _TYPICAL_STEADY_EFFICIENCY
    idle_loss_fraction: float = _TYPICAL_IDLE_LOSS_FRACTIONS["kept_warm"]
    burner_power_kw: float = _TYPICAL_BURNER_POWER_KW
    circulator_power_kw: float = _TYPICAL_CIRCULATOR_POWER_KW
    baseboard_rating_btu_per_h: float | None = None
    hot_water_load_btu_per_h: float = 0.0
    water_temp_f: float = DESIGN_WATER_TEMP_F
    water_temp_drop_f: float = _TYPICAL_WATER_TEMP_DROP_F

    def __post_init__(self):
        check_positive(
            nominal_heat_btu_per_h=self.nominal_heat_btu_per_h,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
        check_not_negative(
            burner_power_kw=self.burner_power_kw,
            circulator_power_kw=self.circulator_power_kw,
            water_temp_drop_f=self.water_temp_drop_f,
        )
        _check_water_temp(water_temp_f=self.water_temp_f)
        if not 0 < self.steady_efficiency <= 1:
            raise ValueError("steady_efficiency must be above 0 and at most 1.")
        if not 0 <= self.idle_loss_fraction < 1:
            raise ValueError("idle_loss_fraction must be at least 0 and below 1.")
        if not 0 <= self.hot_water_load_btu_per_h < self.nominal_heat_btu_per_h:
            raise ValueError("hot_water_load_btu_per_h must be at least 0 and below the nominal heat.")

    @classmethod
    def from_inspection(
        cls, nominal_heat_btu_per_h: float, combustion_efficiency: float, control: BoilerControl
    ) -> "OilBoiler":
        """Creates a boiler from what a service visit can establish.

        Args:
            nominal_heat_btu_per_h (float): Heat output with the burner on continuously, from the label.
            combustion_efficiency (float): Efficiency measured in the flue, usually written on the service tag.
            control (BoilerControl): How the boiler behaves between calls for heat.

        Returns:
            OilBoiler: A boiler with the typical jacket and idle losses of its kind.
        """
        return cls(
            nominal_heat_btu_per_h=nominal_heat_btu_per_h,
            steady_efficiency=combustion_efficiency - _COMBUSTION_TO_STEADY_LOSS,
            idle_loss_fraction=_TYPICAL_IDLE_LOSS_FRACTIONS[control.value],
        )

    @property
    def nominal_fuel_btu_per_h(self) -> float:
        """Fuel energy used with the burner on continuously."""
        return self.nominal_heat_btu_per_h / self.steady_efficiency

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return EnergySource.OIL

    def compute_max_heat(self, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat for the rooms, which hot water or the baseboards may limit.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms, which affects the baseboards.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        room_temp_f, _ = np.broadcast_arrays(np.asarray(room_temp_f, dtype=float), outdoor_temp_f)
        return np.minimum(
            self.nominal_heat_btu_per_h - self.hot_water_load_btu_per_h, self._compute_emitted_heat(room_temp_f)
        )

    def run_at_load(self, load_btu_per_h, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the rooms.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms and around the boiler, which affects the
                baseboards and the idle loss.

        Returns:
            OperatingPoint: Performance averaged over the burner's on and off periods. With no load, the fuel is the
            idle loss.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, room_temp_f, _ = np.broadcast_arrays(
            np.asarray(load_btu_per_h, dtype=float), np.asarray(room_temp_f, dtype=float), outdoor_temp_f
        )
        if np.any(load_btu_per_h < 0):
            raise ValueError("Loads must not be negative.")
        heat_btu_per_h = np.minimum(load_btu_per_h, self.compute_max_heat(outdoor_temp_f, room_temp_f))
        heat_fraction = (heat_btu_per_h + self.hot_water_load_btu_per_h) / self.nominal_heat_btu_per_h

        temp_factor = _compute_idle_temp_factor(self.water_temp_f, room_temp_f)
        fuel_fraction = _compute_fuel_fraction(heat_fraction, self.idle_loss_fraction * temp_factor)

        # A pump that cannot satisfy the thermostat runs all the time.
        emitted_btu_per_h = self._compute_emitted_heat(room_temp_f)
        circulator_on_fraction = np.where(load_btu_per_h > 0, 1.0, 0.0)
        can_satisfy = load_btu_per_h < emitted_btu_per_h
        np.divide(load_btu_per_h, emitted_btu_per_h, out=circulator_on_fraction, where=can_satisfy)
        return OperatingPoint(
            heat_btu_per_h=heat_btu_per_h,
            power_kw=fuel_fraction * self.burner_power_kw + circulator_on_fraction * self.circulator_power_kw,
            fuel_btu_per_h=fuel_fraction * self.nominal_fuel_btu_per_h,
            unmet_load_btu_per_h=load_btu_per_h - heat_btu_per_h,
        )

    def _compute_emitted_heat(self, room_temp_f) -> np.ndarray:
        """Computes the heat that the baseboards emit while water circulates."""
        if self.baseboard_rating_btu_per_h is None:
            return np.full(np.shape(room_temp_f), self.nominal_heat_btu_per_h)
        average_water_temp_f = self.water_temp_f - self.water_temp_drop_f / 2
        rating_difference_f = _BASEBOARD_RATING_WATER_TEMP_F - _BASEBOARD_RATING_AIR_TEMP_F
        relative_difference = np.maximum(average_water_temp_f - room_temp_f, 0) / rating_difference_f
        rated_heat_btu_per_h = self.baseboard_rating_btu_per_h / _BASEBOARD_HEATING_EFFECT
        return rated_heat_btu_per_h * relative_difference**_BASEBOARD_TEMP_EXPONENT

    def compute_test_errors(self, heat_btu_per_h, fuel_btu_per_h) -> np.ndarray:
        """Computes how far the model is from tests: predicted over measured fuel use, less 1.

        A few percent is normal after a calibration.

        Args:
            heat_btu_per_h (float | np.ndarray): Average heat output in each test, for heating and hot water together.
            fuel_btu_per_h (float | np.ndarray): Average fuel use in each test.

        Returns:
            np.ndarray: Error of each test, as a fraction. Positive where the model uses more fuel than the test.
        """
        heat_fraction = np.asarray(heat_btu_per_h, dtype=float) / self.nominal_heat_btu_per_h
        temp_factor = _compute_idle_temp_factor(self.water_temp_f, RATING_ROOM_TEMP_F)
        # Unlike run_at_load(), this follows a burner that gives a little more than its nominal heat.
        fuel_fraction = _compute_fuel_fraction(heat_fraction, self.idle_loss_fraction * temp_factor)
        return fuel_fraction * self.nominal_fuel_btu_per_h / np.asarray(fuel_btu_per_h, dtype=float) - 1

    def calibrate_to_tests(self, heat_btu_per_h, fuel_btu_per_h) -> "OilBoiler":
        """Fits the steady efficiency and idle loss to measured performance.

        Args:
            heat_btu_per_h (float | np.ndarray): Average heat output of the boiler in each test, for heating and hot
                water together. Zero for an idle test. At least two must differ clearly, such as an idle and a steady
                test.
            fuel_btu_per_h (float | np.ndarray): Average fuel energy used in each test.

        Returns:
            OilBoiler: A copy of this boiler with the fitted values.

        Raises:
            ValueError: The tests are impossible, too few or too much alike, or give more than the nominal heat.
            RuntimeError: No best fit was found.

        Warns:
            CalibrationWarning: The fitted boiler is far from the tests. See compute_test_errors().
        """
        heat_btu_per_h, fuel_btu_per_h = np.broadcast_arrays(
            np.asarray(heat_btu_per_h, dtype=float), np.asarray(fuel_btu_per_h, dtype=float)
        )
        if heat_btu_per_h.size < 2:
            raise ValueError("At least two tests are needed.")
        check_not_negative(heat_btu_per_h=heat_btu_per_h)
        check_positive(fuel_btu_per_h=fuel_btu_per_h)
        if np.any(heat_btu_per_h >= fuel_btu_per_h):
            raise ValueError("A boiler cannot give more heat than its fuel holds. Check the units and heating value.")
        if np.max(heat_btu_per_h) > (1 + _NOMINAL_HEAT_TOLERANCE) * self.nominal_heat_btu_per_h:
            raise ValueError(
                f"A test gave {np.max(heat_btu_per_h):,.0f} Btu/h, more than the nominal heat of "
                f"{self.nominal_heat_btu_per_h:,.0f} Btu/h. Correct nominal_heat_btu_per_h first."
            )
        if np.ptp(heat_btu_per_h) < _LEAST_HEAT_RANGE * self.nominal_heat_btu_per_h:
            raise ValueError("The tests need clearly different heat outputs, such as an idle and a steady test.")

        def create_candidate(parameters):
            steady_efficiency, log_idle_loss_fraction = parameters
            return dataclasses.replace(
                self, steady_efficiency=steady_efficiency, idle_loss_fraction=np.exp(log_idle_loss_fraction)
            )

        solution = optimize.least_squares(
            lambda parameters: np.log(
                1 + create_candidate(parameters).compute_test_errors(heat_btu_per_h, fuel_btu_per_h)
            ),
            x0=(
                np.clip(self.steady_efficiency, *_STEADY_EFFICIENCY_RANGE),
                np.log(np.clip(self.idle_loss_fraction, *_IDLE_LOSS_RANGE)),
            ),
            bounds=tuple(zip(_STEADY_EFFICIENCY_RANGE, np.log(_IDLE_LOSS_RANGE), strict=True)),
            loss="soft_l1",
            f_scale=_CALIBRATION_ERROR_SCALE,
        )
        check_convergence(solution)
        calibrated = create_candidate(solution.x.tolist())
        warn_of_poor_fit(calibrated.compute_test_errors(heat_btu_per_h, fuel_btu_per_h))
        return calibrated


def _compute_fuel_fraction(heat_fraction, idle_loss_fraction) -> np.ndarray:
    """Computes fuel use from heat output, both as fractions of their values with the burner on continuously."""
    # The loss while the burner is on is already part of the steady efficiency, so the idle loss applies only to the
    # rest of the time.
    return heat_fraction + idle_loss_fraction * (1 - heat_fraction)


def _compute_idle_temp_factor(water_temp_f, room_temp_f) -> np.ndarray:
    """Computes the idle loss relative to that at the temperatures for which it is stated."""
    return (
        np.maximum(water_temp_f - room_temp_f, 0) / (DESIGN_WATER_TEMP_F - RATING_ROOM_TEMP_F)
    ) ** _IDLE_LOSS_TEMP_EXPONENT


def _check_water_temp(**temps_f) -> None:
    lowest_f, highest_f = _WATER_TEMP_RANGE_F
    for name, temp_f in temps_f.items():
        if not lowest_f <= temp_f <= highest_f:
            raise ValueError(f"{name} must be between {lowest_f:.0f} and {highest_f:.0f} F, not {temp_f!r}.")


@dataclasses.dataclass(frozen=True)
class CondensingBoiler:
    """A condensing boiler that supplies baseboards, radiators or heated floors.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously.
        return_water_temp_f: Temperature of the water as it comes back from the house.
        fuel: Propane or natural gas.
        oxygen_fraction: Oxygen in the dry flue gas, by volume.
        approach_f: Flue gas temperature less return water temperature.
        jacket_loss: Heat lost through the cabinet while the burner is on, as a fraction of the fuel.
        idle_loss_fraction: Fuel needed to keep the boiler warm with no load, as a fraction of the fuel used with the
            burner on continuously. This is its value with water leaving at 180 F in a room at 70 F. It shrinks with
            cooler water.
        water_temp_drop_f: How much the water cools on its way through the house.
        baseboard_rating_btu_per_h: Rated heat output of all baseboards together with water at 180 F on average. It
            limits the heat that reaches the rooms, more so with cooler water. None assumes that the baseboards emit all
            that the boiler gives.

    Example:
        >>> boiler = CondensingBoiler(nominal_heat_btu_per_h=85_000)
        >>> boiler.compute_steady_efficiency([110, 150]).round(2).tolist()
        [0.93, 0.89]
    """

    nominal_heat_btu_per_h: float
    return_water_temp_f: float = _TYPICAL_RETURN_WATER_TEMP_F
    fuel: Fuel = PROPANE
    oxygen_fraction: float = _CONDENSING_OXYGEN
    approach_f: float = _CONDENSING_APPROACH_F
    jacket_loss: float = _CONDENSING_JACKET_LOSS
    idle_loss_fraction: float = _CONDENSING_IDLE_LOSS
    water_temp_drop_f: float = _TYPICAL_WATER_TEMP_DROP_F
    baseboard_rating_btu_per_h: float | None = None

    def __post_init__(self):
        check_positive(
            nominal_heat_btu_per_h=self.nominal_heat_btu_per_h,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
        check_not_negative(water_temp_drop_f=self.water_temp_drop_f)
        _check_water_temp(return_water_temp_f=self.return_water_temp_f, supply_water_temp_f=self.supply_water_temp_f)
        check_finite(approach_f=self.approach_f)
        check_share(jacket_loss=self.jacket_loss)
        if not 0 <= self.idle_loss_fraction < 1:
            raise ValueError("idle_loss_fraction must be at least 0 and below 1.")
        if not 0 < self.compute_steady_efficiency(self.return_water_temp_f) <= 1:
            raise ValueError(
                "The losses leave no heat, or more than the fuel holds. Check the flue gas and jacket_loss."
            )

    @property
    def supply_water_temp_f(self) -> float:
        """Temperature of the water as it leaves for the house, which is the hottest in the boiler."""
        return self.return_water_temp_f + self.water_temp_drop_f

    def compute_steady_efficiency(self, return_water_temp_f) -> np.ndarray:
        """Computes the efficiency with the burner on, for water returning at a given temperature.

        Args:
            return_water_temp_f (float | np.ndarray): Temperature of the water that enters the boiler.

        Returns:
            np.ndarray: Efficiency on the higher heating value, after the losses of the flue and the jacket.
        """
        flue_temp_f = np.asarray(return_water_temp_f, dtype=float) + self.approach_f
        return 1 - self.jacket_loss - compute_flue_loss(self.fuel, flue_temp_f, self.oxygen_fraction)

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return self.fuel.source

    def compute_max_heat(self, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat for the rooms, which the baseboards may limit.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.

        Returns:
            np.ndarray: The most heat in Btu/h.
        """
        return self._create_reference().compute_max_heat(outdoor_temp_f, room_temp_f)

    def run_at_load(self, load_btu_per_h, outdoor_temp_f=None, room_temp_f=RATING_ROOM_TEMP_F) -> OperatingPoint:
        """Computes average performance while meeting a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat needed by the house.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature, which does not affect a boiler.
            room_temp_f (float | np.ndarray): Temperature of the rooms and around the boiler, which affects the
                baseboards and the idle loss.

        Returns:
            OperatingPoint: Performance averaged over the burner's on and off periods.
        """
        result = self._create_reference().run_at_load(load_btu_per_h, outdoor_temp_f, room_temp_f)
        steady_efficiency = self.compute_steady_efficiency(self.return_water_temp_f)
        return result._replace(fuel_btu_per_h=result.fuel_btu_per_h / steady_efficiency)

    def _create_reference(self) -> OilBoiler:
        """Creates a boiler without flue losses, whose treatment of idle losses and electricity applies unchanged."""
        return OilBoiler(
            self.nominal_heat_btu_per_h,
            steady_efficiency=1.0,
            idle_loss_fraction=self.idle_loss_fraction,
            # The idle loss was measured against the hottest water in the boiler, so it is scaled by it too.
            water_temp_f=self.supply_water_temp_f,
            water_temp_drop_f=self.water_temp_drop_f,
            baseboard_rating_btu_per_h=self.baseboard_rating_btu_per_h,
        )
