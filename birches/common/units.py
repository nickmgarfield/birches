"""Unit conversions.

Heat and fuel are in Btu and Btu per hour, electricity in kWh and kW, temperature in degrees Fahrenheit, airflow in
cubic feet per minute, area in square feet and mass in pounds. Tables transcribed from metric publications keep the
units of the source, and are converted as they are loaded.
"""

BTU_PER_KWH = 3412.14
LB_PER_KG = 2.20462
FT2_PER_M2 = 10.7639
CFM_PER_M3_PER_H = 0.588578

# Density times specific heat of standard air, in Btu/h per F for each cfm.
AIR_CAPACITY_BTU_PER_H_PER_F_PER_CFM = 1.08


def celsius_to_fahrenheit(temp_c):
    """Converts a temperature from Celsius to Fahrenheit.

    Args:
        temp_c (float | np.ndarray): Temperature in C.

    Returns:
        float | np.ndarray: Temperature in F.
    """
    return temp_c * 1.8 + 32
