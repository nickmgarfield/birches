# Heating Plans Tested in a National Laboratory's House Simulator

## Bottom line up front (BLUF)

A fast planner can find cheaper ways to run the heat on a winter day, and the savings hold up in a detailed simulation of the house. On 29 winter days of an example house, the planner and the full simulator agreed on the cost of holding 68 °F within 1%. They agreed every day on whether the best thermostat settings save money, and on 27 days about whether an evening fire does.

The simulator is OCHRE, from the National Renewable Energy Laboratory, joined to separate models of heat pumps, boilers, furnaces and a wood stove. It predicted the measured heat loss of four real houses with a mean error of 12%, and the air leakage of ten homes with a mean error of 22%.

One number still needs checking. The simulated house cools by 11 °F in the first hour without heat when it is 10 °F outdoors, which is fast. What a night setback saves depends on that rate, and no indoor temperature measurements were available to confirm it.

## Introduction

What heating costs on a given day depends on the house as much as on the equipment. The rate of heat loss sets how hard the equipment works. The heat stored in walls and furniture sets how long a room stays warm after the heating stops, and with it the value of a lower thermostat setting or an evening fire. In one simulation study, heavy buildings saved less from a night setback than light ones, though field tests of four buildings varied too much to confirm it [1].

Whether a setback pays at all is less clear with a heat pump. Two simulation studies from the 1970s, both covering Minneapolis, disagreed. One found that lowering a 68 °F setting to 60 °F at night saved energy [2], while the other found that night setbacks of 5 °F or more can raise the electricity used [3]. For variable-speed heat pumps the question is still open [4], so the answer has to be worked out for the house and the equipment at hand.

Working that out takes a description of how the house holds heat. Homeowners can't easily measure this, but a simulator can derive it from the construction. The one used here is OCHRE, which was built for homes [5]. Its authors compared it with EnergyPlus, the standard program for buildings, and for one house the electricity for heating differed by 8.7% and the total by 0.4% [5]. They left tests against laboratory and field data as future work.

This paper adds two tests. The first compares OCHRE with measured houses, and the second asks whether a fast planner based on it picks heating schedules that still save money in the full simulation.

## Methods

### The simulated house

OCHRE treats each wall, floor and ceiling as a chain of layers that conduct and store heat. It also traces the sun through each window, exchanges radiation among the inner surfaces, and models the attic and the space below the floor separately [5]. Here, each heating zone is its own OCHRE model, built from its size, insulation, windows, foundation and air leakage. Zones exchange no heat with one another.

Not all of those inputs come straight from OCHRE, because it offers insulation only in fixed steps, such as R-7, R-15 and R-19 in a wall, and nothing better than R-19. To represent the walls in between and beyond, their layers are computed. Heat passes side by side through studs and the insulation between them, and foam over the studs adds its full resistance. The share of the wall that is framing (22%) and the resistance of an empty cavity (R-1.2) were set to match OCHRE's five walls, which they do within 3%. Ceilings, floors and foundations are interpolated between OCHRE's assemblies, and the trend is extended beyond the best of them. Windows can have any U-value.

Two more inputs are often unknown and have to be estimated. Without a blower door test, air leakage comes from the age and size of the house, by a regression over 134,000 homes [6]. Sunlight is estimated from cloud cover, because weather stations rarely report it.

Measurements take precedence over all of this. When a meter shows how much heat a zone really loses, the simulated zone is scaled to match, so a zone that loses 10% more heat also stores 10% more.

### Equipment

The heating equipment is simulated outside OCHRE and joined to it hour by hour. OCHRE first works out the heat that would hold every thermostat at its setting. The equipment models then deliver as much of it as they can and report the electricity or fuel used, and if a heater is too small, the room cools. Capacity and efficiency follow the temperature of the rooms, which matters for a [heat pump](heat-pump-model.md).

Some houses have more than one source of heat. A boiler that serves several zones shares its output among them, and a second heater in a zone supplies what the first cannot. A wood stove is different, because it ignores the thermostats and heats only its own zone. Half of its heat is assumed to radiate to walls and furniture, and half to go into the air.

### Planning

To find the cheapest way to run the heat, a planner has to try hundreds of schedules for each day, far more than a simulator can run quickly. Fortunately a simulated house is nearly linear, which means that twice the heat gives about twice the warming. Two results from OCHRE are therefore enough for each day. One is the heat that holds each zone at the usual temperature, and the other is the warming that follows from one hour of extra heat. The temperature for any other schedule is then

$$T_n = T_n^{\text{held}} + \sum_{k \le n} G_{n-k}\,(Q_k - Q_k^{\text{held}}) + \sum_{k \le n} S_{n-k}\,F_k$$

where $Q$ is heat from the equipment, $F$ is heat from the stove, and $G$ and $S$ are the responses of the room to each. A linear program finds the cheapest $Q$ that keeps the temperature within comfort limits.

A planner that looks at one day at a time could make a schedule seem cheap by leaving the walls cold for the next day. To prevent that, heat missing at the end of the day is charged at the day's average price, and any surplus is credited.

### Tests

The first test compared OCHRE with measured houses. For heat loss, there are six measurements: a wood-frame house near Washington, DC, in three stages of improvement [7], and three manufactured houses in Alabama [8]. Air leakage had been measured in both studies, so only conduction is being tested. A mobile home from a third study was left out, because OCHRE has no assemblies like its thin walls. Air leakage was compared separately, in ten homes with both a blower door test and a tracer gas measurement [9].

The second test ran the planner's schedules through the full simulation. The house is invented: two stories of 28 by 32 ft with a wood stove and two heat pumps, and a one-story addition with a third heat pump. The test took every fifth day of the winter of 2024–25 in Augusta, Maine. Days when the heat pumps couldn't hold 68 °F were dropped, because the schedules would then differ in comfort. On each of the other 29, the planned thermostat settings ran through the full simulation, followed by a day at 68 °F that repays or uses the heat left in the walls. The saving is the difference from two days at 68 °F.

## Results

### Measured houses

OCHRE's errors in heat loss ran from −19 to 17%, with a mean of 12% (Figure 1). They follow a pattern. OCHRE came out low for all three manufactured houses, and high for the improved stages of the wood-frame house. In the wood-frame house, a furnace warmed the basement, which the simulation leaves out.

![Predicted and measured heat loss of whole houses](figures/whole_houses.png)

*Figure 1. OCHRE predicts the heat loss of four houses within 19%, given their air leakage. The line marks perfect agreement.*

Air leakage was harder to predict, with a mean error of 22%, but there was almost no bias on average (Figure 2). The worst misses were a house in a very windy place, 61% too low, and one that came out 71% too high.

![Predicted and measured air exchange](figures/house_air_leakage.png)

*Figure 2. A blower door test and the weather predict natural air exchange within about 22% on average.*

### Plans in the simulator

The planner and the simulator agree closely on the cost of an ordinary day. Holding 68 °F cost $10.23 a day according to the planner and $10.22 in the simulator. On what a change would save, they differ more (Figure 3). The planner expected the best thermostat settings to save $0.65 a day, and the simulator found $1.05. An evening fire from 4 to 10 p.m. cost $2.06 a day more than it saved in the plan, and $1.73 more in the simulator.

![Savings expected by the planner and found in the simulator](figures/plan_check.png)

*Figure 3. The savings in the full simulation match or exceed the planner's. Each point is one winter day, and negative values are losses.*

In both cases the planner is too gloomy. One reason is that a heat pump works more efficiently in a cooler room, while the planner prices all heat as if the rooms stayed at 68 °F. This error didn't change the advice on thermostat settings on any day. For the fire, it did on two cold days, near 10 °F, when the planner expected to lose 2 and 12 cents and the simulator found a gain.

### How fast the house cools

The savings from a setback depend on how quickly the house cools, and the simulated one cools fast. When the heating stops at 30 °F outdoors, the main house cools by 7 °F in the first hour and by 14 °F in four (Figure 4). At 10 °F outdoors, it cools by 11 and 23 °F.

![Response of the main house to a stop in heating and to a fire](figures/house_response.png)

*Figure 4. The simulated house cools quickly at first, then slowly as the walls give up their heat.*

## Conclusions

With an error in heat loss of about 12% when the air leakage is known, OCHRE is accurate enough to compare heating equipment and improvements. The fast planner is accurate enough to go with it, since it finds schedules whose savings survive the full simulation.

Their agreement doesn't show that either one matches a real house, however, because the planner and the simulator share the same walls and furniture. The cooling rate is the least certain part. A house that stores more heat than the simulated one would probably save less from a night setback [1]. An owner can check this by turning off the heating for three hours on a cold night and reading an indoor thermometer.

## Code and data

The house model is in `birches/house/`, the link to the planner in `heating/house.py`, and the comparisons in `studies/validate_house.py` and `studies/validate_planner.py`.

## References

1. Burch, D., Jacobsen, T., Johns, W., Walton, G., and Reeve, C. (1984). *Effect of thermal mass on night temperature setback savings*. ASHRAE Transactions 90(2A), 184–206. https://firedoc.nist.gov/article/2HcyXYQBWEcjUZEYn6hs
2. Ellison, R. (1977). *Effects of reduced indoor temperature and night setback on energy consumption of residential heat pumps*. ASHRAE Journal 19(2). https://www.osti.gov/biblio/7116632
3. Bullock, C. (1978). *Energy savings through thermostat setback with residential heat pumps*. ASHRAE Journal. https://www.osti.gov/biblio/6265622
4. Marsik, T. et al. (2023). *Empirical study of the effect of thermal loading on the heating efficiency of variable-speed air source heat pumps*. Sustainability 15(3), 1880. https://doi.org/10.3390/su15031880
5. Blonsky, M. et al. (2021). *OCHRE: The object-oriented, controllable, high-resolution residential energy model for dynamic integration studies*. Applied Energy. https://doi.org/10.1016/j.apenergy.2021.116732
6. Chan, W. et al. (2012). *Analysis of air leakage measurements from residential diagnostics database*. Lawrence Berkeley National Laboratory. https://doi.org/10.2172/1163524
7. Burch, D., and Hunt, C. (1978). *Retrofitting an existing wood-frame residence for energy conservation*. National Bureau of Standards. https://nvlpubs.nist.gov/nistpubs/Legacy/BSS/nbsbuildingscience105.pdf
8. Levy, E. et al. (2016). *Field evaluation of advances in energy-efficiency practices for manufactured homes*. ARIES Collaborative. https://docs.nlr.gov/docs/fy16osti/65436.pdf
9. Francisco, P., and Palmiter, L. (1996). *Modeled and measured infiltration in ten single-family homes*. Ecotope, ACEEE Summer Study on Energy Efficiency in Buildings. https://www.aceee.org/files/proceedings/1996/data/papers/SS96_Panel1_Paper11.pdf
