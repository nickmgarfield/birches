# Birches

**B**uilding **I**nsulation, **R**esilience, **C**arbon and **H**eating **E**quipment **S**imulator.

Compares ways to heat a house: heat pumps, oil, propane and wood. The equipment models are tested against published
measurements, and the house is simulated by [OCHRE](https://github.com/NREL/OCHRE), from a national laboratory. Heat is in
Btu, temperature in °F and money in dollars.

This is a proof of concept. Describe a house in one file, and it compares what a year of heating would cost with each
system. It also plans the cheapest day of heating.

## Try it

Needs a clone of [the repository](https://github.com/nickmgarfield/birches) and
[uv](https://docs.astral.sh/uv/getting-started/installation/), which installs everything else, including Python 3.12.

    uv sync
    uv run python -m heating.plan --date 2025-01-21    # the cheapest day for the example house
    uv run python -m heating.sensitivity               # does a wood stove pay, by size and insulation?
    uv run python -m comparison.compare ME             # yearly costs and greenhouse gases, at the prices of Maine
    uv run python -m pytest tests

## Use the models in your own code

The models also install as a library, without the programs above:

    pip install birches
    pip install "birches[house]"    # with the house simulator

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
| `birches/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses, and their emissions. [Guide](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) |
| `comparison/` | Yearly cost and greenhouse gases of each heating system for one house |
| `heating/` | The planner, which finds the cheapest way to heat a house for a day |
| `example/` | An invented house, with real weather and a simulated meter |
| `data/` | Published measurements that the models are tested against. [Every source](https://github.com/nickmgarfield/birches/blob/main/data/references.md) is listed |
| `studies/` | Programs that fit and test the models |
| `docs/` | Papers on how well each model works |

To describe your own house, copy `example/` to `my-house/`. Git ignores that folder. See `heating/README.md`.
To change the code, see [CONTRIBUTING.md](https://github.com/nickmgarfield/birches/blob/main/CONTRIBUTING.md).

## How the yearly comparison works

1. `house.toml` describes the house. Whatever it leaves out is given a typical value.
2. OCHRE holds the house at its usual temperature through the latest whole year in `weather.csv`.
3. Each system is sized for the house. The equipment models give the fuel and electricity it uses in every hour.
4. Average prices for homes in the state turn that into dollars.

It covers energy alone: no equipment, installation, service or hot water. Nobody has checked it against yearly bills yet.
Prices are in `data/fuel_prices.csv`, and `studies/create_fuel_prices.py` updates them.

## The papers

Each begins with a summary in plain words. The PDFs are for reading and printing.

| Subject | On GitHub | To print |
|---|---|---|
| Heat pumps in the laboratory | [heat-pump-model](https://github.com/nickmgarfield/birches/blob/main/docs/heat-pump-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/heat-pump-model.pdf) |
| Heat pumps installed in homes | [installed-heat-pump-model](https://github.com/nickmgarfield/birches/blob/main/docs/installed-heat-pump-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/installed-heat-pump-model.pdf) |
| Oil boilers | [oil-boiler-model](https://github.com/nickmgarfield/birches/blob/main/docs/oil-boiler-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/oil-boiler-model.pdf) |
| Wood stoves | [wood-stove-model](https://github.com/nickmgarfield/birches/blob/main/docs/wood-stove-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/wood-stove-model.pdf) |
| Ducts and propane | [duct-propane-model](https://github.com/nickmgarfield/birches/blob/main/docs/duct-propane-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/duct-propane-model.pdf) |
| The house and the planner | [house-model](https://github.com/nickmgarfield/birches/blob/main/docs/house-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/house-model.pdf) |
| Greenhouse gases, and three ways to count wood | [emissions-model](https://github.com/nickmgarfield/birches/blob/main/docs/emissions-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/emissions-model.pdf) |

## License

[MIT](https://github.com/nickmgarfield/birches/blob/main/LICENSE)
