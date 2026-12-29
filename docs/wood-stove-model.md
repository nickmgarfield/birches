# How Much Heat Does a Wood Stove Deliver?

## Bottom line up front (BLUF)

At home, an older airtight wood stove puts about 55% of the energy in its wood into the room, and a modern noncatalytic stove about 70%. Labels promise more, because they come from laboratories.

How hard the stove is run hardly matters. A slow fire loses energy as smoke and a fast fire loses it as hot gas, and the two come out nearly even. The model puts a typical noncatalytic stove of the 1980s at 64 to 70% anywhere from 1.5 to 9 lb of wood an hour. A modern one measured 73 to 79% over a similar range.

What most owners don't know is how much wood they burn. A thermometer on the stove won't tell them. In one stove's certification tests, the top sat between 300 and 500 °F for most of a slow fire and most of a fast one, though the fast fire gave almost four times the heat. Weighing ten pieces of wood tells more.

These numbers come from 73 laboratory tests, the certification report of a modern stove, and nine stoves monitored in homes. Nobody has yet checked the model against metered heat in a home.

## Introduction

Wood is a common way to heat in the Northeast. About one household in 11 in Maine heats mainly with it [1], and about one New England home in six burns at least some [2]. To weigh a stove against a boiler or a heat pump, those households need to know how much of the energy in a cord reaches the room.

Heating cost calculators answer with a single efficiency for each kind of system [3]. For [oil boilers](oil-boiler-model.md) and [heat pumps](installed-heat-pump-model.md) that shortcut goes wrong, because both do much worse under conditions that homes see all the time. There is reason to suspect the same of a stove. It loses energy up the flue as unburned smoke, as water vapor and as hot gas [4, 5], and the balance between them changes with the fire. Damped down for the night, a stove smolders, which the Environmental Protection Agency (EPA) calls neither safe nor efficient [6]. With the air wide open, it sends hot gas up the chimney instead. The wood may also hold more water than the 20% that the EPA advises as a limit [6].

This paper asks whether one efficiency is good enough for a stove after all. Laboratories have measured each of these losses since the 1980s [4, 5], and one study followed stoves through winter weeks in occupied homes [7]. The model described here was fitted to one of the laboratory studies and then checked against the others. It shows that a slow fire loses about as much in smoke as a fast one loses in hot gas, so one efficiency does work for a stove, provided that it was measured in a home.

## Methods

### Model

The model starts with the energy in the wood and takes away the three losses. Dry wood holds 8,510 Btu per lb (the higher heating value; hardwood pellets in one of the studies measured 8,538 [5]), and the share of it that reaches the room is the efficiency, $\eta$:

```math
\eta = 1 - L_{chem} - L_{latent} - L_{flue}
```

The first loss, $L_{chem}$, is smoke: gases and particles that leave unburned. In older and noncatalytic stoves it shrinks as the fire burns faster, so the model uses a constant plus a term that decays exponentially with burn rate. A catalytic stove burns its smoke in a coated honeycomb at a lower temperature. Its smoke loss showed no clear trend, so there it is a constant.

The second, $L_{latent}$, is the heat that leaves in water vapor. Even perfectly dry wood has this loss, because about 6% of it is hydrogen [5], and a pound of it makes 0.54 lb of water as it burns. Damp wood adds more. At 20% moisture, measured as a share of the total weight, the loss is 10%.

The third, $L_{flue}$, is the heat in gas that leaves warmer than the room. It depends on how well the stove and its exposed pipe, acting as a heat exchanger, pass heat from the gas to the room:

```math
L_{flue} = (1 - L_{chem} - L_{latent})\, e^{-UA/C}
```

Here $UA$ is the heat transferred per degree and $C$ is the heat capacity flow of the flue gas. Gas flow rises in a straight line with burn rate, and each type of stove has its own line. The heat transfer, by contrast, depends only on the gas flow, and one curve fits every stove:

```math
UA = 4.41\,\dot{m}^{0.476}
```

In this equation $UA$ is in Btu/h per °F and the flow of dry flue gas, $\dot{m}$, is in lb/h.

To predict efficiency, then, the model needs only the type of stove, the burn rate and the moisture. If the stove has a certification report, its airflow and smoke loss replace the typical ones, and only the heat transfer curve comes from other stoves. Burn rates are in pounds of dry wood, so 3 lb/h is 3.75 lb/h of wood at 20% moisture.

One further calculation was needed to compare surface temperature with heat output. The heat given off by a surface was worked out from radiation, with an emissivity of 0.9, and natural convection.

### Test data

The model was fitted to a 1986 study by Shelton Research for the California Air Resources Board [4]. It covers 50 loads of wood in five stoves: an older airtight stove, two noncatalytic stoves, a catalytic stove, and a fireplace stove burned with its doors open. Four loads were left out of the smoke fit and the error statistics, one because its published losses don't add up to the published efficiency, and three because hydrocarbons weren't measured.

Four other sources check the result. The largest is a study for the US Department of Energy (DOE), in which the same laboratory tested a catalytic and a noncatalytic stove, with 27 usable tests [5]. From its description, the noncatalytic stove looks like one of the models in the first study, so the tests are new but the equipment may not be. The next two sources cover newer stoves. In 2014, Brookhaven National Laboratory burned red oak in a certified noncatalytic stove and recorded flue and surface temperatures in 12 tests, but not efficiency [8]. A 2019 certification report covers a cast iron noncatalytic stove with a 1.82 ft³ firebox, burning beech and maple cordwood [9]. It gives efficiency, airflow and combustion efficiency for three runs, and surface temperatures every minute. The last source, from 1992, is the only one from outside a laboratory, and followed nine stoves in occupied homes [7].

The reference values are themselves uncertain, because neither Shelton study measured heat directly. Both worked out efficiency from the losses, and the first gives its own uncertainty as 3 percentage points, about the size of the model's error.

## Results

### Efficiency at different burn rates

The two losses that change with the fire nearly cancel. At 1.5 lb/h, a noncatalytic stove loses 24% of the energy as smoke and 2% as hot gas (Figure 1), and at 9 lb/h it loses 4 and 23%. As a result, efficiency peaks at 70% between 3 and 4.5 lb/h and stays within 7 points of that from 1.5 to 9 lb/h.

![Losses to smoke and hot flue gas nearly balance](figures/stove_losses.png)

*Figure 1. As a noncatalytic stove burns faster, it loses less energy to smoke and more to hot flue gas. Curves are the model, for wood with 18% moisture.*

Smoldering is still a bad idea, because efficiency is not the only thing at stake. The fine particles in the smoke harm the lungs and heart [10], and the creosote it leaves in the chimney is a fire risk [11].

The type of stove makes a bigger difference than the burn rate (Table 1). At 3 lb/h, the model gives 50% for an open fireplace stove and 78% for a catalytic one. The open stove burns its wood well but pulls in several times more air, which takes the heat with it.

*Table 1. Modeled laboratory efficiency by type of stove, for wood with 18% moisture.*

| Burn rate, dry wood | Older airtight | Noncatalytic | Catalytic | Open fireplace stove |
|---|---|---|---|---|
| 2 lb/h | 62% | 67% | 80% | 51% |
| 3 lb/h | 65% | 70% | 78% | 50% |
| 4 lb/h | 66% | 70% | 77% | 50% |
| 6 lb/h | 66% | 68% | 74% | 49% |

Air and smoke account for most of these differences. For the same flow of gas, all four types passed heat to the room about equally well, and the single $UA$ curve fits them with a scatter of 16%. What set them apart was how completely they burned the wood and how much air they drew.

Moisture matters less to efficiency than its reputation suggests. Going from 20 to 40% lowers the modeled efficiency at 3 lb/h from 69 to 64%. Wet wood is worse than that sounds, however, because it is hard to burn at all. One stove with its air wide open couldn't burn wet oak faster than 4.2 lb/h, well below its rate with seasoned oak [4].

### Accuracy

On the DOE tests, which it had not seen, the model was off by 3.3 percentage points on average, with a median of 3.0 (Table 2). Because one of the stoves in those tests may not be new to the model, a harder check was to predict each noncatalytic stove in the first study from tests of the other. That raised the average error to 5.2 points, because the two drew different amounts of air.

*Table 2. Errors in predicted efficiency, in percentage points.*

| Comparison | Tests | Median error | Mean error | Within 5 points |
|---|---|---|---|---|
| Model, tests used in the fit | 46 | 3.0 | 3.5 | 78% |
| Model, DOE tests | 27 | 3.0 | 3.3 | 78% |
| Average efficiency of the type, DOE tests | 27 | 3.1 | 3.5 | 74% |
| Model, noncatalytic stove left out of the fit | 19 | 4.3 | 5.2 | 63% |

The third row of the table uses no model at all, just the average efficiency of each type of stove in the first study, and it does almost as well. For yearly heating costs, then, one number per type of stove is enough. The model earns its keep on questions that an average can't answer, such as the effect of wet wood or the temperature of the flue.

Flue temperature is one of the things it predicts well. For the 2014 stove, it was off by 17 °F on average over a range of 164 to 437 °F, from burn rate and moisture alone. None of that stove's flue temperatures went into the fit.

### A modern stove and its certification report

A model fitted to stoves of the 1980s could easily fail on a new one, and the 2019 stove shows where it does. That stove beat the older ones, and its efficiency was just as steady (Table 3). It burned more completely, and in a fast fire it sent about 40% less gas up the flue per pound of wood.

*Table 3. Efficiency of the 2019 stove, measured and predicted.*

| Burn rate, dry wood | Measured | Model, from the report's airflow and combustion | Model, from the type of stove |
|---|---|---|---|
| 1.8 lb/h | 79.1% | 80.6% | 66.0% |
| 2.1 lb/h | 76.5% | 80.1% | 67.3% |
| 8.4 lb/h | 73.1% | 69.7% | 64.8% |

Because of those improvements, the typical values for the type come out 8 to 13 points low, 10.2 on average, so they suit only older stoves. With the airflow and combustion efficiency from the stove's own report, however, the model landed within 4 points in every run and averaged 2.8. The heat transfer curve therefore still works on a stove more than 30 years newer than those behind it. The model does drop too far at the high burn rate, perhaps because the stove's blower ran at full speed in that run, which the model ignores.

The practical lesson is that anyone who wants a number for a particular stove should start from the report that its manufacturer publishes.

### Surface temperature as a guide to heat output

Efficiency is only half of what an owner needs. The other half is how much heat the stove is giving, and since that heat has to leave through the surface, a surface thermometer ought to show it. In the 2014 tests it did. Dividing the modeled heat by what each square foot should give off, at the average temperature of the top and sides, yields an area that shouldn't change with the size of the fire. It came to 20 ft², with a scatter of 11%, while the heat varied by a factor of 2.5 (Figure 2).

![Heat output follows surface temperature in one stove](figures/stove_thermometer.png)

*Figure 2. In the 2014 stove, the heat predicted from the wood burned follows the heat expected from the surface temperature. The curve is fitted through one constant, the surface area. Neither quantity is a direct measurement of heat.*

In the 2019 stove it didn't. The same calculation gives 24 to 26 ft² in the two slow runs and 59 ft² in the fast one, so a good deal of heat left by some route the thermometers missed. The blower, the glass door and the hot flue pipe are all candidates, but the report doesn't separate them.

A single thermometer on top, where most owners put it, says even less. The top of the 2019 stove read between 300 and 500 °F for 59% of a fire that gave 49,400 Btu/h, and for 65% of one that gave 12,900 Btu/h (Figure 3). Each new load also cools the top, and in the fast fire it took about half an hour to start warming again. The reading mostly shows how long ago the stove was loaded.

![Slow and fast fires overlap in griddle temperature](figures/stove_griddle.png)

*Figure 3. A slow and a fast fire both spend most of their time between 300 and 500 °F. Curves are measurements from the certification runs, starting when a load is placed on hot coals. The shaded band marks 300 to 500 °F.*

Counting pieces of wood doesn't work either, unless some of them have been weighed. The pieces in the certification tests averaged 4.1 lb. Pieces half that size, added just as often, would give about half the heat.

### From the laboratory to the home

Everything so far describes stoves in a laboratory, and stoves at home do worse. In the monitored homes, four older stoves averaged 54.7% and five certified stoves 66.8% [7]. The model expects 65.3 and 73.0% at the same burn rates, with the certified figure weighted for the two catalytic and three noncatalytic stoves in that group. Homes therefore got 84 and 91% of the modeled efficiency. One reason is that the home averages cover a whole week, including long stretches of dying coals that a laboratory test of a single load mostly misses.

The same correction can be applied to a modern stove. Multiplying the 2019 stove's certified efficiencies by 0.91 gives 67 to 72% at home, lower for a fast fire. That factor comes from five stoves, so the range is rough.

The chimney takes two more bites that efficiency tests don't count. A warm chimney goes on drawing heated air out of the room after the fire dies, and even a cold one draws a little. On three modern stoves in Germany, the first loss cost 9,600 to 19,100 Btu per fire with the air inlet left open and 3,800 to 12,600 Btu with it closed [12]. The second ran as high as 92,000 to 167,000 Btu a month with the inlet open and 41,000 to 65,000 Btu with it closed.

To put those figures in proportion, take a stove that burns 4 to 8 lb of wood an hour for six hours every evening, which delivers 120,000 to 220,000 Btu. At the midpoints, it gives back 8 to 16% of that heat with the inlet open, and 4 to 8% with it closed. Closing the inlet costs nothing, but it has to wait until the coals are out.

The air that the fire itself burns costs less. Outdoor air replaces it, and warming that air by 50 °F takes 2% of the energy in the wood for a noncatalytic stove. For the open fireplace stove, at the faster rates at which it was tested, it takes about 7%.

### Cost of heat

With the losses known, the heat can be priced. Suppose that a cord holds 22 million Btu, which is about 2,600 lb of dry wood, and costs $300. The evening fires above then cost $21 to $23 per million Btu, chimney losses included. Electric heat at 24 cents per kWh costs $70, so a heat pump breaks even at a coefficient of performance of 3.1 to 3.4. [Heat pumps in homes](installed-heat-pump-model.md) fall on both sides of that, even without counting the work of handling the wood.

### Limits of the model

The evidence for modern stoves is the thinnest part. Only five stoves went into the fit, all from the 1980s, and the results for modern stoves rest on one certification report with three runs, made for the manufacturer under repeatable conditions.

A home may also differ from the laboratory in ways that the correction above doesn't capture. The laboratory stoves had about 15 ft of flue, and the heat from the exposed pipe counts as useful, so a stove that vents straight into a chimney will deliver less. The model also averages over a load, and doesn't follow heat from hour to hour or room to room.

## Conclusions

One efficiency per stove is a fair way to compare wood with other heat, as long as it is the efficiency reached at home: about 70% for a modern noncatalytic stove and 55% for an older airtight one. For most owners the amount of wood is the bigger unknown, and a scale takes care of it.

What remains untested is how much of a stove's heat reaches the rooms. A house with heat pumps on a meter could show it, because their output should drop when the stove is lit.

## Code and data

The model is in `birches/stove.py` and the test data are in `data/`. `python -m studies.validate_stove` reproduces the results.

## References

1. US Energy Information Administration. *Maine State Energy Profile: Analysis*. https://www.eia.gov/state/analysis.php?sid=ME
2. US Energy Information Administration. *2020 Residential Energy Consumption Survey*, tables HC1.7 and HC6.7. https://www.eia.gov/consumption/residential/data/2020/
3. Efficiency Maine. *Compare Home Heating Costs*. https://www.efficiencymaine.com/?p=3657
4. Shelton and Gay (1986). *Evaluation of Low-Emission Wood Stoves*. Shelton Research, for the California Air Resources Board. https://www.osti.gov/biblio/5131062
5. Jaasma and Shelton (1988). *Technology for Efficiency Measurement of Woodburning and Other Solid Fuel Appliances: Phase III Report*. DOE/CE/23858-T5. https://www.osti.gov/biblio/6842612
6. Environmental Protection Agency. *Best Wood-Burning Practices*. https://www.epa.gov/burnwise/best-wood-burning-practices
7. Barnett and Bidhouse (1992). *In-Home Demonstration of the Reduction of Woodstove Emissions from the Use of Densified Logs*. OMNI Environmental Services. https://www.osti.gov/biblio/10178450
8. Butcher, Trojanowski and Wei (2014). *Cord Wood Testing in a Non-Catalytic Wood Stove*. BNL-106158-2014-IR. https://www.osti.gov/biblio/1193192
9. OMNI-Test Laboratories (2019). *Certification Test Report, Model: Dauntless FlexBurn*. Report 0061WS104E. https://downloads.hearthnhome.com/communications/EPA%20Test%20Report%20Summaries/Vermont%20Castings/Dauntless_Non-Catalytic_WebsiteReport.pdf
10. Environmental Protection Agency. *Wood Smoke and Your Health*. https://www.epa.gov/burnwise/wood-smoke-and-your-health
11. Environmental Protection Agency. *Burn Wise: Facts & Figures + Health and Safety Tips*. https://www.epa.gov/burnwise/burn-wise-facts-figures-health-and-safety-tips
12. Hartmann, Mack and Volz (2017). *Quantification of energy losses during wood combustion in stoves*. TFZ, Straubing, Germany. https://www.tfz.bayern.de/mam/cms08/en/dateien/vortrag_mack_quantification_of_energy_losses_2017.pdf
