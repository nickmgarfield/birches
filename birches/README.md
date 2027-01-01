# Birches, the library

The main classes are available as `birches.HeatPump`, `birches.OilBoiler` and so on. Each also belongs to a package named
after what it describes, where the details are.

| Package | Main classes and functions | Paper |
|---|---|---|
| `birches.heat_pump` | `HeatPump` as tested in a laboratory, `InstalledHeatPump` as it works in a home | [laboratory](../docs/heat-pump-model.md), [homes](../docs/installed-heat-pump-model.md) |
| `birches.boiler` | `OilBoiler`, `CondensingBoiler` | [oil](../docs/oil-boiler-model.md), [condensing](../docs/duct-propane-model.md) |
| `birches.furnace` | `Furnace`, `DuctSystem` | [ducts and propane](../docs/duct-propane-model.md) |
| `birches.stove` | `WoodStove` as tested in a laboratory, `InstalledWoodStove` as it works in a home | [wood stoves](../docs/wood-stove-model.md) |
| `birches.electric_heater` | `ElectricHeater` | |
| `birches.house` | `Building` and its parts, `HouseSimulation`, `compute_zone_loss` | [the house](../docs/house-model.md) |
| `birches.emissions` | `compute_emissions`, `WoodCarbon` | [greenhouse gases](../docs/emissions-model.md) |
| `birches.resilience` | `HeaterOnBackup`, `compute_holding_temp`, `compute_supply_hours`, `compute_hours_above` | |
| `birches.heater` | `Heater`, the methods that all equipment shares, and `HeaterGroup` | |
| `birches.fuel` | `OIL`, `KEROSENE`, `PROPANE`, `NATURAL_GAS`, `WOOD`, `compute_flue_loss` | [ducts and propane](../docs/duct-propane-model.md) |
| `birches.common` | Units, checks of input, TOML files and parallel runs | |

## Inside the packages

| Module | What it holds |
|---|---|
| `heat_pump.laboratory` | Output and electricity use at any temperature and load, and calibration to a data sheet |
| `heat_pump.installed` | Corrections measured in homes |
| `heat_pump.cycle` | The refrigeration cycle: evaporator, compressor and condenser |
| `heat_pump.refrigerant` | Properties of R-410A |
| `boiler.base` | What all boilers share: idle losses, hot water, baseboards and electricity |
| `boiler.oil`, `boiler.condensing` | The efficiency of each kind |
| `furnace.furnace`, `furnace.ducts` | The furnace, and the heat that its ducts lose |
| `house.building` | Walls, windows, attic and foundation of a house, known or not, and typical values for what is not. `WallSection` is a part of the walls that was built or renovated differently |
| `house.insulation` | Kinds of insulation, wood fiber among them, and the R-value of a thickness of each |
| `house.drafts` | Air that leaks through the sashes of old single-pane windows, and how much of it storm windows stop |
| `house.weather` | The weather around the house |
| `house.geometry` | Areas of its walls, windows, roof and foundation |
| `house.simulation` | The house and its heaters hour by hour |
| `house.zone_simulation` | One zone of it, in OCHRE |
| `house.heat_loss` | The steady heat loss by part |
| `house.ochre_model`, `house.ochre_loader` | The connection to OCHRE, which does the simulation |

`Building` and `compute_surface_areas` work everywhere. The rest of `birches.house` needs the extra `house`.

## All heaters work alike

`compute_max_heat` says how much heat a heater can give, `run_at_load` says what it uses to meet a load, and
`compute_running_power` says what it draws from the outlet while it runs. A comparison is therefore a loop, as in [examples/compare_heaters.py](../examples/compare_heaters.py):

```python
import birches

heaters = [birches.HeatPump(24_000), birches.OilBoiler(100_000), birches.Furnace(60_000, rated_efficiency=0.95)]
for heater in heaters:
    result = heater.run_at_load(12_000, outdoor_temp_f=17)
    print(heater.energy_source.value, float(result.energy_btu_per_h), float(result.efficiency))
```

`efficiency` is the heat over the electricity and fuel together. Two more ratios are those of ratings: `fuel_efficiency`
leaves out the electricity, and `cop` belongs to equipment that burns nothing. Each is NaN where it does not apply.

Equipment is named for its kind, and what it burns is an argument. The measurements behind the models do not cover every
combination:

| Class | Fuels | Measured on |
|---|---|---|
| `OilBoiler` | oil | oil boilers |
| `CondensingBoiler` | `PROPANE`, `NATURAL_GAS` | a boiler that burned natural gas |
| `Furnace` | any, since the label states the efficiency | furnaces that burned natural gas |

There is no model of an ordinary gas boiler, which does not condense.

A wood stove follows its fire instead of a load, so it has `run_at_burn_rate`.

## Through a power outage

`run_at_load` reports electricity as a meter counts it, averaged over the times when the heater runs and rests. A
generator or a battery has to give what the heater draws while it runs, which is `compute_running_power`. A burner with
one firing rate draws the same at any load, so it runs fully or not at all, while a heat pump slows down to what the supply
gives.

`HeaterOnBackup(heater, max_power_kw)` is a heater on such a supply, and a heater itself: it can be compared, grouped
and given to `HouseSimulation` like any other.

```python
import numpy as np

import birches

heat_pump = birches.HeaterOnBackup(birches.HeatPump(41_000), max_power_kw=2.0)
hours = heat_pump.run_at_load(np.full(48, 20_000), outdoor_temp_f=np.linspace(20, 0, 48))
print(float(hours.heat_btu_per_h[-1]), birches.compute_supply_hours(hours.power_kw, energy_kwh=40))
```

| Function | Answers | Rests on |
|---|---|---|
| `compute_holding_temp` | Where does the house settle in a long outage? | The equipment and the heat loss, which were tested |
| `compute_supply_hours` | How long does the battery last? | The electricity of the equipment, which was tested |
| `compute_hours_above` | How long until the rooms of a simulated house reach a temperature? | The heat stored in the house, which no measurement has confirmed. The simulated house cools fast, so the hours are a low estimate |

A wood stove needs no electricity, so its heat is a gain to `compute_holding_temp` and `stove_btu_per_h` to
`HouseSimulation.run_hours`. The surge of starting motors is not modeled. A supply that covers the running draw may
still fail to start a compressor or a burner motor.
