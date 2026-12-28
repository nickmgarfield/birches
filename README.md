# Which heat?

Compares ways to heat a house: heat pumps, oil, propane and wood. The equipment models are tested against published
measurements, and the house is simulated by [OCHRE](https://github.com/NREL/OCHRE), from a national laboratory. Heat is in
Btu, temperature in °F and money in dollars.

This is a proof of concept. It plans the cheapest day of heating for one house, and estimates the heat loss of any US address
from public data. It does not yet compare yearly costs for an address.

## Try it

Needs Python 3.11 or 3.12 and [Poetry](https://python-poetry.org). OCHRE does not support newer versions of Python.

    poetry install
    poetry run python -m heating.plan --date 2025-01-21    # the cheapest day for the example house
    poetry run python -m heating.sensitivity               # does a wood stove pay, by size and insulation?
    poetry run python -m homescan.server                   # 3D model and heat loss from an address, in the browser
    poetry run python -m pytest tests

## What is where

| Folder | What it holds |
|---|---|
| `model/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses |
| `heating/` | The planner, which finds the cheapest way to heat a house for a day |
| `homescan/` | A 3D model and heat-loss estimate from an address |
| `example/` | An invented house, with real weather and a simulated meter |
| `data/` | Published measurements that the models are tested against, with their sources |
| `studies/` | Programs that fit and test the models |
| `docs/` | Papers on how well each model works |

To describe your own house, copy `example/` to `my-house/`. Git ignores that folder. See `heating/README.md`.

## The papers

- [Heat pumps in the laboratory](docs/heat-pump-model.md)
- [Heat pumps installed in homes](docs/installed-heat-pumps.md)
- [Oil boilers](docs/oil-boiler-model.md)
- [Wood stoves](docs/wood-stove-model.md)
- [Ducts and propane](docs/ducts-and-propane.md)
- [The house and the planner](docs/house-model.md)
