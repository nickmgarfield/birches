"""Fuel use of oil boilers that supply hot water to baseboards or radiators.

Predicts fuel and electricity use from the heating and hot water load. A boiler loses heat for as long as it is kept
hot, whether or not the house needs heat, so its efficiency depends on load. See docs/oil-boiler-model.md.

Typical usage example:

  boiler = OilBoiler.from_inspection(
      nominal_heat_btu_per_h=100_000, combustion_efficiency=0.84, control=BoilerControl.KEPT_WARM
  )
  result = boiler.run_at_load(load_btu_per_h=14_000)
  gallons_per_hour = result.fuel_btu_per_h / OIL.btu_per_unit

Numeric arguments may be scalars or arrays, and are broadcast together. Efficiencies use the higher heating value of the
fuel, as US ratings do.
"""

import dataclasses
import enum

import numpy as np
from scipy import optimize

from birches.boiler.base import DESIGN_WATER_TEMP_F, Boiler, check_water_temp
from birches.common.arrays import Numbers, broadcast_floats
from birches.common.checks import check_convergence, check_not_negative, check_positive, warn_of_poor_fit
from birches.fuel import OIL, Fuel
from birches.heater import RATING_ROOM_TEMP_F

# Medians of the laboratory tests, from `python -m studies.validate_boiler`.
_COMBUSTION_TO_STEADY_LOSS = 0.047
_TYPICAL_STEADY_EFFICIENCY = 0.792
_TYPICAL_IDLE_LOSS_FRACTIONS = {"kept_warm": 0.0175, "cold_start": 0.0045, "tank": 0.0060}

# Expected size of the calibration errors, beyond which a test counts as an outlier.
_CALIBRATION_ERROR_SCALE = 0.03
# Limits of the calibrated steady efficiency and idle loss.
_STEADY_EFFICIENCY_RANGE = (0.3, 1.0)
_IDLE_LOSS_RANGE = (1e-4, 0.2)
# Tests may exceed the nominal heat by this much, because the burner's output varies. In the laboratory it did by 5%.
_NOMINAL_HEAT_TOLERANCE = 0.10
# Least difference between the heat outputs of the tests, over nominal heat, that tells idle and steady losses apart.
_LEAST_HEAT_RANGE = 0.10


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


@dataclasses.dataclass(frozen=True, kw_only=True)
class OilBoiler(Boiler):
    """An oil boiler and its controls.

    Attributes:
        nominal_heat_btu_per_h: Heat output with the burner on continuously. Labels call this the DOE capacity.
        steady_efficiency: Efficiency with the burner on continuously, including heat lost through the jacket.
        water_temp_f: Boiler water temperature. An outdoor reset control lowers this in mild weather.
        idle_loss_fraction: Fuel needed to keep the boiler ready with no load, as in Boiler. The other attributes are
            those of Boiler too.

    Example:
        >>> boiler = OilBoiler.from_inspection(100_000, combustion_efficiency=0.84, control=BoilerControl.KEPT_WARM)
        >>> result = boiler.run_at_load(20_000)
        >>> round(float(result.fuel_efficiency), 2)
        0.74
    """

    steady_efficiency: float = _TYPICAL_STEADY_EFFICIENCY
    water_temp_f: float = DESIGN_WATER_TEMP_F
    idle_loss_fraction: float = _TYPICAL_IDLE_LOSS_FRACTIONS["kept_warm"]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_water_temp(water_temp_f=self.water_temp_f)
        if not 0 < self.steady_efficiency <= 1:
            raise ValueError("steady_efficiency must be above 0 and at most 1.")

    @property
    def fuel(self) -> Fuel:
        """What the boiler burns."""
        return OIL

    @property
    def supply_water_temp_f(self) -> float:
        """Temperature of the water as it leaves for the house, which is the hottest in the boiler."""
        return self.water_temp_f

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

    def compute_test_errors(self, *, heat_btu_per_h: Numbers, fuel_btu_per_h: Numbers) -> np.ndarray:
        """Computes how far the model is from tests: predicted over measured fuel use, less 1.

        A few percent is normal after a calibration.

        Args:
            heat_btu_per_h (float | np.ndarray): Average heat output in each test, for heating and hot water together.
            fuel_btu_per_h (float | np.ndarray): Average fuel use in each test.

        Returns:
            np.ndarray: Error of each test, as a fraction. Positive where the model uses more fuel than the test.
        """
        heat_fraction = np.asarray(heat_btu_per_h, dtype=float) / self.nominal_heat_btu_per_h
        # Unlike run_at_load(), this follows a burner that gives a little more than its nominal heat.
        fuel_fraction = self._compute_fuel_fraction(heat_fraction, RATING_ROOM_TEMP_F)
        return fuel_fraction * self.nominal_fuel_btu_per_h / np.asarray(fuel_btu_per_h, dtype=float) - 1

    def calibrate_to_tests(self, *, heat_btu_per_h: Numbers, fuel_btu_per_h: Numbers) -> "OilBoiler":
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
        heat_btu_per_h, fuel_btu_per_h = broadcast_floats(heat_btu_per_h, fuel_btu_per_h)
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

        def create_candidate(parameters: np.ndarray) -> "OilBoiler":
            steady_efficiency, log_idle_loss_fraction = parameters
            return dataclasses.replace(
                self, steady_efficiency=steady_efficiency, idle_loss_fraction=np.exp(log_idle_loss_fraction)
            )

        solution = optimize.least_squares(
            lambda parameters: np.log(
                1
                + create_candidate(parameters).compute_test_errors(
                    heat_btu_per_h=heat_btu_per_h, fuel_btu_per_h=fuel_btu_per_h
                )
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
        warn_of_poor_fit(calibrated.compute_test_errors(heat_btu_per_h=heat_btu_per_h, fuel_btu_per_h=fuel_btu_per_h))
        return calibrated
