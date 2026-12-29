"""Fits the polynomials in birches/heat_pump/refrigerant.py to the exact properties of R-410A from CoolProp.

Running `python -m studies.fit_refrigerant` writes birches/heat_pump/r410a.json. It takes a second.
See https://doi.org/10.1021/ie4033999 for CoolProp.
"""

import json
import pathlib
from typing import NamedTuple

import numpy as np
from CoolProp import CoolProp

from birches.common.units import PA_PER_PSI, fahrenheit_to_kelvin
from birches.heat_pump import refrigerant

# CoolProp works in SI units.
_J_PER_KG_PER_BTU_PER_LB = 2326.0
_KG_PER_M3_PER_LB_PER_FT3 = 16.0185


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


def compute_exact_density(temp_f, pressure_psi):
    """Computes the density of vapor with CoolProp.

    Args:
        temp_f (float | np.ndarray): Temperature of the vapor.
        pressure_psi (float | np.ndarray): Absolute pressure of the vapor.

    Returns:
        np.ndarray: Density in lb/ft3.
    """
    density = CoolProp.PropsSI(
        "D", "T", fahrenheit_to_kelvin(np.asarray(temp_f)), "P", np.asarray(pressure_psi) * PA_PER_PSI, "R410A"
    )
    return density / _KG_PER_M3_PER_LB_PER_FT3


def compute_exact_properties() -> PropertyTable:
    """Computes the properties that the polynomials approximate.

    Returns:
        PropertyTable: Properties from CoolProp over the full temperature range.
    """

    def get(output, input_1, value_1, input_2, value_2):
        return CoolProp.PropsSI(output, input_1, value_1, input_2, value_2, "R410A")

    evaporating_temps_f = np.linspace(*refrigerant.EVAPORATING_RANGE_F, 41)
    condensing_temps_f = np.linspace(*refrigerant.CONDENSING_RANGE_F, 30)
    evaporating_temps_k = fahrenheit_to_kelvin(evaporating_temps_f)
    condensing_temps_k = fahrenheit_to_kelvin(condensing_temps_f)

    evaporating_pressures = get("P", "T", evaporating_temps_k, "Q", 1)
    condensing_pressures = get("P", "T", condensing_temps_k, "Q", 0)
    suction_state = (
        "P",
        evaporating_pressures,
        "T",
        fahrenheit_to_kelvin(evaporating_temps_f + refrigerant.SUPERHEAT_F),
    )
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
        evaporating_pressures=evaporating_pressures / PA_PER_PSI,
        condensing_pressures=condensing_pressures / PA_PER_PSI,
        suction_enthalpies=suction_enthalpies / _J_PER_KG_PER_BTU_PER_LB,
        liquid_enthalpies=get(
            "H", "P", condensing_pressures, "T", fahrenheit_to_kelvin(condensing_temps_f - refrigerant.SUBCOOLING_F)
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
        refrigerant.compute_work_terms(evaporating_grid[is_realistic], condensing_grid[is_realistic]),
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
    path = pathlib.Path(refrigerant.__file__).with_name(refrigerant.COEFFICIENTS_NAME)
    path.write_text(json.dumps(serializable, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
