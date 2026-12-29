# Testing a National Laboratory's House Simulator Against Real Houses

## Bottom line up front (BLUF)

OCHRE, a house simulator from the National Renewable Energy Laboratory, predicted the measured heat loss of four real houses with a mean error of 12%, given their air leakage. It predicted the air leakage of ten homes with a mean error of 22%. That is accurate enough to compare heating equipment and improvements to a house.

One number still needs checking. The simulated house cools by 11 °F in the first hour without heat when it is 10 °F outdoors, which is fast. What a night setback saves depends on that rate, and no indoor temperature measurements were available to confirm it.

## Introduction

What heating costs on a given day depends on the house as much as on the equipment. The rate of heat loss sets how hard the equipment works. The heat stored in walls and furniture sets how long a room stays warm after the heating stops, and with it the value of a lower thermostat setting or an evening fire. In one simulation study, heavy buildings saved less from a night setback than light ones, though field tests of four buildings varied too much to confirm it [1].

Homeowners can't easily measure how their house loses and stores heat, but a simulator can derive both from the construction. The one used here is OCHRE, which was built for homes [2]. Its authors compared it with EnergyPlus, the standard program for buildings, and for one house the electricity for heating differed by 8.7% and the total by 0.4% [2]. They left tests against laboratory and field data as future work.

This paper adds such a test. It compares OCHRE with the measured heat loss and air leakage of real houses, and then looks at the one result that no measurement was available to check, which is how fast a house cools when the heating stops.

## Methods

### The simulated house

OCHRE treats each wall, floor and ceiling as a chain of layers that conduct and store heat. It also traces the sun through each window, exchanges radiation among the inner surfaces, and models the attic and the space below the floor separately [2]. Here, each heating zone is its own OCHRE model, built from its size, insulation, windows, foundation and air leakage. Zones exchange no heat with one another.

Not all of those inputs come straight from OCHRE, because it offers insulation only in fixed steps, such as R-7, R-15 and R-19 in a wall, and nothing better than R-19. To represent the walls in between and beyond, their layers are computed. Heat passes side by side through studs and the insulation between them, and foam over the studs adds its full resistance. The share of the wall that is framing (22%) and the resistance of an empty cavity (R-1.2) were set to match OCHRE's five walls, which they do within 3%. Ceilings, floors and foundations are interpolated between OCHRE's assemblies, and the trend is extended beyond the best of them. Windows can have any U-value.

Two more inputs are often unknown and have to be estimated. Without a blower door test, air leakage comes from the age and size of the house, by a regression over 134,000 homes [3]. Sunlight is estimated from cloud cover, because weather stations rarely report it.

Measurements take precedence over all of this. When a meter shows how much heat a zone really loses, the simulated zone is scaled to match, so a zone that loses 10% more heat also stores 10% more.

### Equipment

The heating equipment is simulated outside OCHRE and joined to it hour by hour. OCHRE first works out the heat that would hold every thermostat at its setting. The equipment models then deliver as much of it as they can and report the electricity or fuel used, and if a heater is too small, the room cools. Capacity and efficiency follow the temperature of the rooms, which matters for a [heat pump](heat-pump-model.md).

Some houses have more than one source of heat. A boiler that serves several zones shares its output among them, and a second heater in a zone supplies what the first cannot. A wood stove is different, because it ignores the thermostats and heats only its own zone. Half of its heat is assumed to radiate to walls and furniture, and half to go into the air.

### Tests

Heat loss was compared for six measurements: a wood-frame house near Washington, DC, in three stages of improvement [4], and three manufactured houses in Alabama [5]. Air leakage had been measured in both studies, so only conduction is being tested. A mobile home from a third study was left out, because OCHRE has no assemblies like its thin walls. Air leakage was compared separately, in ten homes with both a blower door test and a tracer gas measurement [6].

The cooling rate was simulated for an invented house: two stories of 28 by 32 ft, built in 1930 over an unheated basement, with R-11 insulation in the walls and R-30 in the attic. It is held at 68 °F in steady weather without sun until its walls have settled, and then the heating stops. In a separate run at 30 °F outdoors, the heating stays on and a wood stove burns 8 lb of wood an hour for six hours.

## Results

### Measured houses

OCHRE's errors in heat loss ran from −19 to 17%, with a mean of 12% (Figure 1). OCHRE came out low for all three manufactured houses, and high for the improved stages of the wood-frame house. In the wood-frame house, a furnace warmed the basement, which the simulation leaves out.

![Predicted and measured heat loss of whole houses](figures/whole_houses.png)

*Figure 1. OCHRE predicts the heat loss of four houses within 19%, given their air leakage. The line marks perfect agreement.*

Air leakage was harder to predict, with a mean error of 22%, but there was almost no bias on average (Figure 2). The worst misses were a house in a very windy place, 61% too low, and one that came out 71% too high.

![Predicted and measured air exchange](figures/house_air_leakage.png)

*Figure 2. A blower door test and the weather predict natural air exchange within about 22% on average.*

### How fast the house cools

The savings from a setback depend on how quickly the house cools, and the simulated one cools fast. When the heating stops at 30 °F outdoors, the house cools by 7 °F in the first hour and by 14 °F in four (Figure 3). At 10 °F outdoors, it cools by 11 and 23 °F. The six-hour fire warms the rooms by 9 °F, and most of that is gone an hour after the fire goes out.

![Response of the house to a stop in heating and to a fire](figures/house_response.png)

*Figure 3. The simulated house cools quickly at first, then slowly as the walls give up their heat.*

## Conclusions

With an error in heat loss of about 12% when the air leakage is known, OCHRE is accurate enough to compare heating equipment and improvements. Its air leakage is less certain, with errors of up to 71% in single homes.

The cooling rate is the least certain part. A house that stores more heat than the simulated one would probably save less from a night setback [1]. An owner can check this by turning off the heating for three hours on a cold night and reading an indoor thermometer.

## Code and data

The house model is in `birches/house/`, and `python -m studies.validate_house` reproduces the comparisons. The measurements are in `data/envelope_houses.csv` and `envelope_infiltration.csv`.

## References

1. Burch, D., Jacobsen, T., Johns, W., Walton, G., and Reeve, C. (1984). *Effect of thermal mass on night temperature setback savings*. ASHRAE Transactions 90(2A), 184–206. https://firedoc.nist.gov/article/2HcyXYQBWEcjUZEYn6hs
2. Blonsky, M. et al. (2021). *OCHRE: The object-oriented, controllable, high-resolution residential energy model for dynamic integration studies*. Applied Energy. https://doi.org/10.1016/j.apenergy.2021.116732
3. Chan, W. et al. (2012). *Analysis of air leakage measurements from residential diagnostics database*. Lawrence Berkeley National Laboratory. https://doi.org/10.2172/1163524
4. Burch, D., and Hunt, C. (1978). *Retrofitting an existing wood-frame residence for energy conservation*. National Bureau of Standards. https://nvlpubs.nist.gov/nistpubs/Legacy/BSS/nbsbuildingscience105.pdf
5. Levy, E. et al. (2016). *Field evaluation of advances in energy-efficiency practices for manufactured homes*. ARIES Collaborative. https://docs.nlr.gov/docs/fy16osti/65436.pdf
6. Francisco, P., and Palmiter, L. (1996). *Modeled and measured infiltration in ten single-family homes*. Ecotope, ACEEE Summer Study on Energy Efficiency in Buildings. https://www.aceee.org/files/proceedings/1996/data/papers/SS96_Panel1_Paper11.pdf
