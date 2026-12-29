"""Numbers and arrays, which the models accept alike."""

from typing import TypeAlias

import numpy as np
import numpy.typing as npt

# What a model accepts wherever its documentation says float | np.ndarray: a number, a list, an array or a column of a
# table. Several of them are broadcast together, so one outdoor temperature can go with many loads.
Numbers: TypeAlias = npt.ArrayLike


def broadcast_floats(*values: Numbers) -> tuple[np.ndarray, ...]:
    """Converts numbers and arrays to arrays of floats with one common shape.

    Args:
        *values (float | np.ndarray): What to convert.

    Returns:
        tuple[np.ndarray, ...]: One array for each. They may share memory, so they should not be changed.

    Example:
        >>> [array.tolist() for array in broadcast_floats(1, [2, 3])]
        [[1.0, 1.0], [2.0, 3.0]]
    """
    return tuple(np.broadcast_arrays(*(np.asarray(value, dtype=float) for value in values)))
