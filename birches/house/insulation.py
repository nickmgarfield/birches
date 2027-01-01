"""Kinds of insulation, and the resistance of a thickness of each.

  Insulation            The kinds.
  R_PER_IN              The resistance of an inch of each.
  compute_insulation_r  The resistance of a thickness, which is what the constructions of a building ask for.

The values are those of new insulation that fills its space. Batts come in the thicknesses of framing lumber: 3.5, 5.5
and 7.25 inches.
"""

import enum

from birches.common.checks import check_not_negative


class Insulation(enum.Enum):
    """Kinds of insulation."""

    GLASS_FIBER_BATT = "glass_fiber_batt"
    MINERAL_WOOL_BATT = "mineral_wool_batt"
    WOOD_FIBER_BATT = "wood_fiber_batt"
    CELLULOSE_LOOSE = "cellulose_loose"
    CELLULOSE_DENSE = "cellulose_dense"
    WOOD_FIBER_LOOSE = "wood_fiber_loose"
    OPEN_CELL_FOAM = "open_cell_foam"
    CLOSED_CELL_FOAM = "closed_cell_foam"


# Resistance of an inch, in ft2 F h/Btu.
R_PER_IN = {
    # ASSUMED: R-11 in 3.5 inches and R-19 in 6.25, the common batts of older houses.
    Insulation.GLASS_FIBER_BATT: 3.2,
    # Rockwool Comfortbatt is labeled R-15 at 3.5 inches, R-23 at 5.5 and R-30 at 7.25.
    Insulation.MINERAL_WOOL_BATT: 4.2,
    # TimberHP TimberBatt: R-14 at 3.5 inches and R-22 at 5.5, evaluation report ESR-5388 of ICC-ES.
    Insulation.WOOD_FIBER_BATT: 4.0,
    # ASSUMED: cellulose blown onto an attic floor, once it has settled. Typical of the trade.
    Insulation.CELLULOSE_LOOSE: 3.2,
    # ASSUMED: cellulose packed into a closed cavity. Typical of the trade.
    Insulation.CELLULOSE_DENSE: 3.5,
    # TimberHP TimberFill on an attic floor: R-19 at a settled 5.7 inches and R-30 at 8.9, from its data sheet.
    Insulation.WOOD_FIBER_LOOSE: 3.4,
    # ASSUMED: typical of spray foam of each kind.
    Insulation.OPEN_CELL_FOAM: 3.7,
    Insulation.CLOSED_CELL_FOAM: 6.5,
}


def compute_insulation_r(kind: Insulation, thickness_in: float) -> float:
    """Computes the resistance of a thickness of insulation.

    Args:
        kind (Insulation): Kind of insulation.
        thickness_in (float): Its thickness in inches.

    Returns:
        float: Resistance in ft2 F h/Btu, the R-value printed on insulation.

    Raises:
        ValueError: The thickness is negative or not a number.

    Example:
        >>> compute_insulation_r(Insulation.WOOD_FIBER_BATT, 5.5)
        22.0
    """
    check_not_negative(thickness_in=thickness_in)
    return R_PER_IN[kind] * thickness_in
