# Heat Losses of Ducts and the Efficiency of Propane Heating

## Bottom line up front (BLUF)

The efficiency on a furnace label leaves out the heat that the ducts lose. In a house of 1,600 ft² at 25 °F, a 95% propane furnace with bare, unsealed ducts in an unheated basement turns only about 74% of the energy in its fuel into heat for the rooms. A room heater with the same rating and no ducts manages about 94%. Sealing the ducts and adding R-8 insulation wins back about half of the difference.

A condensing propane boiler has a different weakness. It exceeds 90% only when water returns from the house below about 120 °F, and baseboards designed for 180 °F water rarely allow that in cold weather.

These figures come from two models, which were compared with measurements in homes and laboratories. For 22 homes measured in winter, the duct model predicted that 75% of the furnace's heat would go toward heating the average house, and the measured value was 71%. For 17 individual homes, the heat coming out of the registers was off by 7.1 percentage points on average. That is good enough to compare types of systems. Before paying for work on a particular set of ducts, get a leakage test.

## Introduction

The efficiency on a furnace label is measured on the furnace alone [1]. In a house where ducts carry the heat, some of it leaks out through cracks and seams or passes through the duct walls before it reaches a room. The loss is not small: typical ducts in attics or crawlspaces lose 25 to 40% of the heating or cooling put into them [2]. Furnaces and central heat pumps both pay for this, while ductless heat pumps, room heaters and stoves don't, so a comparison that leaves out the ducts favors the systems that use them.

Not all of the lost heat is wasted, however. Heat that escapes in a basement warms the basement, and the rooms above then lose less through the floor [2]. For this reason engineers keep two numbers apart [3]. *Delivery efficiency* is the heat that comes out of the registers, divided by the heat put into the ducts. *Distribution efficiency* also counts the lost heat that finds its way back to the rooms or spares them a loss. If a furnace puts 100 Btu into the ducts, 60 come out of the registers and 15 of the missing 40 are recovered, the delivery efficiency is 60% and the distribution efficiency is 75%.

Of the two, distribution efficiency sets the fuel bill. It can be measured by letting portable electric heaters, which have no ducts, take over from the furnace and hold the same indoor temperature. The heat that they need, divided by the heat that the furnace needed, is the distribution efficiency [4, 5].

Duct losses come on top of whatever the furnace or boiler itself loses up the flue, and for propane that second loss takes some working out. The tests used here were made with natural gas [6, 7], whose flue gas holds more water vapor for the same energy. The difference matters most for condensing boilers, which owe their high efficiency to the heat they recover by condensing that vapor. If the water that returns from the house is too warm, little of it condenses, and they do no better than ordinary boilers [8].

This paper combines a model of the ducts with a model of the propane equipment to find how much of the energy in a gallon ends up heating the rooms. All efficiencies use the higher heating value, which counts the heat in the water vapor of the flue gas, as US ratings do [1].

## Methods

### Ducts

The model follows air from the rooms, through the return ducts to the furnace, and through the supply ducts to the registers. Along the way it loses heat in two ways. The first is leakage, which draws cold air into the return ducts and lets warm air out of the supply ducts. The second is conduction through the duct walls, which cools the air according to

$$\frac{T_{out} - T_{space}}{T_{in} - T_{space}} = \exp\left(-\frac{UA}{\dot m c_p}\right)$$

where $T_{space}$ is the temperature around the duct, $UA$ is the thermal conductance of the duct wall, and $\dot m c_p$ is the heat capacity flow of the air. Proposed ASHRAE Standard 152 uses the same balance [3]. Together, the two losses determine the delivery efficiency, $\eta_{del}$.

The next step is to find how much of the lost heat is recovered. That share, $f$, follows from two thermal resistances, one between the house and the duct space and one between the duct space and the outdoors [9]. Because the same resistances set the temperature of the duct space, one number describes each location. The distribution efficiency, $\eta_{dist}$, adds the recovered heat:

$$\eta_{dist} = \eta_{del} + f\,(1 - \eta_{del})$$

For unheated basements the model uses a share of 0.6, because two simulation studies imply values from 0.58 to 0.72 [9, 10]. For crawlspaces it uses 0.39, the average measured in eight manufactured homes whose ducts ran in the insulated floor [4], and for vented attics 0.1, from a draft of the standard [11].

Two quantities could not be taken from the literature and were fitted instead: the resistance of a bare duct, and the fraction of the printed insulation value that a whole duct system achieves. The fit used six simulated basement cases [9, 10] and the average conduction loss in the 17 homes described below. Duct areas are averages from 14 New York homes [12], and typical leakage is 18% of the airflow before sealing and 8% after [13].

### Propane equipment

For the furnace or boiler, the model starts with the heat lost up the flue. This loss depends on the temperature of the flue gas, its oxygen content and the fuel, and it is computed from the composition of the gas. Below the dew point, the gas is assumed to be saturated and the rest of its water to have condensed.

A furnace needs little more than that. Its efficiency starts from the label, a seasonal average measured in a laboratory, and the model takes off 3.8 points for installation, the midpoint of two estimates reported below. The fan uses 510 W per 1,000 cfm, a typical value from field studies [14], and its electricity also becomes heat.

A condensing boiler is more involved, because the returning water cools the flue gas. The model assumes that the gas leaves at a fixed difference from the water temperature. That difference and the heat lost through the cabinet were fitted to six tests of one natural gas boiler [6]. The boiler also burns fuel to stay warm between calls for heat, and in a test of the same unit with water at 180 °F, this idle loss took 0.60% of the fuel used at full output. The model scales the idle loss to the temperature of the water leaving the boiler, which is taken as 20 °F warmer than the water returning, the usual design of baseboard loops [8].

### Test data

The duct model was tested on two groups of homes. The first is 17 homes in California, each measured before and after its ducts were sealed and insulated [13]. The study measured airflow, leakage and delivery efficiency separately, but it did not report the insulation or temperatures of each home. Typical values are therefore assumed, and cooling is treated as the mirror image of heating.

The second group shows how the model does in winter and for distribution efficiency. It is the average of 22 all-electric homes in the Northwest, most with their ducts in crawlspaces, whose distribution efficiency was measured with portable heaters at an average outdoor temperature of 39 °F [5]. Nothing from these homes was used to set the model. The study measured the leakage at a test pressure but did not divide it between supply and return ducts, so equal shares are assumed, and an average pressure at the leaks of half that at the furnace.

The propane models had less to be tested against. The flue gas calculation was compared with field readings from nine natural gas furnaces, which were then removed and tested in a laboratory [7]. The boiler model was compared with one combustion reading from a home in Ithaca, New York [15].

## Results

### Duct losses in homes

Sealing and insulating the ducts raised the average delivery efficiency of the 17 homes from 64 to 76% (Figure 1). The work helped all but one of them, though by anything from 2 to 37 points.

![Delivery efficiency of 17 homes before and after their ducts were sealed and insulated](figures/duct_retrofit.png)

*Figure 1. Sealing and insulating the ducts raised delivery efficiency in 16 of 17 homes. Each arrow is one home, as measured [13]. Homes are in order of their efficiency before the work.*

The model captures the average improvement well, with a predicted gain of 14.9 points against a measured gain of 12.7. For single homes it was off by 7.1 points on average, both for the ducts as found and after the work (Figure 2). The errors for the ducts as found nearly cancel, leaving a bias of 0.7 points. After the work the model is too optimistic by 2.9 points, mostly because of a group of homes that it puts near 80% and that measured closer to 70%.

![Predicted and measured delivery efficiency, before and after the work](figures/duct_homes.png)

*Figure 2. The model separates leaky ducts from tight ones better than it ranks homes within either group. Each point is one home, and the line marks perfect agreement.*

An error of 7.1 points is small enough to tell leaky ducts from tight ones, but not to rank homes within either group. Assigning every home the average of its group would be off by 7.7 points before the work and 8.8 after it, which is not much worse than the model. Over both groups together, the overall average would be off by 9.3.

Of the two kinds of loss, leaks were the predictable one, because they carried away about the same percentage of the heat as of the air. Conduction through the duct walls was harder to predict, and it didn't improve with the work. It averaged 16% both before and after R-6 insulation was added, partly because sealed ducts carry more air to the registers.

The fit points the same way, since the duct systems behaved as though they had only 19% of the printed insulation value. Some ducts usually stay bare, such as those inside walls, and insulation can't save the heat stored in the metal each time the furnace stops. The low value may also absorb errors in the assumed duct areas.

### Homes in winter

The model did better on the average of the 22 winter homes. It predicted a delivery efficiency of 59% and a distribution efficiency of 75%, and the measured values were 56 and 71% [5]. Other plausible assumptions about the leaks moved the second prediction only between 73 and 77%.

It undersells sealing in these homes, however. When the ducts of six of them were sealed, the measured distribution efficiency rose from 69 to 83%, a gain of 14 points [5]. The model predicts about 7 points if the six homes otherwise resembled the average. A few of them also received insulation, which explains some of the difference.

Two more homes in the study show why the distinction between the two efficiencies matters. All of their ducts were inside the heated space, and although their delivery efficiency was only 67%, their distribution efficiency was 98% [5]. Almost all the heat that leaked out ended up in the rooms anyway.

### Recovery of lost heat

Ducts outside the heated space recover less. The eight manufactured homes had a delivery efficiency of 71% and a distribution efficiency of 82.5% [4], which means that 39% of the missing heat came back on average. Predicting each home from the recovery in the other seven gave a mean error of 3.7 points. The 22 winter homes recovered 34%.

Basements appear to return more. A simulation of a Minneapolis house with bare basement ducts found a delivery efficiency of 54% and a distribution efficiency of 83% [10]. Table 1 shows what these differences between locations mean for one house.

*Table 1. Modeled distribution efficiency for a 1,600 ft² house with a 60,000 Btu/h furnace, at 25 °F. Uninsulated attic ducts are not shown, because no test covers them.*

| Location of ducts | Bare, unsealed | Sealed | Sealed, R-8 insulation |
|---|---|---|---|
| Heated space | 100% | 100% | 100% |
| Unheated basement | 79% | 82% | 89% |
| Crawlspace | 65% | 69% | 82% |
| Vented attic | not shown | not shown | 69% |

The basement values rest on simulations and may be optimistic. Estimates for eight New York homes by two test methods of the draft standard ranged from 53 to 82% and averaged 69% [12], although some of those homes had ducts in attics or in the heated space.

### Low airflow

Modern heat pumps save energy by running slowly, but slower air has more time to cool in the ducts. When the model's heat and airflow both fall to 40% of full, the distribution efficiency of bare basement ducts falls from 76 to 63% (Figure 3). Sealed and insulated ducts suffer less, falling from 87 to 78%. No field measurements of this effect were found to test the prediction, but another analysis expects a similar penalty of 15 to 25% for modulating furnaces with ducts outside the heated space [16].

![Ducts waste more heat at low airflow](figures/duct_airflow.png)

*Figure 3. Ducts waste a larger share of the heat when a variable-speed heat pump slows down. Curves are the model, for basement ducts at 25 °F.*

### Furnaces as installed

Turning from the ducts to the furnace itself, the flue gas calculation matched the efficiency reported by the source within 0.3 points for eight of the nine furnaces. Both start from the same flue readings, so this confirms the calculation and not the readings. The ninth has a reported flue temperature of 555 °F, which is impossible for a condensing furnace, and the source marks it as doubtful.

The same furnaces show how much a poor installation costs. After 15 to 24 years of use, they still reached their label efficiency in the laboratory [7]. In the homes, however, their steady efficiency had read 6.4 points lower on average, and most were moving too little air because of undersized ducts or low fan settings. Low airflow can't explain the whole difference, since the penalty was only 1.2 points when the laboratory reproduced the pressures of the homes. The true cost of a typical installation probably lies between the two, which is why the model uses the midpoint.

### Propane compared with natural gas

Those furnaces burned natural gas, and propane behaves a little differently. It contains less hydrogen for its energy, so it makes less water vapor. In a furnace that doesn't condense, less heat then leaves as vapor, and propane is 1.8 points more efficient at the same flue temperature and oxygen content.

In condensing equipment the advantage is gone. With 5% oxygen, water begins to condense from propane flue gas at 124 °F, compared with 131 °F for natural gas, so propane needs cooler water before any of its vapor condenses (Figure 4). Below that temperature the two fuels perform alike.

![Condensing boilers need cool water](figures/condensing_water.png)

*Figure 4. A condensing boiler loses its advantage when the water returns warm. Points are laboratory tests of one natural gas boiler, to which the model was fitted.*

The model fits the six laboratory tests in Figure 4 within 1.3 points. For the boiler in Ithaca, which was not used in the fit, it predicted a combustion efficiency of 88.4% with water at 144 °F, and the reading was 89% [15].

Water that warm is common in real buildings. In 11 larger buildings in Minnesota, the water entering the condensing boilers was far above the 80 °F of the rating test [17]. As a result, the boilers averaged an estimated 88.4%, based on their manufacturers' curves, compared with a rated 94%.

### Heat from a gallon

With both models in hand, it is possible to say what a gallon of propane delivers. A gallon contains 91,452 Btu [18]. *System efficiency* is the share of that energy that goes toward heating the rooms: the efficiency of the furnace multiplied by the distribution efficiency of its ducts. The rest leaves through the flue or is lost from the ducts for good (Table 2).

*Table 2. Modeled system efficiency of propane heating for a load of 17,000 Btu/h at 25 °F, including the installation penalty for furnaces.*

| Equipment | System efficiency | Heat for the rooms per gallon |
|---|---|---|
| Room heater or furnace without duct losses, 95% label | 94% | 85,700 Btu |
| Furnace, 95% label, sealed R-8 basement ducts | 84% | 76,500 Btu |
| Furnace, 95% label, bare basement ducts | 74% | 67,800 Btu |
| Furnace, 80% label, bare basement ducts | 62% | 56,600 Btu |
| Condensing boiler, water returning at 110 °F | 93% | 84,800 Btu |
| Condensing boiler, water returning at 150 °F | 87% | 79,800 Btu |

The furnace efficiencies in the table count the fan's heat but not its electricity, which adds about 130 to 170 W on average.

### Limits of the model

No test covers a complete system of propane furnace and ducts in a cold climate, so the results combine evidence from several places. The measured duct losses come from California attics and from crawlspaces and insulated floors in the Northwest, and the basement results rest on simulations that have not been checked against homes. The model also leaves out some of what ducts do to a house. When supply and return leaks are unequal, outdoor air enters the house [3], which would raise the losses, and ducts can cause drafts and uneven temperatures.

The condensing boiler model rests on one unit and one field reading, and assumes 5% oxygen in the flue gas. The laboratory reported the highest water temperature in each test and not the temperature of the returning water. If its water returned cooler than that, the model is too optimistic at a given return temperature. A boiler that runs at very low loads or also heats water in a tank will lose more than the model says. In two Ithaca homes, complete systems with hot water delivered only 65 and 67% of their energy input [15].

## Conclusions

By the model, bare ducts in an unheated basement cost about a fifth of the heat, more than the difference between an 80% and a 95% furnace. Any fair comparison of heating systems has to count that.

It matters most for a choice that many homeowners now face, between a central heat pump on the existing ducts and ductless units. The ducts take their share of a heat pump's heat just as they do of a furnace's, and probably a larger share if the heat pump runs slowly. Unless the ducts run through heated space, sealing and insulating them therefore belongs in the price of a central heat pump.

A propane boiler has no ducts, but its efficiency depends just as much on what it is connected to, because the baseboards decide how warm the water returns. Before paying for a condensing model, a homeowner should find out how cool the water can run on a cold day and still heat the house.

The biggest gap in the evidence is ducts in cold-climate basements. Testing some of them, with portable electric heaters as the reference, would do the most to reduce the uncertainty.

## Code and data

The models are in `birches/furnace/ducts.py`, `birches/furnace/propane.py`, `birches/boiler/condensing.py` and `birches/fuel.py`. Running `python -m studies.validate_ducts` reproduces the results. The data and their sources are in `data/duct_tests.csv`, `duct_cold_homes.csv`, `duct_home_efficiency.csv`, `duct_benchmarks.csv`, `furnace_tests.csv` and `boiler_tests.csv`.

## References

1. US Department of Energy. *Uniform test method for measuring the energy consumption of consumer furnaces other than boilers*, 10 CFR 430, subpart B, appendix N. https://www.law.cornell.edu/cfr/text/10/appendix-N_to_subpart_B_of_part_430
2. US Department of Energy (2004). *Better duct systems for home heating and cooling*. DOE/GO-102004-1606. https://docs.nlr.gov/docs/fy05osti/30506.pdf
3. Siegel, J., McWilliams, J., and Walker, I. (2002). *Comparison between predicted duct effectiveness from proposed ASHRAE Standard 152P and measured field data for residential forced air cooling systems*. Lawrence Berkeley National Laboratory. https://doi.org/10.2172/795371
4. Davis, B. et al. (1996). *Field measurements of heating system efficiency in nine electrically-heated manufactured homes*. Ecotope. https://doi.org/10.2172/279656
5. Palmiter, L., and Francisco, P. (1994). *Measured efficiency of forced-air distribution systems in 24 homes*. Ecotope, ACEEE Summer Study on Energy Efficiency in Buildings. https://www.aceee.org/files/proceedings/1994/data/papers/SS94_Panel3_Paper20.pdf
6. Butcher, T. (2007). *Performance of integrated hydronic heating systems*. Brookhaven National Laboratory. https://doi.org/10.2172/924431
7. Brand, L. et al. (2015). *Improving gas furnace performance: a field and laboratory study at end of life*. Partnership for Advanced Residential Retrofit. https://doi.org/10.2172/1220425
8. Arena, L. (2013). *Measure guideline: condensing boilers, control strategies for optimizing performance and comfort in residential applications*. Consortium for Advanced Residential Buildings. https://www.nlr.gov/docs/fy13osti/57826.pdf
9. Andrews, J. (1994). *Measurement of thermal regain in duct systems located in partially conditioned buffer spaces*. Brookhaven National Laboratory. https://doi.org/10.2172/10108333
10. Treidler, B., and Modera, M. (1994). *Thermal performance of residential duct systems in basements*. Lawrence Berkeley Laboratory. https://doi.org/10.2172/10129027
11. Walker, I. (2001). *Sensitivity of forced air distribution system efficiency to climate, duct location, air leakage and insulation*. Lawrence Berkeley National Laboratory, LBNL-43371. https://doi.org/10.2172/792920
12. Andrews, J. (1996). *Field comparison of design and diagnostic pathways for duct efficiency evaluation*. Brookhaven National Laboratory. https://doi.org/10.2172/266695
13. Jump, D., Walker, I., and Modera, M. (1996). *Field measurements of efficiency and duct retrofit effectiveness in residential forced air distribution systems*. Lawrence Berkeley National Laboratory, LBNL-38537. https://doi.org/10.2172/489642
14. Walker, I., and Lutz, J. (2005). *Laboratory evaluation of residential furnace blower performance*. Lawrence Berkeley National Laboratory. https://doi.org/10.2172/860385
15. Arena, L., and Faakye, O. (2013). *Optimizing hydronic system performance in residential applications*. Consortium for Advanced Residential Buildings. https://www.nlr.gov/docs/fy14osti/60200.pdf
16. Andrews, J. (2002). *Duct retrofit strategy to complement a modulating furnace*. Brookhaven National Laboratory. https://doi.org/10.2172/804678
17. Landry, R. et al. (2016). *Commercial condensing boiler optimization*. Center for Energy and Environment. https://www.mncee.org/sites/default/files/report-files/386675.pdf
18. US Energy Information Administration. *Units and calculators explained*. https://www.eia.gov/energyexplained/units-and-calculators/
