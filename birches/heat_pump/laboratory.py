"""Heating performance of a variable-speed air-source heat pump.

Predicts heat output, electricity use and COP (heat divided by electricity in the same unit) from outdoor temperature
and either heating load or compressor speed. See docs/heat-pump-model.md.

Typical usage example:

  heat_pump = HeatPump(nominal_heat_btu_per_h=20_000)
  heat_pump = heat_pump.calibrate_to_tests(
      outdoor_temp_f=[47, 17, 47], heat_btu_per_h=[20_000, 16_000, 5_000], cop=[3.4, 2.5, 4.6],
      max_heat_outdoor_temp_f=[47, 17, 5], max_heat_btu_per_h=[20_000, 16_000, 14_000],
  )
  heat_pump.compute_max_heat(outdoor_temp_f=-5)
  heat_pump.run_at_load(load_btu_per_h=10_000, outdoor_temp_f=10)
  heat_pump.run_at_speed(speed=0.5, outdoor_temp_f=10)

Numeric arguments may be scalars or arrays, and are broadcast together.
"""

import dataclasses
import warnings

import numpy as np
from scipy import optimize

from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import (
    CalibrationWarning,
    check_convergence,
    check_finite,
    check_not_negative,
    check_positive,
    warn_of_poor_fit,
)
from birches.common.units import AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM, BTU_PER_KWH, FAHRENHEIT_TO_RANKINE
from birches.heat_pump import cycle
from birches.heater import RATING_ROOM_TEMP_F, EnergySource, OperatingPoint

NOMINAL_OUTDOOR_TEMP_F = 47.0

# Median of 13 lab-tested units, from `python -m studies.calibrate_heat_pump`.
GENERIC_CONSTANTS = cycle.HeatPumpConstants(
    indoor_coil_conductance=0.07371,
    outdoor_coil_conductance=0.1161,
    work_factor=2.034,
    standby_power=0.0121,
    work_loss=0.7600,
    flow_loss=0.4833,
)
# How much the logarithm of each constant varies between those units. This is
# what lets a unit be calibrated from only a few tests.
GENERIC_LOG_SPREAD = np.array([0.12, 0.59, 0.19, 0.55, 0.63, 0.91])

# Median full airflow of the same units.
_TYPICAL_AIRFLOW_CFM_PER_BTU_PER_H = 342 / 12_000

# Automatic fan: airflow against heat output, both as fractions of the maximum.
# Medians of the lab tests.
_AUTO_FAN_HEAT_FRACTIONS = (0.4, 0.7)
_AUTO_FAN_AIRFLOW_FRACTIONS = (0.65, 1.0)

# Top compressor speed relative to nominal speed. Median of 251 products, from
# `python -m studies.makers`. Products differ widely, so prefer
# calibrate_max_heat().
_TYPICAL_TOP_SPEED_TEMPS_F = (5.0, 17.0, 47.0)
_TYPICAL_TOP_SPEED_FRACTIONS = (1.25, 1.17, 1.0)

# Performance with frost and defrosting, relative to a clean coil. The values at
# 34 F are rounded from 22 tests in damp air (https://doi.org/10.2172/1905425). The
# value at 14 F is an average COP loss at seven homes
# (https://docs.nlr.gov/docs/fy15osti/63913.pdf), also applied to heat.
_FROST_TEMPS_F = (14.0, 34.0, 39.0)
_FROST_COP_FACTORS = (0.973, 0.95, 1.0)
_FROST_HEAT_FACTORS = (0.973, 0.96, 1.0)

# Fractional COP loss as the running time approaches zero, for a unit cycling on
# and off. Midpoint of two measurements (https://doi.org/10.2172/1219231).
_CYCLING_LOSS = 0.36

# Electricity of the electronics and the heater of the compressor's oil while no heat is delivered. At about 30 F,
# twelve ducted units drew from 0 to 80 W, with a median of about 39 W (read from Figure 56 of
# https://docs.nlr.gov/docs/fy23osti/84745.pdf). The ten ductless units in data/field_hours.csv that were idle for at
# least 50 hours drew a median of 32 W. Federal rules allow new units 33 W on average (10 CFR 430.32).
TYPICAL_IDLE_POWER_KW = 0.040

# Expected calibration errors, as standard deviations of the logarithm. The
# errors follow a Student's t distribution so that outliers carry less weight.
_COP_ERROR_SCALE = 0.04
_SPEED_ERROR_SCALE = 0.05
_ERROR_DEGREES_OF_FREEDOM = 9
# Every fit to laboratory tests took at most 22 evaluations.
_MAX_FIT_EVALUATIONS = 100

# The most heat that is considered, over nominal heat. Typical units reach 1.6 in hot weather.
_MAX_HEAT_FRACTION = 3.0
_HEAT_BISECTION_STEPS = 22


@dataclasses.dataclass(frozen=True)
class HeatPump:
    """One outdoor unit and the indoor unit connected to it.

    Attributes:
        nominal_heat_btu_per_h: Maximum heat output at 47 F. Data sheets call this the maximum capacity, as distinct
            from the rated capacity.
        min_heat_fraction: Lowest continuous heat output, as a fraction of nominal heat. The unit cycles on and off
            below this.
        constants: Physical constants, usually set by calibrate_to_tests().
        full_airflow_cfm: Highest indoor airflow. None assumes a typical value for the size of the unit.
        nominal_speed: Compressor speed that delivers the nominal heat. Any unit will do. The default of 1 makes all
            speeds relative.
        top_speed_temps_f: Outdoor temperatures for top_speed_fractions, in increasing order.
        top_speed_fractions: Fastest the compressor runs at those temperatures, as fractions of nominal speed.
            Interpolated between temperatures and constant beyond them. Usually set by calibrate_max_heat().
        shutoff_temp_f: Outdoor temperature below which the unit turns off.
        has_frost_losses: Whether to include losses from frost and defrosting.
        idle_power_kw: Electricity used while the compressor rests. It hardly depends on the size of the unit.

    Example:
        >>> heat_pump = HeatPump(nominal_heat_btu_per_h=24_000)
        >>> result = heat_pump.run_at_load(12_000, outdoor_temp_f=[17, 47])
        >>> result.cop.round(1).tolist()
        [2.7, 4.6]
    """

    nominal_heat_btu_per_h: float
    min_heat_fraction: float = 0.13
    constants: cycle.HeatPumpConstants = GENERIC_CONSTANTS
    full_airflow_cfm: float | None = None
    nominal_speed: float = 1.0
    top_speed_temps_f: tuple[float, ...] = _TYPICAL_TOP_SPEED_TEMPS_F
    top_speed_fractions: tuple[float, ...] = _TYPICAL_TOP_SPEED_FRACTIONS
    shutoff_temp_f: float = -13.0
    has_frost_losses: bool = True
    idle_power_kw: float = TYPICAL_IDLE_POWER_KW

    def __post_init__(self) -> None:
        check_positive(
            nominal_heat_btu_per_h=self.nominal_heat_btu_per_h,
            full_airflow_cfm=self.full_airflow_cfm,
            nominal_speed=self.nominal_speed,
            top_speed_fractions=self.top_speed_fractions,
            indoor_coil_conductance=self.constants.indoor_coil_conductance,
            outdoor_coil_conductance=self.constants.outdoor_coil_conductance,
            work_factor=self.constants.work_factor,
        )
        check_not_negative(
            idle_power_kw=self.idle_power_kw,
            standby_power=self.constants.standby_power,
            work_loss=self.constants.work_loss,
            flow_loss=self.constants.flow_loss,
        )
        check_finite(top_speed_temps_f=self.top_speed_temps_f)
        if not 0 < self.min_heat_fraction <= 1:
            raise ValueError("min_heat_fraction must be above 0 and at most 1.")
        if len(self.top_speed_temps_f) != len(self.top_speed_fractions) or not self.top_speed_temps_f:
            raise ValueError("top_speed_temps_f and top_speed_fractions must have the same length, of at least one.")
        if np.any(np.diff(self.top_speed_temps_f) <= 0):
            raise ValueError("top_speed_temps_f must be increasing.")

    @property
    def energy_source(self) -> EnergySource:
        """Main source of energy."""
        return EnergySource.ELECTRICITY

    def run_at_load(
        self,
        load_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
    ) -> OperatingPoint:
        """Computes performance while meeting a heating load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat wanted. Infinity runs the unit at maximum output.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None lets the
                fan follow the heat output.

        Returns:
            OperatingPoint: Performance including frost, cycling losses and idle draw. Heat output is limited to the
            maximum, and the rest is reported as unmet load.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, outdoor_temp_f, room_temp_f = broadcast_floats(load_btu_per_h, outdoor_temp_f, room_temp_f)
        if np.any(load_btu_per_h < 0):
            raise ValueError("load_btu_per_h must not be negative.")

        max_heat_btu_per_h = self.compute_max_heat(outdoor_temp_f, room_temp_f=room_temp_f)
        heat_btu_per_h = np.minimum(load_btu_per_h, max_heat_btu_per_h)

        # Below its minimum output the unit runs at that minimum part of the
        # time.
        lowest_heat_btu_per_h = self.min_heat_fraction * self.nominal_heat_btu_per_h
        min_heat_btu_per_h = np.where(
            max_heat_btu_per_h == 0, lowest_heat_btu_per_h, np.minimum(lowest_heat_btu_per_h, max_heat_btu_per_h)
        )
        running_heat_btu_per_h = np.maximum(heat_btu_per_h, min_heat_btu_per_h)
        running_time_fraction = np.minimum(heat_btu_per_h / min_heat_btu_per_h, 1.0)

        cop = self.compute_steady_cop(
            running_heat_btu_per_h,
            outdoor_temp_f=outdoor_temp_f,
            room_temp_f=room_temp_f,
            airflow_fraction=airflow_fraction,
        )
        if self.has_frost_losses:
            cop *= np.interp(outdoor_temp_f, _FROST_TEMPS_F, _FROST_COP_FACTORS)
        running_power_kw = np.where(heat_btu_per_h == 0, 0.0, heat_btu_per_h / (cop * BTU_PER_KWH))
        # The cycling loss was measured over whole cycles, so it includes the idle draw. Only the larger one counts.
        idle_time_fraction = 1 - running_time_fraction
        power_kw = np.maximum(
            running_power_kw / (1 - _CYCLING_LOSS * idle_time_fraction),
            running_power_kw + self.idle_power_kw * idle_time_fraction,
        )
        return OperatingPoint.from_values(
            heat_btu_per_h=heat_btu_per_h,
            power_kw=power_kw,
            fuel_btu_per_h=np.zeros_like(heat_btu_per_h),
            unmet_load_btu_per_h=load_btu_per_h - heat_btu_per_h,
        )

    def compute_running_power(
        self, load_btu_per_h: Numbers, *, outdoor_temp_f: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> np.ndarray:
        """Computes the electricity drawn while the compressor runs to meet a load.

        Args:
            load_btu_per_h (float | np.ndarray): Heat wanted.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            np.ndarray: Electricity in kW. Below the lowest continuous output it is that of this output, at which the
            unit runs part of the time. Without a load, or where the unit gives no heat, it is the idle draw.

        Raises:
            ValueError: A load is negative.
        """
        load_btu_per_h, outdoor_temp_f, room_temp_f = broadcast_floats(load_btu_per_h, outdoor_temp_f, room_temp_f)
        if np.any(load_btu_per_h < 0):
            raise ValueError("load_btu_per_h must not be negative.")
        lowest_heat_btu_per_h = self.min_heat_fraction * self.nominal_heat_btu_per_h
        running = self.run_at_load(
            np.maximum(load_btu_per_h, lowest_heat_btu_per_h), outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        )
        is_idle = (load_btu_per_h == 0) | (running.heat_btu_per_h == 0)
        return np.asarray(np.where(is_idle, self.idle_power_kw + 0.0 * running.power_kw, running.power_kw))

    def run_at_speed(
        self,
        speed: Numbers,
        *,
        outdoor_temp_f: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
    ) -> OperatingPoint:
        """Computes performance at a fixed compressor speed.

        Args:
            speed (float | np.ndarray): Compressor speed, in the same unit as nominal_speed.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None lets the
                fan follow the heat output.

        Returns:
            OperatingPoint: Steady performance with a clean coil. There is no unmet load.

        Raises:
            ValueError: A speed is not positive, or would take more than three times the nominal heat.
        """
        speed, outdoor_temp_f, room_temp_f = broadcast_floats(speed, outdoor_temp_f, room_temp_f)
        if np.any(speed <= 0):
            raise ValueError("speed must be positive.")

        if np.any(speed > self._compute_highest_speed(outdoor_temp_f, room_temp_f, airflow_fraction)):
            raise ValueError(
                f"A speed is out of range: it would give more than {_MAX_HEAT_FRACTION:.0f} times the nominal heat. "
                f"Speeds are relative to a nominal speed of {self.nominal_speed:g}."
            )

        # The speed needed always rises with heat output, so bisect on heat.
        lower_heat_fraction = np.zeros_like(speed)
        upper_heat_fraction = np.full_like(speed, _MAX_HEAT_FRACTION)
        for _ in range(_HEAT_BISECTION_STEPS):
            middle = (lower_heat_fraction + upper_heat_fraction) / 2
            speed_needed = self.compute_required_speed(
                middle * self.nominal_heat_btu_per_h,
                outdoor_temp_f=outdoor_temp_f,
                room_temp_f=room_temp_f,
                airflow_fraction=airflow_fraction,
            )
            is_too_slow = speed_needed < speed
            lower_heat_fraction = np.where(is_too_slow, middle, lower_heat_fraction)
            upper_heat_fraction = np.where(is_too_slow, upper_heat_fraction, middle)

        heat_fraction = np.where(
            np.isnan(speed_needed + speed), np.nan, (lower_heat_fraction + upper_heat_fraction) / 2
        )
        power_fraction = self._solve_cycle(heat_fraction, outdoor_temp_f, room_temp_f, airflow_fraction).power_fraction
        return OperatingPoint.from_values(
            heat_btu_per_h=heat_fraction * self.nominal_heat_btu_per_h,
            power_kw=power_fraction * self.nominal_heat_btu_per_h / BTU_PER_KWH,
            fuel_btu_per_h=np.zeros_like(heat_fraction),
            unmet_load_btu_per_h=np.zeros_like(heat_fraction),
        )

    def compute_max_heat(self, outdoor_temp_f: Numbers, *, room_temp_f: Numbers = RATING_ROOM_TEMP_F) -> np.ndarray:
        """Computes the most heat the unit can deliver.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            np.ndarray: Maximum heat output in Btu/h, including frost losses. Zero below the shutoff temperature, and
            never more than three times the nominal heat.
        """
        outdoor_temp_f = np.asarray(outdoor_temp_f, dtype=float)
        top_speed = self.nominal_speed * np.interp(outdoor_temp_f, self.top_speed_temps_f, self.top_speed_fractions)
        top_speed = np.minimum(top_speed, self._compute_highest_speed(outdoor_temp_f, room_temp_f))
        max_heat_btu_per_h = self.run_at_speed(
            top_speed, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f
        ).heat_btu_per_h
        if self.has_frost_losses:
            max_heat_btu_per_h = max_heat_btu_per_h * np.interp(outdoor_temp_f, _FROST_TEMPS_F, _FROST_HEAT_FACTORS)
        return np.where(outdoor_temp_f < self.shutoff_temp_f, 0.0, max_heat_btu_per_h)

    def compute_steady_cop(
        self,
        heat_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
    ) -> np.ndarray:
        """Computes COP for continuous running with a clean coil.

        This is what laboratories measure. Unlike the COP of run_at_load() it has no frost or cycling losses, and does
        not limit the heat output.

        Args:
            heat_btu_per_h (float | np.ndarray): Heat output.
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None lets the
                fan follow the heat output.

        Returns:
            np.ndarray: Steady COP.
        """
        heat_fraction = np.asarray(heat_btu_per_h, dtype=float) / self.nominal_heat_btu_per_h
        return (
            heat_fraction
            / self._solve_cycle(heat_fraction, outdoor_temp_f, room_temp_f, airflow_fraction).power_fraction
        )

    def compute_required_speed(
        self,
        heat_btu_per_h: Numbers,
        *,
        outdoor_temp_f: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
    ) -> np.ndarray:
        """Computes the compressor speed needed for a steady heat output.

        Args:
            heat_btu_per_h (float | np.ndarray): Steady heat output.
            outdoor_temp_f (float | np.ndarray): Outdoor temperature.
            room_temp_f (float | np.ndarray): Temperature of the rooms.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None lets the
                fan follow the heat output.

        Returns:
            np.ndarray: Compressor speed, in the same unit as nominal_speed.
        """
        heat_fraction = np.asarray(heat_btu_per_h, dtype=float) / self.nominal_heat_btu_per_h
        displacement = self._solve_cycle(heat_fraction, outdoor_temp_f, room_temp_f, airflow_fraction).displacement
        return displacement / self._compute_nominal_displacement() * self.nominal_speed

    def calibrate_max_heat(
        self, *, outdoor_temp_f: Numbers, max_heat_btu_per_h: Numbers, room_temp_f: Numbers = RATING_ROOM_TEMP_F
    ) -> "HeatPump":
        """Sets the top compressor speed from maximum heat outputs.

        Each output is converted to the compressor speed it implies. Speed is interpolated between the temperatures
        given and held constant beyond them. The conversion depends on the constants, so if there are also tests, give
        everything to calibrate_to_tests() at once.

        Args:
            outdoor_temp_f (np.ndarray): Outdoor air temperatures, in any order.
            max_heat_btu_per_h (np.ndarray): Maximum heat output at each temperature, in steady operation without frost,
                as data sheets state it. In damp cold air compute_max_heat() then returns up to 4% less, because it
                includes frost and defrosting.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.

        Returns:
            HeatPump: A copy of this heat pump with the new speed limits.

        Raises:
            ValueError: A heat output is not positive or above three times the nominal heat, or two temperatures are the
                same.
        """
        outdoor_temps_f = np.atleast_1d(np.asarray(outdoor_temp_f, dtype=float))
        max_heats_btu_per_h = np.atleast_1d(np.asarray(max_heat_btu_per_h, dtype=float))
        if outdoor_temps_f.shape != max_heats_btu_per_h.shape:
            raise ValueError("Each maximum heat output needs its own outdoor temperature.")
        check_finite(outdoor_temp_f=outdoor_temps_f, room_temp_f=room_temp_f)
        self._check_heat(max_heat_btu_per_h=max_heats_btu_per_h)
        if len(set(outdoor_temps_f)) < len(outdoor_temps_f):
            raise ValueError("There must be only one maximum heat output for each outdoor temperature.")
        order = np.argsort(outdoor_temps_f)
        outdoor_temps_f = outdoor_temps_f[order]
        room_temps_f = np.broadcast_to(np.asarray(room_temp_f, dtype=float), order.shape)[order]
        top_speeds = self.compute_required_speed(
            max_heats_btu_per_h[order], outdoor_temp_f=outdoor_temps_f, room_temp_f=room_temps_f
        )
        return dataclasses.replace(
            self,
            top_speed_temps_f=tuple(outdoor_temps_f.tolist()),
            top_speed_fractions=tuple((top_speeds / self.nominal_speed).tolist()),
        )

    def compute_test_errors(
        self,
        *,
        outdoor_temp_f: Numbers,
        heat_btu_per_h: Numbers,
        cop: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
    ) -> np.ndarray:
        """Computes how far the model is from tests: predicted over measured COP, less 1.

        A few percent is normal after a calibration.

        Args:
            outdoor_temp_f (float | np.ndarray): Outdoor air temperature in each test.
            heat_btu_per_h (float | np.ndarray): Heat output in each test.
            cop (float | np.ndarray): Measured COP in each test.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None lets the
                fan follow the heat output.

        Returns:
            np.ndarray: Error of each test, as a fraction. Positive where the model is too optimistic.
        """
        predicted_cop = self.compute_steady_cop(
            heat_btu_per_h, outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f, airflow_fraction=airflow_fraction
        )
        return predicted_cop / np.asarray(cop, dtype=float) - 1

    def calibrate_to_tests(
        self,
        *,
        outdoor_temp_f: Numbers,
        heat_btu_per_h: Numbers,
        cop: Numbers,
        room_temp_f: Numbers = RATING_ROOM_TEMP_F,
        airflow_fraction: Numbers | None = None,
        speed: Numbers | None = None,
        prior_constants: cycle.HeatPumpConstants = GENERIC_CONSTANTS,
        prior_log_spread: Numbers = GENERIC_LOG_SPREAD,
        max_heat_outdoor_temp_f: Numbers | None = None,
        max_heat_btu_per_h: Numbers | None = None,
    ) -> "HeatPump":
        """Fits the physical constants to measured performance.

        Each constant starts from the prior and moves only as far as the tests justify, so three tests can be enough.
        Tests should be steady and free of frost, and should cover a range of loads and temperatures.

        Args:
            outdoor_temp_f (np.ndarray): Outdoor air temperature in each test.
            heat_btu_per_h (np.ndarray): Heat output in each test.
            cop (np.ndarray): Measured COP in each test.
            room_temp_f (float | np.ndarray): Temperature of the air entering the indoor unit.
            airflow_fraction (float | np.ndarray | None): Indoor airflow as a fraction of full airflow. None assumes the
                fan follows the heat output.
            speed (np.ndarray | None): Compressor speed in each test, in any unit, with NaN where it is unknown. None if
                it was never measured. Speeds improve the fit and also set nominal_speed.
            prior_constants (HeatPumpConstants): Expected constants before seeing the tests.
            prior_log_spread (np.ndarray): Standard deviation of the logarithm of each constant around its expected
                value.
            max_heat_outdoor_temp_f (np.ndarray | None): Outdoor air temperatures of the maximum heat outputs. None
                keeps the top speeds of the compressor.
            max_heat_btu_per_h (np.ndarray | None): Maximum heat output at each of them, in a room at 70 F. See
                calibrate_max_heat().

        Returns:
            HeatPump: A copy of this heat pump with the fitted constants and maximum heat.

        Raises:
            ValueError: A test is impossible: a heat output or COP is not positive, a heat output is above three times
                the nominal heat, or a COP is above the limit of physics.
            RuntimeError: No best fit was found.

        Warns:
            CalibrationWarning: The fitted model is far from the tests, needs less electricity than an ideal compressor,
                or has maximum heat outputs from an earlier calibration, which no longer hold.
        """
        if (max_heat_outdoor_temp_f is None) != (max_heat_btu_per_h is None):
            raise ValueError("Give max_heat_outdoor_temp_f and max_heat_btu_per_h together.")
        outdoor_temp_f, heat_btu_per_h, cop, room_temp_f = broadcast_floats(
            np.atleast_1d(outdoor_temp_f), heat_btu_per_h, cop, room_temp_f
        )
        check_finite(outdoor_temp_f=outdoor_temp_f, room_temp_f=room_temp_f)
        check_positive(cop=cop)
        self._check_heat(heat_btu_per_h=heat_btu_per_h)
        # Carnot's limit between the two air temperatures, which no machine can pass.
        if np.any(cop * (room_temp_f - outdoor_temp_f) >= room_temp_f + FAHRENHEIT_TO_RANKINE):
            raise ValueError(
                "A COP is higher than physics allows at its temperatures. Check that it is not a percentage."
            )
        speed = np.broadcast_to(np.asarray(np.nan if speed is None else speed, dtype=float), heat_btu_per_h.shape)
        if np.any(speed <= 0):
            raise ValueError("speed must be positive, or NaN where it is unknown.")
        has_speed = np.isfinite(speed)
        heat_fraction = heat_btu_per_h / self.nominal_heat_btu_per_h
        prior_log_constants = np.log(prior_constants)
        prior_log_spread = np.asarray(prior_log_spread)

        def compute_errors(log_constants: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
            """Returns the log errors in COP and speed, and the nominal speed."""
            candidate = dataclasses.replace(self, constants=cycle.HeatPumpConstants(*np.exp(log_constants)))
            result = candidate._solve_cycle(heat_fraction, outdoor_temp_f, room_temp_f, airflow_fraction)
            cop_errors = np.log(heat_fraction / result.power_fraction / cop)
            if not has_speed.any():
                return cop_errors, np.array([]), self.nominal_speed
            speed_fractions = result.displacement / candidate._compute_nominal_displacement()
            # The nominal speed that best matches the measured speeds.
            log_speed_ratios = np.log(speed_fractions[has_speed] / speed[has_speed])
            typical_log_ratio = np.median(log_speed_ratios)
            return (cop_errors, log_speed_ratios - typical_log_ratio, float(np.exp(-typical_log_ratio)))

        def compute_residuals(log_constants: np.ndarray) -> np.ndarray:
            cop_errors, speed_errors, _ = compute_errors(log_constants)
            scaled_errors = np.concatenate([cop_errors / _COP_ERROR_SCALE, speed_errors / _SPEED_ERROR_SCALE])
            prior_errors = (log_constants - prior_log_constants) / prior_log_spread
            return np.concatenate([_reduce_outliers(scaled_errors), prior_errors])

        solution = optimize.least_squares(
            compute_residuals,
            prior_log_constants,
            x_scale=np.maximum(prior_log_spread, 0.05),
            max_nfev=_MAX_FIT_EVALUATIONS,
            ftol=1e-5,
            xtol=1e-4,
        )
        check_convergence(solution)
        _, _, nominal_speed = compute_errors(solution.x)
        calibrated = dataclasses.replace(
            self, constants=cycle.HeatPumpConstants(*np.exp(solution.x).tolist()), nominal_speed=nominal_speed
        )
        warn_of_poor_fit(
            calibrated.compute_test_errors(
                outdoor_temp_f=outdoor_temp_f,
                heat_btu_per_h=heat_btu_per_h,
                cop=cop,
                room_temp_f=room_temp_f,
                airflow_fraction=airflow_fraction,
            )
        )
        if calibrated.constants.work_factor < 1:
            warnings.warn(
                "To match the tests, the compressor would need less electricity than an ideal one. The COPs are "
                "probably too high.",
                CalibrationWarning,
                stacklevel=2,
            )
        if max_heat_outdoor_temp_f is not None and max_heat_btu_per_h is not None:
            return calibrated.calibrate_max_heat(
                outdoor_temp_f=max_heat_outdoor_temp_f, max_heat_btu_per_h=max_heat_btu_per_h
            )
        if self.top_speed_fractions != _TYPICAL_TOP_SPEED_FRACTIONS:
            warnings.warn(
                "The maximum heat of this heat pump was set before its constants, which have now changed it. Give the "
                "maximum heat outputs to calibrate_to_tests() too.",
                CalibrationWarning,
                stacklevel=2,
            )
        return calibrated

    def _compute_highest_speed(
        self, outdoor_temp_f: Numbers, room_temp_f: Numbers, airflow_fraction: Numbers | None = None
    ) -> np.ndarray:
        """Computes the compressor speed at the highest heat output that the model covers."""
        highest_heat_btu_per_h = _MAX_HEAT_FRACTION * self.nominal_heat_btu_per_h
        return self.compute_required_speed(
            highest_heat_btu_per_h,
            outdoor_temp_f=outdoor_temp_f,
            room_temp_f=room_temp_f,
            airflow_fraction=airflow_fraction,
        )

    def _check_heat(self, **heats_btu_per_h: np.ndarray) -> None:
        """Checks measured heat outputs, whose usual mistakes are other units and a nominal heat that is too low."""
        check_positive(**heats_btu_per_h)
        for name, heat_btu_per_h in heats_btu_per_h.items():
            if np.any(heat_btu_per_h > _MAX_HEAT_FRACTION * self.nominal_heat_btu_per_h):
                raise ValueError(
                    f"{name} is more than {_MAX_HEAT_FRACTION:.0f} times the nominal heat of "
                    f"{self.nominal_heat_btu_per_h:,.0f} Btu/h. Check nominal_heat_btu_per_h and the units."
                )

    def _solve_cycle(
        self, heat_fraction: Numbers, outdoor_temp_f: Numbers, room_temp_f: Numbers, airflow_fraction: Numbers | None
    ) -> cycle.CycleResult:
        """Solves the cycle for heat given as a fraction of nominal heat."""
        if airflow_fraction is None:
            airflow_fraction = np.interp(heat_fraction, _AUTO_FAN_HEAT_FRACTIONS, _AUTO_FAN_AIRFLOW_FRACTIONS)
        airflow_fraction = np.asarray(airflow_fraction, dtype=float)
        if self.full_airflow_cfm is None:
            airflow_per_btu_per_h = _TYPICAL_AIRFLOW_CFM_PER_BTU_PER_H
        else:
            airflow_per_btu_per_h = self.full_airflow_cfm / self.nominal_heat_btu_per_h
        return cycle.solve_cycle(
            self.constants,
            heat_fraction=np.asarray(heat_fraction, dtype=float),
            outdoor_temp_f=np.asarray(outdoor_temp_f, dtype=float),
            room_temp_f=np.asarray(room_temp_f, dtype=float),
            airflow_fraction=airflow_fraction,
            air_capacity_rate=(AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM * airflow_per_btu_per_h * airflow_fraction),
        )

    def _compute_nominal_displacement(self) -> np.ndarray:
        """Returns the displacement that delivers the nominal heat."""
        return self._solve_cycle(
            np.array(1.0), NOMINAL_OUTDOOR_TEMP_F, RATING_ROOM_TEMP_F, airflow_fraction=1.0
        ).displacement


def _reduce_outliers(scaled_errors: np.ndarray) -> np.ndarray:
    """Shrinks large errors, so their squares sum to a Student's t likelihood."""
    return np.sign(scaled_errors) * np.sqrt(
        _ERROR_DEGREES_OF_FREEDOM * np.log1p(scaled_errors**2 / _ERROR_DEGREES_OF_FREEDOM)
    )
