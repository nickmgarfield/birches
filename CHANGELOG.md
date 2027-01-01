# Changes

## 0.1.0

The first release on PyPI.

- Heat pumps in the laboratory and in homes, oil and condensing boilers, furnaces and their ducts, wood stoves and
  electric baseboards, with one interface: `compute_max_heat`, `run_at_load` and `compute_running_power`.
- Greenhouse gases of every energy source, with three ways to count the carbon in wood.
- Power outages: `HeaterOnBackup`, `compute_holding_temp`, `compute_supply_hours` and `compute_hours_above`.
- Houses, simulated by OCHRE, with the extra `house`. A zone can be a whole house or a stack of rooms, and
  `WallSection` describes walls that were renovated in parts, and `compute_insulation_r` gives the R-value of a
  thickness of mineral wool, wood fiber, cellulose, glass fiber or foam.
  Kerosene is a fuel. Five examples with figures, in `examples/`. `compute_sash_leak_share` gives the drafts through old single-pane windows and what storm windows stop of them.
