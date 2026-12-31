# Contributing

`uv sync` installs what the studies and tests need, in the versions of `uv.lock`. Put `uv run` in front of a command to
use them, as in `uv run ruff check .`. To add a package, run `uv add` for the library itself, `uv add --group studies` for
the studies, or `uv add --group dev` for tools. A pull request should include the changed `uv.lock`.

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

**What a method is about comes first, and conditions are keywords**: `heat_pump.run_at_load(12_000, outdoor_temp_f=17)`.
Loads and temperatures are all bare numbers, so nobody would notice if two of them changed places. All equipment names them
alike, and `efficiency` always means heat over all energy used at the house.

**Modules live in the package of what they describe**, so that their paths explain them: `birches.heat_pump.cycle`, not
`birches.cycle`. Each package offers its classes by name, so other code imports `from birches.heat_pump import HeatPump`.
Constants stay in the module that defines them. What several models share goes in `birches.common`.
[birches/README.md](birches/README.md) lists them all.

**Create objects with class methods**, so that they are found on the class: `WoodStove.from_type`, `DuctSystem.from_house`,
`OilBoiler.from_inspection`, `Building.from_toml`. A free function that returns an object hides from its users.

**Every number names its unit**, in arguments, attributes, columns and constants: `outdoor_temp_f`, `heat_btu_per_h`,
`BTU_PER_KWH`. Units are those of the US. Shares and efficiencies are fractions and need none. One quantity has one name
everywhere: `room_temp_f` is the temperature of the rooms, and `setting_f` is that of the thermostat.

**Every constant names its source**, as a link to the publication or the program in `studies/` that fitted it. A value without
one is marked `ASSUMED:`. Publications are also listed in full in [data/references.md](data/references.md), with the data
files that came from them.

**Bad input never gives a believable answer.** Every public class checks its attributes in `__post_init__` with the
functions of `birches/common/checks.py`, which name the attribute and its value. A calibration refuses tests it cannot use, raises
an error if it finds no best fit, and warns with `CalibrationWarning` if the fit is poor. Missing weather or load (NaN)
gives a missing result. Add the bad values to `tests/test_checks.py`.

**The library is annotated**, and `mypy` checks it. An argument that may be one number or many is of type `Numbers`, from
`birches/common/arrays.py`, and results are NumPy arrays even for a single number.

**Docstrings say how to call the code.** They follow the Google style and give the type of each argument and result:
`outdoor_temp_f (float | np.ndarray): Outdoor temperature.` They also name the errors that the function raises on purpose.
Dataclasses list `Attributes:`, whose types are in the code. The main classes have an `Example:`, which
`tests/test_docstrings.py` runs. The skills `python-docstrings` and `humanizer` in `.claude/skills/` check docstrings and
prose.

## Commits and issues

GitHub runs `ruff check .`, `ruff format --check .`, `mypy` and all tests on every push, on each version of Python that
OCHRE supports. It also installs the library alone on the newest version. The steps are in
`.github/workflows/checks.yml`.

A commit that settles an issue says `Fixes #12`, and GitHub closes the issue once the commit reaches `main`.

## Releases

1. Add the changes to `CHANGELOG.md` under the new version.
2. Run `uv version --bump minor`, or `patch` if nothing changes for those who use the library. This edits
   `pyproject.toml` and `uv.lock`. Merge both into `main`.
3. On GitHub, publish a release whose new tag is `v` and that version, such as `v0.2.0`.

`.github/workflows/release.yml` then runs all checks, builds the library and uploads it to
[PyPI](https://pypi.org/project/birches/). It stops if the tag and the version differ. PyPI never accepts the same version
twice, so a mistake needs a new one.

PyPI shows `README.md` too, where relative links lead nowhere. Its links are therefore whole addresses.

## Papers

Papers in `docs/` follow [docs/style-guide.md](docs/style-guide.md). After changing one, run
`uv run python docs/pdfs/make_pdfs.py` to print its PDF again. `uv run python -m docs.figures.make_figures` redraws the
figures.
