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

A whole-building simulator can answer some of this, but it wants a full description of the building first. Birches
asks for what an owner knows. A heater needs its size, and takes a data sheet or a service tag if you have one. A house
needs a heat loss, or a description with gaps, which typical values fill.

All heaters work alike. Each has `compute_max_heat`, `run_at_load` and `compute_running_power`, and the results carry
the same names in the same units, so comparing seven of them is one loop.

The equipment models need only NumPy and SciPy. They take arrays, so the 8,760 hours of a year are one call that takes
under a second.

## Why trust it

Each model was compared with published measurements, and its paper reports the result, including where the model
falls short. These are the main figures of the papers listed below:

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

The code can be checked the same way:

- Each constant names the publication or the program that produced it, and the few that are assumptions are marked
  `ASSUMED:`. The measurements are in [data/](https://github.com/nickmgarfield/birches/blob/main/data), and
  [data/references.md](https://github.com/nickmgarfield/birches/blob/main/data/references.md) says where each file came
  from.
- From a clone, `python -m studies.validate_boiler` and the programs beside it fit and test the models again from
  those files.
- Impossible values raise an error that names them. Missing weather gives a missing result, never an hour without
  heating. A ratio that does not apply, such as the COP of a boiler, is NaN.
- More than 500 tests run on every push, the library is type-checked, and the examples in this file and in the
  docstrings are run as tests.

This is version 0.1, and its defaults are those of New England: the power plants, the weather and the fuels. The
comparison of costs below has not been checked against yearly bills. The library compares options for a house. It does
not replace an installer's load calculation.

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

![What each heater costs and emits in a year](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/compare_heaters.png)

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

![The room temperature that each heater holds on a battery](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/ride_out_outage.png)

How fast a house cools on its way there depends on the heat stored in its walls. With the house simulator, an outage is
a `HouseSimulation` whose heaters are on backup, and `compute_hours_above` counts the hours until the rooms reach a
temperature such as freezing. No measurement has confirmed that rate yet, and the simulated house cools fast, so read
those hours as a low estimate.

How much resilience is worth depends on how often the power fails.
[examples/choose_backup_power.py](https://github.com/nickmgarfield/birches/blob/main/examples/choose_backup_power.py)
takes the outages that Central Maine Power reports every year and asks what a generator adds to three sets of heaters
in one house.

![Hours without power in each year from 2013 to 2025 for the average customer of Central Maine Power](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/backup_outages.png)

Without a generator, only the house with a wood stove stays above freezing. A portable generator is enough for every
set of heaters, because kerosene heaters and a boiler draw little and the heat pumps can run slowly. A standby
generator holds the same temperature for five times the money. It starts by itself, which the model does not count.

![Room temperature that three sets of heaters hold in an outage, with and without a generator](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/backup_temps.png)

![Money spent on a portable and a standby generator from 2020 to 2035](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/backup_cost.png)

    The average customer of Central Maine Power lost power for 17 hours a year from
    2013 to 2025, in 2.8 outages. The worst year was 2017, with 45 hours.

    Room temperature that the heaters hold in an outage at 25 F outdoors:
                                       No generator  Portable generator   Standby generator
    Heat pumps and wood stove                  45 F                68 F                68 F
    Kerosene heaters                           25 F                68 F                68 F
    Propane boiler                             25 F                68 F                68 F

    What being ready costs from 2020 to 2035, in which the power is out for 281 hours:
    No generator                      $0
    Portable generator            $3,500, $13 for each hour without power
    Standby generator            $18,200, $65 for each hour without power

### The house

    pip install "birches[house]"

adds OCHRE, the residential simulator of the National Renewable Energy Laboratory, which needs Python 3.11 or 3.12. It
steps a house and its heaters through the weather hour by hour, with thermostats, setbacks and a stove. Without it, the
library runs on Python 3.11 and newer.

Old houses are rarely improved all at once.
[examples/renovate_old_house.py](https://github.com/nickmgarfield/birches/blob/main/examples/renovate_old_house.py)
describes one room by room: built around 1930 without insulation, then cellulose in the walls and the attic, a south
wall redone with spray foam downstairs and rockwool upstairs, and foam on the basement wall above the ground. The
cellulose saved about $1,900 a year. Redoing a wall that already had cellulose saved about $10.

![Heat loss of the house after each renovation, by part](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/renovate_history.png)

The house still has its old single-pane windows. Storm windows add a second pane, and they stop close to half of the
drafts through the sashes, as measured on 24 old windows in Vermont.

![Heat lost by the windows through the glass and with drafts, with and without storm windows](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/renovate_windows.png)

Of the jobs that could come next, sealing the attic floor pays first. More cellulose in the attic, mineral wool in the
basement ceiling and storm windows follow. Batts on the attic floor save what cellulose saves and cost five times as
much.

![What each of the next renovations saves a year, with its cost](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/renovate_next.png)

The prices are of materials only, and several of them are assumed: the example marks which. The air leakage is an
estimate from the age of the house, so a blower door test comes before any of this. The program prints the numbers
behind the figures:

    Heat loss at 5 F outdoors in Btu/h, and the cost of a year with heat pumps.
                                     walls    ceilings    openings  foundation air leakage       total   a year
    As built                        24,100      14,100      11,700       8,200      17,300      75,300  $ 4,700
    Cellulose in the walls           9,200      14,300      11,800       8,300      17,300      60,900  $ 3,550
    Cellulose in the attic           9,300       3,200      12,000       8,400      17,300      50,200  $ 2,850
    South wall redone                9,100       3,200      12,000       8,400      17,300      50,000  $ 2,840
    Foam on the basement wall        9,100       3,200      12,000       8,200      17,300      49,800  $ 2,830

    Today the house needs 105 million Btu of heat a year. By room, both floors together:
    Southwest rooms              9,100 Btu/h  20.2 per ft2
    Southeast rooms             11,200 Btu/h  25.0 per ft2
    Northwest rooms              9,100 Btu/h  20.4 per ft2
    Northeast rooms             11,300 Btu/h  25.1 per ft2
    Ell, near room               2,600 Btu/h  21.8 per ft2
    Ell, far room                6,600 Btu/h  28.2 per ft2

    What the windows and the door lose, in Btu/h:
                            through them  sash drafts   total
    Single pane                   12,000        3,900  15,900
    Storm windows                  9,000        2,100  11,100
    Low-e storm windows            8,300        2,100  10,400

    What could be done next              Btu/h less  saved a year  materials  years to pay
    Basement ceiling, 5.5" mineral wool       4,100          $250     $2,370             9
    Basement ceiling, 7.25" mineral wool      4,400          $270     $3,120            12
    Attic, 7.25" more mineral wool            1,700          $110     $4,340            41
    Attic, 7.25" more wood fiber batts        1,700          $100     $4,340            42
    Attic, 9" more cellulose                  1,700          $100       $790             8
    Attic, 9" more loose wood fiber           1,700          $110     $1,910            18
    Attic floor sealed                        2,600          $160       $300             2
    Storm windows                             4,800          $290     $3,060            10
    Low-e storm windows                       5,500          $330     $3,910            12

The same house had kerosene heaters and electric space heaters until 2020, when three heat pumps and a wood stove
replaced them for $20,000.
[examples/replace_old_heaters.py](https://github.com/nickmgarfield/birches/blob/main/examples/replace_old_heaters.py)
prices every winter since at what energy cost in Maine that winter, and compares the new heaters with keeping the old
ones and with a propane boiler. The new heaters emit about a third of what the kerosene did.

![Greenhouse gases from three sets of heaters, added up from 2020 to 2035](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/replace_emissions.png)

They cost $20,000 more to begin with, and at the prices since they will have earned it back by the winter of 2027-28.
After 2026 the figure lets every price rise 2% a year.

![Money spent on heating with each set of heaters from 2020 to 2035, with the installation](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/replace_cost.png)

In 2020 nobody knew that oil and electricity would both become much dearer. Prices that rose 2% a year from those of
the winter before would have put every choice lower than it turned out, and the kerosene furthest.

![Money spent by 2026 with each set of heaters, as expected in 2020 and as it happened](https://raw.githubusercontent.com/nickmgarfield/birches/main/examples/figures/replace_expected.png)

    A year of heat takes:
    Heat pumps and wood stove  6,375 kWh and 2 cords
    Kerosene heaters           5,301 kWh and 771 gallons of kerosene
    Propane boiler             374 kWh and 1,311 gallons of propane

                                 spent by 2026  expected in 2020   by 2035  tons of CO2 a year
    Heat pumps and wood stove          $32,800           $30,300   $58,400                 3.6
    Kerosene heaters                   $27,700           $22,900   $78,000                10.2
    Propane boiler                     $40,700           $36,200   $84,700                 8.5

    Against the kerosene heaters, the heat pumps and the stove will have paid for themselves by the end of the
    winter of 2027-28.
    By 2035 they will have saved $19,500 and 99 tons of CO2.

The [guide to the library](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) lists every class and
function.

## What is where

| Folder | What it holds |
|---|---|
| `birches/` | Physics of heat pumps, boilers, furnaces, ducts, stoves and houses, their emissions and their outages. [Guide](https://github.com/nickmgarfield/birches/blob/main/birches/README.md) |
| `examples/` | The five programs above, and `make_figures.py`, which draws their figures |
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
