# Heating Plans Tested in a National Laboratory's House Simulator

## Bottom line up front (BLUF)

The house model combines OCHRE, a residential simulator from the National Renewable Energy Laboratory, with separate models of heat pumps, boilers, furnaces and a wood stove. OCHRE predicted the measured heat loss of four real houses with a mean error of 12%, and the air leakage of ten homes with a mean error of 22%.

A planner needs hundreds of candidate schedules for each day, far more than a simulator can run quickly. The planner therefore works with a linear summary of the simulated house, and the full simulation checks the result. On 29 winter days of an example house, the two agreed on the cost of holding 68 °F within 1%. On every day they agreed on whether the best thermostat settings save money, and on 27 days they agreed about an evening fire.

The simulated house cools fast, by 11 °F in the first hour without heat when it is 10 °F outdoors. The saving from a night setback depends on this rate, and no indoor temperature measurements were available to confirm it.

## Introduction

The cheapest way to heat a house on a given day depends on the house as much as on the equipment. The rate of heat loss sets how hard the equipment works. The heat stored in walls and furniture sets how long a room stays warm after the heating stops, and so what a lower thermostat setting or an evening fire is worth.

A homeowner cannot measure most of these properties. Simulators can compute them from the construction, and OCHRE was built for homes [1]. Its authors compared it with EnergyPlus, the standard program for buildings. For one house, the electricity for heating differed by 8.7% and the total by 0.4% [1]. They listed tests against laboratory and field data as future work.

This paper tests how well OCHRE predicts measured houses, and whether a fast planner based on it chooses schedules that work in the full simulation.

## Methods

### The simulated house

OCHRE represents each wall, floor and ceiling as a chain of layers that conduct and store heat. It traces the sun through each window, exchanges radiation among the inner surfaces, and models the attic and the space below the floor separately. Each zone of a house is one such model, built from its size, insulation, windows, foundation and air leakage. Zones exchange no heat with one another.

OCHRE offers insulation in fixed steps, such as R-7, R-15 and R-19 in a wall, and has no assembly for a wall better than R-19. The layers of each wall are therefore computed. Studs and the insulation between them conduct heat side by side, and foam over the studs adds its full resistance. The share of the wall that is framing (22%) and the resistance of an empty cavity (R-1.2) were set so that the result matches OCHRE's five walls, which it does within 3%. Ceilings, floors and foundations are interpolated between OCHRE's assemblies, and the trend is extended beyond the best of them. Windows can have any U-value. Without a blower door test, air leakage comes from the age and size of the house, by a regression over 134,000 homes [2]. Weather stations rarely report sunlight, so it is estimated from cloud cover.

If the meter gives the heat loss of a zone, the simulated zone is scaled to match. A zone that loses 10% more heat also stores 10% more.

### Equipment

Each hour, OCHRE computes the heat that would hold every thermostat at its setting. The equipment models then deliver as much of it as they can, and report the electricity or fuel used. If a heater is too small, the room cools. Capacity and efficiency follow the temperature of the rooms, which matters for a heat pump. A boiler that serves several zones shares its output among them, and a second heater in a zone supplies what the first cannot. The stove ignores the thermostats and heats only its own zone. It is assumed to radiate half of its heat to walls and furniture and to give the other half to the air.

### Planning

A simulated house is nearly linear: twice the heat produces about twice the warming. The planner needs only two results from OCHRE for each day. The first is the heat that holds each zone at the usual temperature. The second is the warming that follows from one hour of extra heat. The temperature for any other schedule is then

$$T_n = T_n^{\text{held}} + \sum_{k \le n} G_{n-k}\,(Q_k - Q_k^{\text{held}}) + \sum_{k \le n} S_{n-k}\,F_k$$

where $Q$ is heat from the equipment, $F$ is heat from the stove, and $G$ and $S$ are the responses of the room to each. A linear program finds the cheapest $Q$ that keeps the temperature within comfort limits.

A schedule could appear to save money by leaving the walls cold for the next day. The planner therefore charges the heat missing at the end of the day at the day's average price, and credits any surplus.

### Tests

OCHRE was compared with six measurements of heat loss: a wood-frame house near Washington, DC, in three stages of improvement [3], and three manufactured houses in Alabama [4]. Air leakage had been measured in both studies, so the comparison covers only conduction. A mobile home from a third study was left out, because OCHRE has no assemblies like its thin walls. The comparison of air leakage covers ten homes with both a blower door test and a tracer gas measurement [5].

The planner was tested on an invented house: two stories of 28 by 32 ft with a wood stove and two heat pumps, and a one-story addition with a third heat pump. The test covers every fifth day of the winter of 2024–25 in Augusta, Maine. Days on which the heat pumps could not hold 68 °F were left out, because the schedules would then differ in comfort. For each of the other 29, the planned thermostat settings ran through the full simulation, followed by a day at 68 °F that repays or uses the heat left in the walls. The saving is the difference from two days at 68 °F.

## Results

### Measured houses

The mean error over the six measurements was 12%, and the errors ranged from −19 to 17% (Figure 1). OCHRE underestimated all three manufactured houses. It overestimated the improved stages of the wood-frame house, where a furnace warmed the basement, which the simulation leaves out.

![Predicted and measured heat loss of whole houses](figures/whole_houses.png)

*Figure 1. OCHRE predicts the heat loss of four houses within 19%, given their air leakage. The line marks perfect agreement.*

For air leakage, the mean error was 22%, with almost no bias on average (Figure 2). The largest misses were a house in a very windy place, underestimated by 61%, and one overestimated by 71%.

![Predicted and measured air exchange](figures/house_air_leakage.png)

*Figure 2. A blower door test and the weather predict natural air exchange within about 22% on average.*

### Plans in the simulator

The planner expected holding 68 °F to cost $10.23 per day, and the simulator $10.22. For the best thermostat settings, it expected a saving of $0.65 per day, and the simulator found $1.05 (Figure 3). An evening fire from 4 to 10 p.m. cost $2.06 per day more than it saved according to the planner, and $1.73 more according to the simulator. The planner is thus pessimistic about both. One reason is that a heat pump works more efficiently in a cooler room, whereas the planner prices all heat as if the rooms stayed at 68 °F. The two agreed on every day whether the settings pay. They disagreed about the fire on two cold days, near 10 °F, when the planner expected it to lose 2 and 12 cents and the simulator found a gain.

![Savings expected by the planner and found in the simulator](figures/plan_check.png)

*Figure 3. The savings in the full simulation match or exceed the planner's. Each point is one winter day, and negative values are losses.*

### How fast the house cools

The room air follows the heating closely (Figure 4). When the heating stops at 30 °F outdoors, the main house cools by 7 °F in the first hour and by 14 °F in four. At 10 °F outdoors, it cools by 11 and 23 °F.

![Response of the main house to a stop in heating and to a fire](figures/house_response.png)

*Figure 4. The simulated house cools quickly at first, then slowly as the walls give up their heat.*

## Conclusions

OCHRE is accurate enough to compare heating equipment and improvements, with an error in heat loss of about 12% when the air leakage is known. A planner that summarizes it linearly finds schedules whose savings survive the full simulation.

The agreement between planner and simulator does not show that either matches a real house, because both share the same walls and furniture. The rate of cooling is the least certain part. It is untested, and a house that stores more heat would save less from a night setback. Turning off the heating for three hours on a cold night and reading an indoor thermometer would test it for that house.

## Code and data

The house model is in `birches/house.py`, the link to the planner in `heating/house.py`, and the comparisons in `studies/validate_house.py` and `studies/validate_planner.py`.

## References

1. Blonsky, M., and others (2021). *OCHRE: The object-oriented, controllable, high-resolution residential energy model for dynamic integration studies*. Applied Energy. https://doi.org/10.1016/j.apenergy.2021.116732
2. Chan, W., and others (2012). *Analysis of air leakage measurements from residential diagnostics database*. Lawrence Berkeley National Laboratory. https://doi.org/10.2172/1163524
3. Burch, D., and Hunt, C. (1978). *Retrofitting an existing wood-frame residence for energy conservation*. National Bureau of Standards. https://nvlpubs.nist.gov/nistpubs/Legacy/BSS/nbsbuildingscience105.pdf
4. Levy, E., and others (2016). *Field evaluation of advances in energy-efficiency practices for manufactured homes*. ARIES Collaborative. https://docs.nlr.gov/docs/fy16osti/65436.pdf
5. Francisco, P., and Palmiter, L. (1996). *Modeled and measured infiltration in ten single-family homes*. Ecotope, ACEEE Summer Study on Energy Efficiency in Buildings. https://www.aceee.org/files/proceedings/1996/data/papers/SS96_Panel1_Paper11.pdf
