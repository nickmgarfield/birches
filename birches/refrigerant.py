"""R-410A properties as polynomials, so the model does not need CoolProp.

The coefficients in r410a.json, next to this file, were fitted to CoolProp (https://doi.org/10.1021/ie4033999). Running
`python -m birches.refrigerant` in a clone of the repository regenerates them, and is the only step that needs CoolProp.
"""

import importlib.resources
import json
import pathlib
from typing import NamedTuple

import numpy as np

SUPERHEAT_F = 9.0
SUBCOOLING_F = 9.0
EVAPORATING_RANGE_F = (-67.0, 77.0)
CONDENSING_RANGE_F = (50.0, 154.0)

# CoolProp works in SI units.
_PA_PER_PSI = 6894.76
_J_PER_KG_PER_BTU_PER_LB = 2326.0
_KG_PER_M3_PER_LB_PER_FT3 = 16.0185

_WORK_POLYNOMIAL_ORDER = 4
_WORK_TEMP_SCALE_F = 100.0
_COEFFICIENTS_NAME = "r410a.json"


def _load_coefficients() -> dict[str, np.ndarray]:
    text = importlib.resources.files(__package__).joinpath(_COEFFICIENTS_NAME).read_text(encoding="utf-8")
    coefficients = json.loads(text)
    return {name: np.array(values) for name, values in coefficients.items()}


_COEFFICIENTS = _load_coefficients()


class PropertyTable(NamedTuple):
    """Exact refrigerant properties on a grid of temperatures.

    Attributes:
        evaporating_temps_f: Evaporating temperatures.
        condensing_temps_f: Condensing temperatures.
        evaporating_pressures: Saturation pressures while evaporating, psi.
        condensing_pressures: Saturation pressures while condensing, psi.
        suction_enthalpies: Vapor entering the compressor, Btu/lb.
        liquid_enthalpies: Liquid leaving the condenser, Btu/lb.
        suction_densities: Vapor entering the compressor, lb/ft3.
        isentropic_works: Ideal compression work, Btu/lb. Rows are evaporating temperatures and columns are condensing
            temperatures.
    """

    evaporating_temps_f: np.ndarray
    condensing_temps_f: np.ndarray
    evaporating_pressures: np.ndarray
    condensing_pressures: np.ndarray
    suction_enthalpies: np.ndarray
    liquid_enthalpies: np.ndarray
    suction_densities: np.ndarray
    isentropic_works: np.ndarray


def compute_saturation_pressure(temp_f):
    """Computes the saturation pressure.

    Args:
        temp_f (float | np.ndarray): Temperature of the refrigerant.

    Returns:
        np.ndarray: Pressure in psi.
    """
    return np.exp(np.polyval(_COEFFICIENTS["log_pressure"], temp_f))


def compute_suction_density(evaporating_temp_f):
    """Computes the density of the vapor that enters the compressor.

    Args:
        evaporating_temp_f (float | np.ndarray): Temperature at which the refrigerant evaporates.

    Returns:
        np.ndarray: Density in lb/ft3.
    """
    return np.exp(np.polyval(_COEFFICIENTS["log_suction_density"], evaporating_temp_f))


def compute_suction_enthalpy(evaporating_temp_f):
    """Computes the enthalpy of the vapor that enters the compressor.

    Args:
        evaporating_temp_f (float | np.ndarray): Temperature at which the refrigerant evaporates.

    Returns:
        np.ndarray: Enthalpy in Btu/lb.
    """
    return np.polyval(_COEFFICIENTS["suction_enthalpy"], evaporating_temp_f)


def compute_liquid_enthalpy(condensing_temp_f):
    """Computes the enthalpy of the liquid that leaves the condenser.

    Args:
        condensing_temp_f (float | np.ndarray): Temperature at which the refrigerant condenses.

    Returns:
        np.ndarray: Enthalpy in Btu/lb.
    """
    return np.polyval(_COEFFICIENTS["liquid_enthalpy"], condensing_temp_f)


def compute_isentropic_work(evaporating_temp_f, condensing_temp_f):
    """Computes the ideal work of compression.

    Args:
        evaporating_temp_f (float | np.ndarray): Temperature at which the refrigerant evaporates.
        condensing_temp_f (float | np.ndarray): Temperature at which the refrigerant condenses.

    Returns:
        np.ndarray: Work in Btu/lb.
    """
    terms = _work_polynomial_terms(evaporating_temp_f, condensing_temp_f)
    return np.maximum(terms @ _COEFFICIENTS["isentropic_work"], 0)


def _work_polynomial_terms(evaporating_temp_f, condensing_temp_f):
    """Returns every product of powers up to the polynomial order."""
    evaporating = np.asarray(evaporating_temp_f) / _WORK_TEMP_SCALE_F
    condensing = np.asarray(condensing_temp_f) / _WORK_TEMP_SCALE_F
    terms = [
        evaporating**evaporating_power * condensing**condensing_power
        for evaporating_power in range(_WORK_POLYNOMIAL_ORDER + 1)
        for condensing_power in range(_WORK_POLYNOMIAL_ORDER + 1 - evaporating_power)
    ]
    return np.stack(terms, axis=-1)


def _fahrenheit_to_kelvin(temp_f):
    return (temp_f + 459.67) / 1.8


def compute_exact_density(temp_f, pressure_psi):
    """Computes the density of vapor with CoolProp.

    Args:
        temp_f (float | np.ndarray): Temperature of the vapor.
        pressure_psi (float | np.ndarray): Absolute pressure of the vapor.

    Returns:
        np.ndarray: Density in lb/ft3.
    """
    from CoolProp import CoolProp

    density = CoolProp.PropsSI(
        "D", "T", _fahrenheit_to_kelvin(np.asarray(temp_f)), "P", np.asarray(pressure_psi) * _PA_PER_PSI, "R410A"
    )
    return density / _KG_PER_M3_PER_LB_PER_FT3


def compute_exact_properties() -> PropertyTable:
    """Computes the properties that the polynomials approximate.

    Returns:
        PropertyTable: Properties from CoolProp over the full temperature range.
    """
    # Optional dependency, needed only to regenerate or test the polynomials.
    from CoolProp import CoolProp

    def get(output, input_1, value_1, input_2, value_2):
        return CoolProp.PropsSI(output, input_1, value_1, input_2, value_2, "R410A")

    evaporating_temps_f = np.linspace(*EVAPORATING_RANGE_F, 41)
    condensing_temps_f = np.linspace(*CONDENSING_RANGE_F, 30)
    evaporating_temps_k = _fahrenheit_to_kelvin(evaporating_temps_f)
    condensing_temps_k = _fahrenheit_to_kelvin(condensing_temps_f)

    evaporating_pressures = get("P", "T", evaporating_temps_k, "Q", 1)
    condensing_pressures = get("P", "T", condensing_temps_k, "Q", 0)
    suction_state = ("P", evaporating_pressures, "T", _fahrenheit_to_kelvin(evaporating_temps_f + SUPERHEAT_F))
    suction_enthalpies = get("H", *suction_state)
    discharge_enthalpies = np.array(
        [
            get("H", "P", condensing_pressures, "S", np.full_like(condensing_pressures, entropy))
            for entropy in get("S", *suction_state)
        ]
    )
    return PropertyTable(
        evaporating_temps_f=evaporating_temps_f,
        condensing_temps_f=condensing_temps_f,
        evaporating_pressures=evaporating_pressures / _PA_PER_PSI,
        condensing_pressures=condensing_pressures / _PA_PER_PSI,
        suction_enthalpies=suction_enthalpies / _J_PER_KG_PER_BTU_PER_LB,
        liquid_enthalpies=get(
            "H", "P", condensing_pressures, "T", _fahrenheit_to_kelvin(condensing_temps_f - SUBCOOLING_F)
        )
        / _J_PER_KG_PER_BTU_PER_LB,
        suction_densities=get("D", *suction_state) / _KG_PER_M3_PER_LB_PER_FT3,
        isentropic_works=(discharge_enthalpies - suction_enthalpies[:, None]) / _J_PER_KG_PER_BTU_PER_LB,
    )


def main() -> None:
    """Refits the polynomials and writes the coefficients file."""
    table = compute_exact_properties()
    evaporating_grid, condensing_grid = np.meshgrid(table.evaporating_temps_f, table.condensing_temps_f, indexing="ij")
    is_realistic = condensing_grid - evaporating_grid > 7
    work_coefficients = np.linalg.lstsq(
        _work_polynomial_terms(evaporating_grid[is_realistic], condensing_grid[is_realistic]),
        table.isentropic_works[is_realistic],
        rcond=None,
    )[0]
    coefficients = {
        "log_pressure": np.polyfit(
            np.r_[table.evaporating_temps_f, table.condensing_temps_f],
            np.log(np.r_[table.evaporating_pressures, table.condensing_pressures]),
            5,
        ),
        "suction_enthalpy": np.polyfit(table.evaporating_temps_f, table.suction_enthalpies, 4),
        "log_suction_density": np.polyfit(table.evaporating_temps_f, np.log(table.suction_densities), 4),
        "liquid_enthalpy": np.polyfit(table.condensing_temps_f, table.liquid_enthalpies, 5),
        "isentropic_work": work_coefficients,
    }
    serializable = {name: list(values) for name, values in coefficients.items()}
    path = pathlib.Path(__file__).with_name(_COEFFICIENTS_NAME)
    path.write_text(json.dumps(serializable, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
