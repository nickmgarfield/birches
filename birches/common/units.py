"""Unit conversions.

Heat and fuel are in Btu and Btu per hour, electricity in kWh and kW, temperature in degrees Fahrenheit, airflow in
cubic feet per minute, area in square feet and mass in pounds. Tables transcribed from metric publications keep the
units of the source, and are converted as they are loaded.
"""

from typing import TypeVar

# Whatever arithmetic works on, such as a number, an array or a column of a table.
_Values = TypeVar("_Values")

BTU_PER_KWH = 3412.14
W_PER_BTU_PER_H = 1000 / BTU_PER_KWH
BTU_PER_MMBTU = 1e6
LB_PER_KG = 2.20462

M_PER_FT = 0.3048
FT_PER_M = 1 / M_PER_FT
M2_PER_FT2 = M_PER_FT**2
FT2_PER_M2 = 1 / M2_PER_FT2
CFM_PER_M3_PER_H = FT_PER_M**3 / 60
CFM_PER_M3_PER_S = 3600 * CFM_PER_M3_PER_H
M_PER_S_PER_MPH = 0.44704

PA_PER_PSI = 6894.76
ATMOSPHERE_PSI = 101_325 / PA_PER_PSI
# Heat transfer coefficients in W/m2 K for each Btu/h ft2 F, and resistances the other way around.
W_PER_M2_K_PER_BTU_PER_H_PER_FT2_F = 5.678

# Absolute zero is this far below 0 F and 0 C.
FAHRENHEIT_TO_RANKINE = 459.67
CELSIUS_TO_KELVIN = 273.15

# Density times specific heat of standard air, in Btu/h per F for each cfm.
AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM = 1.08


def celsius_to_fahrenheit(temp_c: _Values) -> _Values:
    """Converts a temperature from Celsius to Fahrenheit.

    Args:
        temp_c (float | np.ndarray): Temperature in C.

    Returns:
        float | np.ndarray: Temperature in F.

    Example:
        >>> celsius_to_fahrenheit(100.0)
        212.0
    """
    return temp_c * 1.8 + 32  # type: ignore[operator, return-value]


def fahrenheit_to_celsius(temp_f: _Values) -> _Values:
    """Converts a temperature from Fahrenheit to Celsius.

    Args:
        temp_f (float | np.ndarray): Temperature in F.

    Returns:
        float | np.ndarray: Temperature in C.

    Example:
        >>> fahrenheit_to_celsius(212.0)
        100.0
    """
    return (temp_f - 32) / 1.8  # type: ignore[operator, return-value]


def fahrenheit_to_kelvin(temp_f: _Values) -> _Values:
    """Converts a temperature from Fahrenheit to Kelvin.

    Args:
        temp_f (float | np.ndarray): Temperature in F.

    Returns:
        float | np.ndarray: Temperature in K.
    """
    return (temp_f + FAHRENHEIT_TO_RANKINE) / 1.8  # type: ignore[operator, return-value]
