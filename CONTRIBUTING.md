# Contributing

## Code style

The code follows the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html), with two deliberate
exceptions: lines may have 120 characters, and classes, functions and constants may be imported by name. `ruff check .` and
`ruff format .` must pass.

**Classes are nouns** that make sense without their module, because people read them as `birches.HeatPump`.
An enum that lists kinds of something ends in `Type`, such as `FoundationType`, and its members hold text. Numbers that
belong to them go in a table beside it, because Python merges members with equal values. The attribute that says which kind
an object is, is called `kind`.

**Functions and methods start with a verb, and then narrow it down**: `compute_max_heat`, `run_at_load`. Someone who types
`heat_pump.run_` should see every way to run it.

| Verb | Meaning | Example |
|---|---|---|
| `compute_` | Returns a quantity and changes nothing | `compute_flue_loss` |
| `run_` | Returns full performance under given conditions, or advances a simulation | `run_at_load`, `run_hour` |
| `from_` | Class method that creates an object from what the user knows | `WoodStove.from_type`, `Site.from_weather` |
| `create_`, `load_`, `list_`, `replace_` | Does what it says | `load_field_units` |

**Create objects with class methods**, so that they are found on the class: `WoodStove.from_type`, `DuctSystem.from_house`,
`OilBoiler.from_inspection`, `Building.from_toml`. A free function that returns an object hides from its users.

**Every number names its unit**, in arguments, attributes, columns and constants: `outdoor_temp_f`, `heat_btu_per_h`,
`BTU_PER_KWH`. Units are those of the US. Shares and efficiencies are fractions and need none. One quantity has one name
everywhere: `room_temp_f` is the temperature of the rooms, and `setting_f` is that of the thermostat.

**Every constant names its source**, as a link to the publication or the program in `studies/` that fitted it. A value without
one is marked `ASSUMED:`.

**Bad input never gives a believable answer.** Every public class checks its attributes in `__post_init__` with the
functions of `birches/checks.py`, which name the attribute and its value. A calibration refuses tests it cannot use, raises
an error if it finds no best fit, and warns with `CalibrationWarning` if the fit is poor. Missing weather or load (NaN)
gives a missing result. Add the bad values to `tests/test_checks.py`.

## Commits and issues

GitHub runs `ruff check .`, `ruff format --check .` and all tests on every push, on each version of Python that OCHRE
supports. It also installs the library alone on the newest version. The steps are in `.github/workflows/checks.yml`.

A commit that settles an issue says `Fixes #12`, and GitHub closes the issue once the commit reaches `main`.

Papers in `docs/` follow [docs/STYLE.md](docs/STYLE.md).
