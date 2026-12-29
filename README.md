# Birches

**B**uilding **I**nsulation, **R**esilience, **C**arbon and **H**eating **E**quipment **S**imulator.

Models of the ways to heat a house: heat pumps, oil, propane, gas and wood. They say what a heater uses to meet a load,
and what that emits. The equipment models are tested against published measurements, and the house is simulated by
[OCHRE](https://github.com/NREL/OCHRE), from a national laboratory. Heat is in Btu and temperature in °F.

## Install

    pip install birches
    pip install "birches[house]"    # with the house simulator

The first needs only NumPy and SciPy, on Python 3.11 or newer. The second adds OCHRE, which needs Python 3.11 or 3.12.

```python
import birches

heat_pump = birches.HeatPump(nominal_heat_btu_per_h=24_000)
hour = heat_pump.run_at_load(12_000, outdoor_temp_f=17)
print(hour.power_kw)
```

## Compare heaters

[examples/compare_heaters.py](https://github.com/nickmgarfield/birches/blob/main/examples/compare_heaters.py) runs seven
ways to heat an average house in Maine through a year. It is one file that needs only `pip install birches`, and
`python examples/compare_heaters.py` prints:

    The house needs 62 million Btu of heat a year.
    Natural gas boiler    $ 1,323   8,701 lb CO2
    Wood stove            $ 1,555   7,999 lb CO2
    Ductless heat pumps   $ 1,656   3,089 lb CO2
    Central heat pump     $ 2,270   4,232 lb CO2
    Propane boiler        $ 2,904  10,110 lb CO2
    Oil boiler            $ 3,058  14,535 lb CO2
    Electric baseboards   $ 5,493  10,243 lb CO2

The heat loss, the weather and the prices are at the top of the file, to be replaced with your own. The costs are those of
energy alone, without equipment, installation or service, and nobody has checked them against yearly bills yet.

## What is where

| Folder | What it holds |
|---|---|
| `birches/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses, and their emissions. [Guide](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) |
| `examples/` | The comparison above |
| `data/` | Published measurements that the models are tested against. [Every source](https://github.com/nickmgarfield/birches/blob/main/data/references.md) is listed |
| `studies/` | Programs that fit and test the models |
| `docs/` | Papers on how well each model works |

To work on the code, clone the repository and run `uv sync`. See
[CONTRIBUTING.md](https://github.com/nickmgarfield/birches/blob/main/CONTRIBUTING.md).

## The papers

Each begins with a summary in plain words. The PDFs are for reading and printing.

| Subject | On GitHub | To print |
|---|---|---|
| Heat pumps in the laboratory | [heat-pump-model](https://github.com/nickmgarfield/birches/blob/main/docs/heat-pump-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/heat-pump-model.pdf) |
| Heat pumps installed in homes | [installed-heat-pump-model](https://github.com/nickmgarfield/birches/blob/main/docs/installed-heat-pump-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/installed-heat-pump-model.pdf) |
| Oil boilers | [oil-boiler-model](https://github.com/nickmgarfield/birches/blob/main/docs/oil-boiler-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/oil-boiler-model.pdf) |
| Wood stoves | [wood-stove-model](https://github.com/nickmgarfield/birches/blob/main/docs/wood-stove-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/wood-stove-model.pdf) |
| Ducts and propane | [duct-propane-model](https://github.com/nickmgarfield/birches/blob/main/docs/duct-propane-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/duct-propane-model.pdf) |
| The house | [house-model](https://github.com/nickmgarfield/birches/blob/main/docs/house-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/house-model.pdf) |
| Greenhouse gases, and three ways to count wood | [emissions-model](https://github.com/nickmgarfield/birches/blob/main/docs/emissions-model.md) | [PDF](https://github.com/nickmgarfield/birches/blob/main/docs/pdfs/emissions-model.pdf) |

## License

[MIT](https://github.com/nickmgarfield/birches/blob/main/LICENSE)
