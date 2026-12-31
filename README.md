# Birches

**B**uilding **I**nsulation, **R**esilience, **C**arbon and **H**eating **E**quipment **S**imulator.

Birches is a Python library that answers four questions about heating a house: how much energy a heater uses to keep it
warm, what that costs, what it emits, and what happens when the power goes out. It models heat pumps, oil, propane and
gas boilers, furnaces and their ducts, wood stoves and electric baseboards. Heat is in Btu and temperature in °F.

    pip install birches

```python
import birches

heat_pump = birches.HeatPump(nominal_heat_btu_per_h=24_000)
hour = heat_pump.run_at_load(12_000, outdoor_temp_f=17)
print(hour.power_kw, hour.cop)
```

## Why use it

The label on a heater gives one number, measured in a laboratory under fixed conditions. A house asks for a different
amount of heat every hour, and what the heater uses then depends on things the label leaves out. Birches models them:

- A heat pump's efficiency changes with the load as well as with the cold, and ducted systems in homes typically reach
  about three quarters of their laboratory efficiency.
- An oil boiler loses heat for as long as it is hot. One that is three times too large and also makes the hot water
  uses 16% more fuel in a year than its label implies, as a median.
- A 95% furnace with bare, leaky ducts in a basement delivers about 74% of its fuel to the rooms.
- A boiler or a furnace runs through an outage on a few hundred watts. A central heat pump needs about 4 kW.

Three things set it apart from a whole-building simulator:

- **It asks for what an owner knows.** A heater needs its size, and takes a data sheet or a service tag if you have
  one. A house needs a heat loss, or a description that may have gaps, which typical values fill.
- **All heaters work alike.** Each has `compute_max_heat`, `run_at_load` and `compute_running_power`, and the results
  carry the same names in the same units. Comparing seven of them is a loop, not seven programs.
- **It is small and fast.** The equipment models need NumPy, SciPy and nothing compiled of their own. They take arrays,
  so the 8,760 hours of a year are one call that takes under a second.

## Why trust it

Because each model was compared with published measurements, and the result is written down, including where it falls
short. These are the headline figures of the papers listed below:

| Model | Compared with | How close | Not checked yet |
|---|---|---|---|
| Heat pump, laboratory | 218 tests of 13 units | Median error of 3% in heat output and 4% in efficiency on tests the calibrated model had not seen, and 8% in efficiency with typical values | Frost and cycling are rough |
| Heat pump, in a home | 58 heat pumps metered in 44 homes, and 160 more in Maine | Right on average for each type of system | One home is typically off by 24%, so it gives a range |
| Oil boiler | 10 heating systems in a laboratory | Median error of 3% when fitted to tests, and of 4% over a year from a service tag | Boilers in homes |
| Furnace and ducts | 22 and 17 homes | Heat that reaches the average house: 75% predicted, 71% measured. One home is off by 7 points | A particular set of ducts needs a leakage test |
| Wood stove | 73 laboratory tests and 9 stoves in homes | Efficiency off by a median of 3 percentage points on 27 tests the model had not seen | Metered heat in a home |
| House, simulated by [OCHRE](https://github.com/NREL/OCHRE) | 4 houses, and 10 homes for air leakage | Mean error of 12% in heat loss and 22% in air leakage | How fast a house cools without heat |
| Greenhouse gases | Factors of the EPA | | Wood has three published answers, and all three are offered |
| Power outages | Built on the models above | | The surge of starting motors is left out. Hours of cooling rest on the unchecked rate above |

The same habits hold throughout the code:

- **Every number has a source.** Each constant names the publication or the program that produced it, and the few that
  are assumptions are marked `ASSUMED:`. The measurements are in
  [data/](https://github.com/nickmgarfield/birches/blob/main/data), and [data/references.md](https://github.com/nickmgarfield/birches/blob/main/data/references.md)
  says where each file came from.
- **Every result can be reproduced.** From a clone, `python -m studies.validate_boiler` and its siblings fit and test
  the models again from those files.
- **Bad input never gives a believable answer.** Impossible values raise an error that names them. Missing weather
  gives a missing result, never an hour without heating. A ratio that does not apply, such as the COP of a boiler, is
  NaN.
- **It is tested.** More than 500 tests run on every push, the library is type-checked, and the examples in this file
  and in the docstrings are run as tests.

It is also young. This is version 0.1, and the defaults are those of New England: its power plants, its weather and
its fuels. The comparison of costs below has not been checked against yearly bills.
Use it to compare options and to see what matters, not in place of an installer's load calculation.

## What it does

### Energy, cost and carbon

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
energy alone, without equipment, installation or service.

### Resilience

Almost every heater needs electricity, but not the same amount. `HeaterOnBackup` is any heater on a generator or a
battery, and it is a heater too, so it goes wherever one goes:

```python
import birches

boiler = birches.HeaterOnBackup(birches.OilBoiler(85_000), max_power_kw=1.0)
heat_pump = birches.HeaterOnBackup(birches.HeatPump(41_000), max_power_kw=1.0)
for heater in (boiler, heat_pump):
    room_temp_f = birches.compute_holding_temp(heater, heat_loss_btu_per_h_per_f=467, outdoor_temp_f=5)
    print(heater.energy_source.value, round(float(room_temp_f)))
```

On one kW the boiler holds 68 °F and the heat pump 35 °F. `compute_holding_temp` is where the house settles in a long
outage, which follows from the heat loss and the equipment alone.
[examples/ride_out_outage.py](https://github.com/nickmgarfield/birches/blob/main/examples/ride_out_outage.py) does this
for the same house and heaters on a home battery, and prints:

    5 F outdoors, and a battery of 13.5 kWh that gives 5 kW.
                             draws   holds        for
    Oil boiler              0.3 kW    68 F    127 hours
    Natural gas boiler      0.3 kW    68 F     91 hours
    Propane furnace         0.5 kW    68 F     58 hours
    Ductless heat pumps     3.3 kW    67 F      4 hours
    Central heat pump       4.2 kW    63 F      3 hours
    Electric baseboards     8.6 kW    42 F      3 hours
    Wood stove                   -    40 F  as long as the wood
    No heat                      -     5 F

How fast a house cools on its way there depends on the heat stored in its walls. With the house simulator, an outage is
a `HouseSimulation` whose heaters are on backup, and `compute_hours_above` counts the hours until the rooms reach a
temperature such as freezing. No measurement has confirmed that rate yet, and the simulated house cools fast, so read
those hours as a low estimate.

### The house

    pip install "birches[house]"

adds OCHRE, the residential simulator of the National Renewable Energy Laboratory, which needs Python 3.11 or 3.12. It
steps a house and its heaters through the weather hour by hour, with thermostats, setbacks and a stove. Without it, the
library runs on Python 3.11 and newer.

The [guide to the library](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) lists every class and
function.

## What is where

| Folder | What it holds |
|---|---|
| `birches/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses, their emissions and their outages. [Guide](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) |
| `examples/` | The two programs above |
| `data/` | Published measurements that the models are tested against. [Every source](https://github.com/nickmgarfield/birches/blob/main/data/references.md) is listed |
| `studies/` | Programs that fit and test the models |
| `docs/` | Papers on how well each model works |

Only `birches/` is installed by pip. To work on the code, clone the repository and run `uv sync`. See
[CONTRIBUTING.md](https://github.com/nickmgarfield/birches/blob/main/CONTRIBUTING.md). Changes are in
[CHANGELOG.md](https://github.com/nickmgarfield/birches/blob/main/CHANGELOG.md).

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
