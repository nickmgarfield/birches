# Predicting the Fuel Use of Oil Boilers at Part Load

## Bottom line up front (BLUF)

An oil boiler loses heat for as long as it is hot, whether or not the house wants any. The efficiency on its label hides most of that. For a boiler three times larger than the house needs, which also makes the hot water, yearly fuel use comes out 7 to 58% above what the label implies, with a median of 16%.

The open-source model described here predicts fuel use from the load on the boiler. Fitted to laboratory tests of a boiler, it predicts the boiler's other tests with a median error of 3%. The label's median error is 18%, and over a year it always guesses too little fuel.

A homeowner doesn't need a laboratory to get close. The size of the boiler, the combustion efficiency on its service tag, and whether it stays hot between calls for heat bring the median error for a year down to 4%.

The results cover the boiler alone, without the heat lost from pipes and baseboards. They come from ten heating systems in a laboratory and have not been checked against homes.

## Introduction

About half of the homes in Maine heat mainly with oil [6]. Where the heat comes from an oil boiler, a pump sends hot water through baseboards or radiators, and in the Northeast the same boiler often makes the domestic hot water too [1].

The usual guide to how much oil this takes is the label on the boiler. In the United States it gives an annual fuel utilization efficiency (AFUE) [7], which must be at least 86% for a new boiler and 84% for one made before 2021 [8]. Calculators of heating costs divide the heat a house needs by an efficiency like this one [9].

The trouble is that efficiency falls with the load. Boilers are sized for more than the coldest day of the year, and a 1978 study called it "not uncommon" to find one more than twice as large as needed [2]. The burner is therefore off most of the time, and all that while the boiler loses heat to the chimney and the room around it [2]. That loss is roughly the same whether the house needs much heat or little, so in mild weather it takes a larger share of the fuel. One boiler with a label of 84% did measure 84% with its burner on continuously, but 42% while making only hot water [1] (Figure 1).

![Boiler efficiency collapses at low load](figures/boiler_load.png)

*Figure 1. Efficiency depends on load, and most of all below 10% of maximum output. Points are laboratory tests and curves are the calibrated model.*

The AFUE rating does allow for some of this, on generous terms. It leaves out hot water, assumes a boiler 1.7 times larger than needed with water at only 140 °F, and counts heat lost through the jacket as useful [1]. Houses that differ from that burn more oil. This paper works out how much more, and how little a homeowner needs to know about a boiler to predict it.

## Methods

### Model

The boiler is either firing or idle. While it fires, it turns a fixed fraction of the fuel into useful heat: the steady efficiency, $\eta$, which already includes the losses up the flue and through the jacket. While it idles, it still burns some fuel to replace the heat it loses. That idle loss, $i$, is a fraction of the fuel used at full output. Average fuel use is then

```math
F = \frac{Q_{max}}{\eta}\left[\frac{Q}{Q_{max}} + i\left(1 - \frac{Q}{Q_{max}}\right)\right]
```

where $Q$ is the average heat output, for heating and hot water together, and $Q_{max}$ is the maximum output. Efficiencies use the higher heating value of the fuel, as US ratings do [7].

This is a straight line in load, which makes a year easy to add up. Only the total heat and the number of hours that the boiler stays ready matter, not how the load moved from hour to hour.

Hotter water loses more. Tests of two systems at different temperatures imply that the idle loss grows with roughly the square of the difference between water and room. The model uses that for controls that cool the water in mild weather. It rests on 11 tests, and an older one disagrees. When Brookhaven lowered the water of one boiler from 185 to 150 °F, the idle loss fell by 26 to 34% at the lightest loads [2]. The square predicts 52% and a simple proportion 30%, so the model may promise too much from cooler water. The results below assume a constant water temperature and are not affected. Electricity is taken as 200 W for the burner and 100 W for the pump, which are typical measured values.

If the rating of the baseboards is given, the model also checks that they can deliver the heat. Ratings assume water at 180 °F on average and air at 65 °F, and include 15% that is not heat from the water [4]. Output falls with the temperature difference between water and room, raised to the power of 1.33, the median of four published rating tables [5] whose exponents range from 1.24 to 1.44. With water leaving at 180 °F and cooling by 20 °F on its way, baseboards give 72% of their rating to a room at 70 °F. In the results below, they are assumed to be large enough.

### Test data

Brookhaven National Laboratory measured the fuel and heat of 12 heating systems, nine on oil and three on gas [1]. Each is called a unit here. Tests ran from 2 to 48 hours, from idling to continuous firing, with heating, hot water or both.

Of 141 tests, 115 were used. The other 26 were run at an unusual draft, water temperature or firing rate, or without the hot water tank. Ten units have tests at part load, 73 in all. The other two were tested only idle or at steady output.

### Evaluation

Each part load test was predicted by a model fitted to all the other tests of that unit, and then again by one fitted only to its idle and steady tests, the minimum that pins down both constants. The label's prediction was worked out for the seven part-load units that have a label. Errors are logarithms of predicted over measured fuel use, which match the fractional error when small.

Yearly fuel use is for the example house in the Brookhaven study. It is in Harrisburg, Pennsylvania, needs 40,000 Btu/h at 7 °F, draws 64 gallons of hot water a day, and keeps its boiler ready all year. Its total yearly heat was inferred from the study's published results. With that one number, the model reproduces the published annual efficiencies of the 12 systems at both boiler sizes to within one percentage point, except for unit 2 at twice the needed size. The published value there is 3.5 points above the model and out of line with the other units.

## Results

### Fuel use at part load

The calibrated model had a median error of 2.5% and a mean of 6.5% (Table 1). Two tests did nearly as well as all of them: fitted to the idle and steady tests alone, the median rose only to 3.6%. The label was off by 18%.

*Table 1. Errors in predicted fuel use at part load.*

| Method | Tests | Median error | Mean error | Within 5% |
|---|---|---|---|---|
| Model, calibrated to the unit's other tests | 73 | 2.5% | 6.5% | 68% |
| Model, calibrated to idle and steady tests | 73 | 3.6% | 7.5% | 60% |
| Label efficiency | 50 | 18.4% | 22.8% | 14% |

A few tests at very low load pull the mean up. Six of them make up 71% of the squared error, and five of those are below 4% of maximum output. Above 10% of maximum output, the median error was 1.5%.

Hot water is harder to predict than heating, with median errors of 4.5 and 1.9%, and the model came out 5% low on hot water on average. A call for hot water probably heats the boiler to its upper limit, and that extra heat is then lost. The model has no term for it.

Putting back the six part load tests that had been set aside moved the median error from 2.5 to 3.0%.

### Label efficiency against annual efficiency

Over a year, every rated oil boiler fell short of its label (Figure 2). In the example house, with a boiler three times larger than needed, annual efficiency ran from 53 to 82%, while the labels ran only from 83 to 88%. Units 1 and 10 are both rated at 84%. One reached 75% and the other 62%.

![Annual efficiency falls well below the label rating](figures/boiler_label.png)

*Figure 2. Boilers with nearly the same label differ widely over a year. Annual values are calculated from laboratory tests for the example house, with a boiler three times larger than needed. Numbers identify the units.*

A tankless coil is one reason. It makes hot water inside the boiler, which must then stay hot at all times. Unit 12 was idled both with a coil and with a separate tank [1], and the coil's idle loss was four times larger. In the example house, that would burn about a third more fuel a year.

### Estimates without a test

Few boilers will ever be tested, so something else has to stand in for the two constants. The combustion efficiency that a technician measures in the flue, also reported in the Brookhaven tests [1], can replace the steady efficiency. It typically read 5 percentage points higher, because it misses heat lost through the jacket and a few smaller leaks. The type of control gives a typical idle loss (Table 2).

*Table 2. Typical idle loss by type of control.*

| Control | Units | Median idle loss, % of full fuel use | Range |
|---|---|---|---|
| Kept warm between calls | 7 | 1.8% | 0.9 to 4.9% |
| Water heater or combined tank | 3 | 0.6% | 0.6 to 0.8% |
| Cold start, or heat purged after each call | 3 | 0.4% | 0.2 to 0.6% |

*Unit 12 counts twice, once with each hot water arrangement.*

With those two facts, the median error in yearly fuel use was 4%, against 15% for the label. No boiler's own data went into the typical values used to predict it. The label plus the type of control did about as well as combustion efficiency. Both came out about 20% low for unit 12 with its tankless coil. There are only eight cases here, so the figures are rough.

Size matters most for boilers that are kept warm (Figure 3). Going from twice to four times the needed size takes a typical one from 72 to 64% over a year, and a cold start boiler only from 77 to 75%. A kept-warm boiler three times too large, with a combustion efficiency of 84%, would burn about 1,040 gallons a year in the example house. Dividing by an 84% label gives 840.

![Oversizing costs most when the boiler is kept warm](figures/boiler_size.png)

*Figure 3. Oversizing costs most when the boiler is kept warm. Curves are model predictions for the example house, with a combustion efficiency of 84%.*

### Comparison with independent evidence

A 1978 study worked out seasonal efficiencies for four boilers of its day, from laboratory tests at one to four times the needed size [2]. Fitted to each boiler at one and two times the needed size, the model missed the fuel use at the other two sizes by 2.8% at most.

There is little field data. In an earlier New York study, ten homes that got high-efficiency boilers saved 26% on average, judging by fuel deliveries before and after [3]. The model puts the saving from replacing the 22-year-old unit 10 with either of the two best rated oil boilers at 24%. Their labels would promise 3 and 4%. The two results agree, but the study didn't say which boilers those homes had, so this doesn't prove much.

### Limits of the model

The model stops at the boiler. It leaves out heat lost from pipes and baseboards, and the extra outdoor air that a burner and chimney pull into the house. It also treats all idle loss as wasted. If the boiler sits in a heated space, some of that heat warms the house and the real penalty is smaller.

The tests date from 2006 and 2007, and all were run in a laboratory. Only one unit was an old boiler taken out of a home, so they say little about age or poor maintenance. Condensing boilers, which gain from cool return water, are covered in [another paper](duct-propane-model.md).

The authors of the tests proposed the straight line [1], from the same data that measure its accuracy here.

## Conclusions

The label is the wrong number for comparing oil with other heat. Boilers with nearly the same label can differ by a third or more in the oil they burn. The combustion efficiency on the service tag, the type of control and the size of the boiler do much better, and none of them needs a laboratory. [Heat pumps](installed-heat-pump-model.md) fall short of their ratings too, so the same care belongs on both sides of the comparison.

Homes with known oil deliveries would put the model to a real test. Summer deliveries are the most telling, because a boiler that only makes hot water shows its idle loss directly.

## Code and data

The model is in `birches/boiler/oil.py` and the test data are in `data/`. `python -m studies.validate_boiler` reproduces the results.

## References

1. Butcher (2007). *Performance of Integrated Hydronic Heating Systems*. BNL-79814-2008-IR. https://doi.org/10.2172/924431
2. Batey et al. (1978). *Direct measurement of the overall efficiency and annual fuel consumption of residential oil-fired boilers*. https://www.osti.gov/biblio/6483756
3. Batey and McDonald (2015). *Ultra Low Sulfur Home Heating Oil Demonstration Project*. BNL-108353-2015-IR. https://www.osti.gov/servlets/purl/1232685
4. Slant/Fin. *Fine/Line 15 ratings chart*. https://slantfin.com/images/stories/Technical-Literature/ratings_fineline15_r.pdf
5. Arena, L. (2013). *Measure guideline: condensing boilers, control strategies for optimizing performance and comfort in residential applications*. Consortium for Advanced Residential Buildings, Tables 3 and 4. https://docs.nlr.gov/docs/fy13osti/57826.pdf
6. Office of Governor Janet T. Mills (2025). *Governor Mills Announces Reduction of Heating Oil Reliance in Maine*. https://www.maine.gov/governor/mills/index.php/news/governor-mills-announces-reduction-heating-oil-reliance-maine-2025-09-30
7. US Department of Energy. *Uniform test method for measuring the energy consumption of consumer boilers*, 10 CFR 430, subpart B, appendix EE. https://www.law.cornell.edu/cfr/text/10/appendix-EE_to_subpart_B_of_part_430
8. US Department of Energy. *Energy and water conservation standards and their compliance dates*, 10 CFR 430.32. https://www.law.cornell.edu/cfr/text/10/430.32
9. Efficiency Maine. *Compare Home Heating Costs*. https://www.efficiencymaine.com/?p=3657
