# 24-hour heating planner

Forecasts tomorrow's energy use from weather and recent meter data, then suggests
thermostat settings and a stove window. You make the changes by hand. Heat and energy
are in Btu; only prices use the units on the bill (kWh, gallon, cord).

    python -m heating.plan --date 2025-01-21           # replay a past day
    python -m heating.plan --lat 44.xx --lon -69.xx    # live forecast (Open-Meteo)
    python -m heating.plan --date 2025-01-21 --stove 16-22   # price a specific burn
    python -m heating.plan --date 2025-01-21 --system oil_boiler   # same day, other equipment
    python -m heating.rates                            # delivery rates compared on past usage
    python -m heating.sensitivity                      # house size x insulation: does the stove pay?
    python -m heating.envelope                         # where the heat goes, from the construction of the house
    python -m homescan.server                          # 3D model and heat loss of any US address, in the browser
    python -m heating.stove_history --days 14          # past fires and heat loss, from the meter
    python -m heating.backtest                         # forecast accuracy, about 1 min
    python -m studies.validate_planner         # do the plans hold up in the simulator? about 1 min
    python -m pytest tests

Run from the repo root, after `poetry install` with Python 3.11 or 3.12. OCHRE does not support newer ones. Live mode sends the coordinates you give it to Open-Meteo.

## Example and your own house

The programs read one folder: `house.toml`, `meter*.csv` and `weather*.csv`. Without anything else, that is `example/`,
an invented house in Augusta, Maine. Its weather is real, and its meter readings are simulated
(`studies/create_example.py`).

To use your own house, copy the folder to `my-house/`, which git ignores, and replace what is in it. The programs then use it
automatically. The variable `HOUSE_DIR` selects any other folder.

1. Describe the house and its equipment in `house.toml`. Copy the data sheet of your outdoor unit into `[heat_pumps.ratings]`,
   and check the prices each January and July. `python -m heating.envelope` lists what it had to assume.
2. Export hourly meter data as `meter.csv`, with the columns `timestamp,kwh`. Each time marks the end of the hour, and may
   carry a UTC offset.
3. Save hourly weather as `weather.csv`, with the columns `time` (UTC), `temp` (C), `rhum` (%), `wspd` (km/h) and `cldc`
   (eighths of the sky). These are the names and units of Meteostat.
4. Run `python -m heating.stove_history`, and copy the heat loss of each zone that it finds into `house.toml`.
5. Weigh ten typical splits and set `lb_per_piece`, and measure `moisture`. They set both stove heat and wood cost.
6. Coast test: on a cold, still night above 20 F with no stove, turn the heat off for 3 hours and note the indoor temperature
   at the start and end. The simulated example drops by about 12 F at 30 F outside. A drop of 3 to 6 F would mean that the
   real house stores far more heat. Stop if any room nears 58 F or pipes could be at risk.

## How it works

**Forecast.** Learned from past electricity use and weather. `python -m heating.backtest` measures its error on months that it
was not trained on. The error for the example says little about a real house, because its meter is simulated.

**Equipment: models tested against published measurements.** The planner prices each hour's
heat with the models in `birches/`, which the papers in `docs/` describe. `system` in
`house.toml` selects heat pumps, an oil boiler, a propane furnace (with or without ducts) or
a propane boiler. All of them share the interface in `birches/heater.py`. To add another, write a model with that
interface and a settings class for it in `heating/settings.py`.

**Zones.** `[[building.zones]]` in `house.toml` divides the house into parts with their own thermostats. The stove burns at a
constant rate, whatever the temperature. The heat pumps in its zone shut off until the room cools to the thermostat setting,
while those in other zones keep running.

**House: simulated by OCHRE.** [OCHRE](https://github.com/NREL/OCHRE) is a house simulator from a national laboratory. It
follows the heat through every layer of the walls, floors and ceilings, the sun through the windows, and the attic and
basement. `birches/house.py` builds an OCHRE house from `[building]` in `house.toml`, and any heater or the stove can heat
it. The planner takes two things from the simulation: the heat that each zone needs at the usual temperature, and how the
rooms respond to more or less. It then runs its final settings through the full simulation, and `heating.plan` prints both.
On 29 winter days the two agreed on the cost of holding 68 F within 1%, and always on whether the settings pay. The planner
understates the saving, because it ignores that heat pumps work better in a cooler room. See `docs/house-model.md`.

**Heat loss.** `python -m heating.envelope` computes it from the construction. On six tests of four real houses the simulation
came within 19%, given the air leakage. `python -m heating.stove_history` estimates it from the meter instead. When a fire
shuts off the heat pumps in its zone, the meter drops, so past fires can be found too. For the example, it finds 647 Btu/h per
F where the simulation used 648. A real meter will be harder to read. Where a zone has a value from the meter
(`metered_ua_btu_per_h_per_f`), the simulated zone is scaled to it.

**Least certain:** how fast a house cools, which decides what a night setback saves, and the quality of a heat pump's
installation (`percentile`). Dollar savings are model estimates until checked.

## The code

| File | What it holds |
|---|---|
| `settings.py` | One class for each table of `house.toml`. `Settings` holds them all |
| `house.py` | `House`, which turns weather into a `Day` for the planner and runs plans through the simulator |
| `costs.py` | Tables of what heat costs in each hour |
| `planner.py` | `Planner`, which turns a `Day` of weather into a `Plan`, with or without a `Fire` |
| `forecast.py`, `data.py` | Electricity forecast, and the meter and weather data behind it |
| `plan.py` | The daily printout |

Everything about the equipment itself is in `birches/`, and the studies that tested it are in `studies/`.
