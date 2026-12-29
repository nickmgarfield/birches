# Birches

**B**uilding **I**nsulation, **R**esilience, **C**arbon and **H**eating **E**quipment **S**imulator.

Compares ways to heat a house: heat pumps, oil, propane and wood. The equipment models are tested against published
measurements, and the house is simulated by [OCHRE](https://github.com/NREL/OCHRE), from a national laboratory. Heat is in
Btu, temperature in °F and money in dollars.

This is a proof of concept. It estimates the heat loss of a US address from public data, and compares what a year of heating
would cost there with each system. For one house in detail, it plans the cheapest day of heating.

## Try it

Needs Python 3.11 or 3.12 and [Poetry](https://python-poetry.org). OCHRE does not support newer versions of Python.

    poetry install
    poetry run python -m heating.plan --date 2025-01-21    # the cheapest day for the example house
    poetry run python -m heating.sensitivity               # does a wood stove pay, by size and insulation?
    poetry run python -m homescan.server                   # 3D model and yearly costs for an address, in the browser
    poetry run python -m comparison.compare "address"      # the yearly costs and greenhouse gases, as text
    poetry run python -m pytest tests

## Use the models in your own code

The models also install as a library, without the programs above:

    pip install "birches @ git+https://github.com/nickmgarfield/birches"
    pip install "birches[house] @ git+https://github.com/nickmgarfield/birches"    # with the house simulator

The first needs only NumPy and SciPy, on Python 3.11 or newer. The second adds OCHRE, which needs Python 3.11 or 3.12.

```python
import birches

heat_pump = birches.HeatPump(nominal_heat_btu_per_h=24_000)
hour = heat_pump.run_at_load(12_000, outdoor_temp_f=17)
print(hour.power_kw)
```

## What is where

| Folder | What it holds |
|---|---|
| `birches/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses, and their emissions |
| `comparison/` | Yearly cost and greenhouse gases of each heating system for one house |
| `heating/` | The planner, which finds the cheapest way to heat a house for a day |
| `homescan/` | A 3D model and heat-loss estimate from an address |
| `example/` | An invented house, with real weather and a simulated meter |
| `data/` | Published measurements that the models are tested against. [Every source](data/references.md) is listed |
| `studies/` | Programs that fit and test the models |
| `docs/` | Papers on how well each model works |

To describe your own house, copy `example/` to `my-house/`. Git ignores that folder. See `heating/README.md`.
To change the code, see [CONTRIBUTING.md](CONTRIBUTING.md).

## How the yearly comparison works

1. The scan gives a low, a middle and a high estimate of the heat loss. See `homescan/`.
2. OCHRE heats each version to 68 °F through a typical year of weather in that county.
3. Each system is sized for the house. The equipment models give the fuel and electricity it uses in every hour.
4. Average prices for homes in the state turn that into dollars. You can change them on the page.

It covers energy alone: no equipment, installation, service or hot water. Nobody has checked it against yearly bills yet.
Prices are in `data/fuel_prices.csv`, and `studies/create_fuel_prices.py` updates them.

## The papers

Each begins with a summary in plain words. The PDFs are for reading and printing.

| Subject | On GitHub | To print |
|---|---|---|
| Heat pumps in the laboratory | [heat-pump-model](docs/heat-pump-model.md) | [PDF](docs/pdfs/heat-pump-model.pdf) |
| Heat pumps installed in homes | [installed-heat-pump-model](docs/installed-heat-pump-model.md) | [PDF](docs/pdfs/installed-heat-pump-model.pdf) |
| Oil boilers | [oil-boiler-model](docs/oil-boiler-model.md) | [PDF](docs/pdfs/oil-boiler-model.pdf) |
| Wood stoves | [wood-stove-model](docs/wood-stove-model.md) | [PDF](docs/pdfs/wood-stove-model.pdf) |
| Ducts and propane | [duct-propane-model](docs/duct-propane-model.md) | [PDF](docs/pdfs/duct-propane-model.pdf) |
| The house and the planner | [house-model](docs/house-model.md) | [PDF](docs/pdfs/house-model.pdf) |
| Greenhouse gases, and three ways to count wood | [emissions-model](docs/emissions-model.md) | [PDF](docs/pdfs/emissions-model.pdf) |

## License

[MIT](LICENSE)
