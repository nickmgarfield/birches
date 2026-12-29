"""Checks that every model uses to refuse impossible values, and to judge how well it fits measurements.

A value that is not a number fails every check, because comparisons with NaN are false.
"""

import warnings
from collections.abc import Callable
from typing import TypeVar

import numpy as np
from scipy import optimize

from birches.common.arrays import Numbers

# Fits to laboratory tests are off by up to 15% for 13 heat pumps and 16% for 10 boilers with more than three tests, as
# the root of the mean squared error. See studies/calibrate_heat_pump.py and studies/validate_boiler.py.
_POOR_FIT_ERROR = 0.25

Known = TypeVar("Known")


class CalibrationWarning(UserWarning):
    """A model was calibrated, but its result should not be trusted without a look at the measurements."""


def check_positive(**values: Numbers | None) -> None:
    """Checks that every value is a finite number above zero. None passes, because it means unknown.

    Args:
        **values (float | np.ndarray | None): Values to check, by the name that the message should use.

    Raises:
        ValueError: A value is zero, negative or not finite.
    """
    _check(values, lambda value: (value > 0) & (value < np.inf), "must be positive")


def check_not_negative(**values: Numbers | None) -> None:
    """Checks that every value is a finite number of zero or more. None passes.

    Args:
        **values (float | np.ndarray | None): Values to check, by the name that the message should use.

    Raises:
        ValueError: A value is negative or not finite.
    """
    _check(values, lambda value: (value >= 0) & (value < np.inf), "must not be negative or missing")


def check_share(**values: Numbers | None) -> None:
    """Checks that every value lies between 0 and 1. None passes.

    Args:
        **values (float | np.ndarray | None): Values to check, by the name that the message should use.

    Raises:
        ValueError: A value lies outside that range or is missing.
    """
    _check(values, lambda value: (value >= 0) & (value <= 1), "must be between 0 and 1")


def check_finite(**values: Numbers | None) -> None:
    """Checks that every value is a finite number. None passes.

    Args:
        **values (float | np.ndarray | None): Values to check, by the name that the message should use.

    Raises:
        ValueError: A value is infinite or missing.
    """
    _check(values, np.isfinite, "must be a number")


def get_known(value: Known | None, name: str) -> Known:
    """Returns a value that may be None, for code that cannot do without it.

    Args:
        value (object | None): The value, or None if it is unknown.
        name (str): What to call it in the message.

    Returns:
        object: The value.

    Raises:
        ValueError: It is unknown.
    """
    if value is None:
        raise ValueError(f"{name} is unknown.")
    return value


def check_convergence(solution: optimize.OptimizeResult) -> None:
    """Checks that an optimization of SciPy found the best fit.

    Args:
        solution (scipy.optimize.OptimizeResult): What the optimization returned.

    Raises:
        RuntimeError: It gave up before it found the best fit.
    """
    if not solution.success:
        raise RuntimeError(f"The calibration found no best fit: {solution.message} Check the measurements.")


def warn_of_poor_fit(errors: Numbers) -> None:
    """Warns if a calibrated model is further from its tests than real equipment usually is.

    Args:
        errors (np.ndarray): Predicted over measured value in each test, less 1.
    """
    log_errors = np.log1p(np.atleast_1d(errors))
    typical = np.sqrt(np.mean(log_errors**2))
    if typical > _POOR_FIT_ERROR:
        worst = int(np.argmax(np.abs(log_errors)))
        warnings.warn(
            f"The calibrated model misses the tests by {np.expm1(typical):.0%} on average, and test {worst + 1} by "
            f"{np.expm1(log_errors[worst]):+.0%}. Check the units and the values of the tests.",
            CalibrationWarning,
            stacklevel=3,
        )


def _check(values: dict[str, Numbers | None], is_valid: Callable[[np.ndarray], np.ndarray], rule: str) -> None:
    for name, value in values.items():
        if value is None:
            continue
        numbers = np.atleast_1d(np.asarray(value, dtype=float))
        wrong = numbers[~is_valid(numbers)]
        if wrong.size:
            raise ValueError(f"{name} {rule}, but is {wrong[0]:g}.")
