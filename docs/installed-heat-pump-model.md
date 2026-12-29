# How Efficient Are Heat Pumps Once Installed in Homes?

## Bottom line up front (BLUF)

How far a heat pump falls short of its laboratory efficiency depends mostly on the type of system. Ductless units that serve a single room or zone barely fall short at all. Systems with ducts, and ductless systems with several indoor units, typically reach 73 and 72% of it. In an average Maine home, that adds more than a third to the electricity used for heating.

Homes differ even more than types do. The middle half of the multi-zone systems ran from 56 to 101% of laboratory efficiency. An estimate for one home should therefore be a range, and the model described here gives one. It gets the average right, but its prediction for a single home is still typically off by 24%.

The evidence is 58 heat pumps metered in 44 homes, each compared with a laboratory-based model under the same weather and load. A separate study of 160 heat pumps in Maine, mostly single-zone, agrees with the single-zone result.

## Introduction

The efficiency of a heat pump is its coefficient of performance (COP): the heat it delivers divided by the electricity it uses [4]. Averaged over a winter, this is the seasonal COP. At a seasonal COP of 3, a heat pump uses a third as much electricity as a resistance heater, and at 2 it uses half as much. That difference can decide whether it costs less to run than an oil boiler.

The COP on a data sheet is an uncertain guide to that figure, because the test behind it leaves out much of what happens in a home. In a standard laboratory test, the compressor and the airflow are held at fixed speeds [5]. In a home, the unit picks its own speed, starts and stops, melts frost off its outdoor coil and draws power while it waits [3]. It may also push air through leaky or undersized ducts [3, 6]. In practice the results vary widely. For seven ductless units in the Northeast, average COPs over the months monitored ran from 1.1 to 2.3, and the authors suspected low airflow, badly placed outdoor units and thermostat setbacks [7]. Larger field studies report average seasonal COPs from about 2.4 [1] to 3.2 [2], but those averages mix the effects of cold weather and of the installation. A COP of 2.4 may be good in a cold week and poor in a mild one.

To separate the two, a laboratory-based model was run here through the same hours, in the same weather, as each metered unit. Whatever gap remains between the model and the meter comes mostly from the installation, the way the unit is used and errors in the metering.

## Methods

### Laboratory model

The reference is a [model of variable-speed heat pumps](heat-pump-model.md) calibrated to laboratory tests. From the outdoor temperature and the heat delivered, it predicts the electricity, with average allowances for frost and for cycling on and off at low load. While the compressor rests, the model unit draws 40 W, whatever its size. That is close to the median of about 39 W for twelve ducted units, which drew from 0 to 80 W [3], and of 32 W for ten ductless units in the data below. With weather, load and those routine losses in the model already, any gap between it and a home has some other cause.

### Field data

Two studies published both heat and electricity, hourly or more often (Table 1). Their measurements are in a public database [8]. In each, heat was calculated from the airflow and the temperature rise across the indoor unit. The third study, from Maine, published only averages, so its performance curve was kept back as an independent test.

*Table 1. Field studies.*

| Study | Location and winter | Systems | Used here |
|---|---|---|---|
| Cadmus [1] | Massachusetts and New York, 2020–2021 | Ductless and ducted | 47 heat pumps, 33 homes |
| NREL [3] | Washington and Montana, 2021–2022 | Ducted | 11 heat pumps, 11 homes |
| Efficiency Maine [2] | Maine, 2024–2025 | Nearly all ductless, single-zone | Averages of 160 heat pumps, 78 homes |

The Cadmus data used here cover December through March. For some units the heat record goes blank for weeks while they draw full power, a sign of a failed sensor. Any month was dropped in which a unit recorded no heat during more than 5% of the hours when it drew over 0.3 kW. Varying that limit from 2 to 50% moved the medians below by no more than 0.02. Hours with resistance heating were also dropped, because its heat can't be told apart from the heat pump's.

NREL published temperatures and power each minute, but not heat. Heat was reconstructed from the airflow calibration in the report. The resulting COPs match those published to within about 10% at 11 of 12 homes, and the twelfth was left out.

### Comparison

For each hour, the model gives the electricity that the unit should have needed for the heat it delivered. The winter's total, divided by the electricity measured, is the *field factor*. At a factor of 0.8, the COP was 20% below the laboratory. Measured electricity includes fans, defrosting and time spent off, but not resistance heat.

The NREL units were modeled from their own ratings. Cadmus didn't report which products were installed, so the generic laboratory model stands in for them, with a maximum output of 1.5 times the peak heat used. Changing that ratio to 1 or 2.5 moved the median factors by at most 0.05.

### Installed model

The installed model takes the electricity from the laboratory model and divides it by two numbers. The first depends on the type of system and has a low, typical and high value, taken from the quartiles of the field data. The second depends on outdoor temperature and is the same for all systems. To test it, each unit's electricity was predicted from the other homes only, and the Maine curve from none of its own data.

## Results

### The gap depends on the type of system

The typical single-zone ductless unit matched the laboratory. The typical ducted or multi-zone unit used about 40% more electricity than the laboratory model predicts (Figure 1, Table 2).

![Single-zone units come closest to laboratory efficiency](figures/installed_factor.png)

*Figure 1. Single-zone units come closest to laboratory efficiency. Each point is one heat pump over one winter.*

*Table 2. Seasonal COP in the home as a percentage of the laboratory model.*

| System | Heat pumps | Lower quartile | Median | Upper quartile | Median seasonal COP |
|---|---|---|---|---|---|
| Ductless, single-zone | 8 | 96% | 100% | 104% | 3.3 |
| Ductless, multi-zone | 28 | 56% | 72% | 101% | 2.4 |
| Ducted | 22 | 59% | 73% | 85% | 2.3 |

Eight single-zone units can't settle the matter, and on their own they don't differ from the multi-zone units with statistical confidence (*p* = 0.11). The Maine study fills the gap. Its units averaged a COP of 3.15 over the season. From their average ratings and output, the laboratory model predicts their COP to within a median of 7%, at outdoor temperatures from −9 to 59 °F.

Among multi-zone systems, the number of indoor units may matter too. The four systems with four or five of them reached 38 to 63% of laboratory efficiency, against a median of 76% for those with two or three. A large outdoor unit can't always slow down enough to serve one room, which would explain it, but four systems aren't enough to say so.

Both studies found ducted systems well short of the laboratory, with medians of 72% for Cadmus and 78% for NREL.

### The gap widens in mild weather

Every type of system did worst against the laboratory when it was warm out. Between 40 and 60 °F, the field factor was typically 17% below its value at 20 to 30 °F, and below 10 °F it was 10% higher. COP is still highest in mild weather, but it doesn't climb as steeply as the laboratory model expects. A house needs little heat then, so the unit cycles, and fans and electronics take a larger share of the power. An earlier field study saw COP drop on mild days for the same reason [7].

The Maine units show the same pattern (Figure 2), although no temperature factor was fitted to them. Correcting for it cut the median error in their COP from 7 to 5%. Below 0 °F the correction goes too far, and the installed model is 3 to 8% too optimistic.

![The installed model tracks metered efficiency in Maine](figures/installed_maine.png)

*Figure 2. The installed model tracks metered efficiency in Maine. Both curves use the average ratings of the metered units, and neither was fitted to the points.*

### Ducted homes lose most of their efficiency while heating

Defrosting and standby are not the main problem. In the NREL homes, the two together took a median of 4.5% of the heat pump's electricity and never more than 10% (Figure 3). Most of the loss came while the units were heating, when their median COP was 2.5, against 3.0 in the laboratory model.

![Most of the loss in ducted homes occurs while heating](figures/installed_losses.png)

*Figure 3. Most of the loss in ducted homes occurs while heating. Each point adds one more loss to those on its right, except in Home 8, which exceeded the laboratory model.*

The data don't show why. The study's authors found that seven of their 12 units matched their ratings when running steadily, and that low airflow did not consistently explain the others [3]. Home 7 shows how bad it can get: its return duct was undersized, it defrosted often, and its COP was less than half that of the laboratory model.

Resistance heat cost more on top of that. It supplied a median of 14% of the heat, and up to 29%. Including it lowered the median seasonal COP from 2.4 to 1.9. Even Home 8, which had the most efficient heat pump, dropped from 3.0 to 2.1.

### Accuracy and range

The laboratory model underestimated electricity by about a quarter on average (Table 3). The installed model removes that bias, but the typical error for one home only falls from 31 to 24%.

*Table 3. Errors in predicted winter electricity, for homes withheld from the correction.*

| System | Heat pumps | Laboratory model: median error | Laboratory model: average bias | Installed model: median error | Installed model: average bias |
|---|---|---|---|---|---|
| Ductless, single-zone | 8 | 4% | −4% | 5% | −5% |
| Ductless, multi-zone | 28 | 36% | −30% | 32% | +3% |
| Ducted | 22 | 32% | −32% | 21% | 0% |
| All | 58 | 31% | −27% | 24% | +1% |

*Errors are logarithms of predicted over measured electricity, which for small errors equal the fractional error.*

The rest is variation between homes that the type of system doesn't explain, and the range from the lower to the upper quartile describes it fairly. By construction it should contain half of new homes, and it contained 48% of those withheld.

For single-zone units, the range comes from the Maine study, because eight units understate it. The middle half of the 111 Maine units that can be read from the published figure lay between 19% below and 15% above the median COP. Ratings explained at most 14% of that variation [2], and its authors suspect that the way people run the units matters more.

### What this means for a homeowner

Take a house with the average heat loss of the Maine study, 25,700 Btu/h at 5 °F, in the weather of Augusta, Maine, over the year ending in June 2025. It needs about 62 million Btu of heat. A heat pump that performed as in the laboratory would use about 5,600 kWh. Table 4 gives the estimates for installed systems.

*Table 4. Estimated heating electricity for an average Maine home.*

| System | Typical COP | Range of COP | Typical electricity, kWh | Range, kWh |
|---|---|---|---|---|
| Ductless, single-zone | 3.3 | 2.6 to 3.8 | 5,600 | 4,800 to 6,900 |
| Ductless, multi-zone | 2.3 | 1.8 to 3.3 | 7,800 | 5,600 to 9,900 |
| Ducted | 2.4 | 1.9 to 2.7 | 7,600 | 6,700 to 9,600 |

*Ranges cover the middle half of installations. Resistance heat is not included.*

These figures assume that every system heats the whole house equally well. A single-zone unit heats one area, so it would take several to match a ducted system.

### Limits of the comparison

Heat is hard to measure in a home. Both studies inferred airflow from the power or current of the fan [1, 3], and any error in airflow becomes an equal error in COP. Some of the spread in Figure 1 is therefore measurement error. The three highest points, at 129 to 161% of the laboratory model, more likely come from faulty measurement than from exceptional machines. The ranges given here may be too wide as a result. The medians are less affected.

The Cadmus units are of unknown make, so a factor below 1 may mean a weaker product and not a poor installation. Someone choosing between types of system can ignore the distinction, but the factors don't grade installers.

The homes were not a random sample, and the equipment behind the factors dates from 2021 or earlier. The newer Maine units did better than those in two earlier studies in the same state [2], so future systems of every type may beat these results.

## Conclusions

Laboratory efficiency is a good guide to a ductless heat pump that serves one zone and a poor guide to anything more complicated. Comparisons that give every heat pump the same efficiency mislead most about the systems meant to heat a whole house from one outdoor unit.

Where the layout allows it, single-zone units are the safer choice over one outdoor unit that serves many rooms. In a ducted home, the controls should run resistance heat only when the heat pump can't keep up. Having the ducts checked is sensible too. The evidence for it here is a single home, but ducts in attics and crawlspaces typically lose 25 to 40% of the heat put into them [6].

Multi-zone systems varied the most, for reasons that the data don't explain. The next study should record the product, its size and how many rooms call for heat at once, which would show whether oversized outdoor units are to blame.

## Code and data

The model is in `birches/heat_pump/installed.py`, and `python -m studies.validate_installed` reproduces the results. `studies/extract_field_data.py` condenses the published measurements into the tables in `data/`. The Cadmus and NREL measurements are distributed by the US Department of Energy at https://heatpumpdata.energy.gov.

## References

1. Cadmus (2022). *Residential ccASHP Building Electrification Study*. https://neep.org/sites/default/files/media-files/residential_ccashp_building_electrification_study_cadmus_final_031022_public.pdf
2. Efficiency Maine Trust (2026). *Assessment of Heat Pumps in Maine Homes*. Prepared by Ridgeline Energy Analytics and Demand Side Analytics. https://www.efficiencymaine.com/docs/Efficiency_Maine_Whole_Home_Heat_Pump_Study_2026.pdf
3. Winkler and Ramaraj (2023). *Field Validation of Air-Source Heat Pumps for Cold Climates*. NREL/TP-5500-84745. https://www.osti.gov/biblio/1973090
4. Marsik et al. (2023). Empirical study of the effect of thermal loading on the heating efficiency of variable-speed air source heat pumps. *Sustainability* 15(3), 1880. https://doi.org/10.3390/su15031880
5. Munk and Gehl (2022). *Cold Climate Heat Pump Evaluation*. ORNL/TM-2021/2029. https://doi.org/10.2172/1905425
6. US Department of Energy (2004). *Better Duct Systems for Home Heating and Cooling*. DOE/GO-102004-1606. https://docs.nlr.gov/docs/fy05osti/30506.pdf
7. Williamson and Aldrich (2015). *Field Performance of Inverter-Driven Heat Pumps in Cold Climates*. https://docs.nlr.gov/docs/fy15osti/63913.pdf
8. US Department of Energy. *Heat Pump Field Database*. https://heatpumpdata.energy.gov
