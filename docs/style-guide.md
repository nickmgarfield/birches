# Style sheet for this project's papers

Write papers in this folder with the `write-science-well` skill in `.claude/skills/`, and edit them with the `humanizer` skill. The rules below take precedence over both.

- **Reader:** an engineer with a technical background who has never seen this project. Assume thermodynamics. Define heat pump terms.
- **File names:** what is modeled, then `model`, such as `oil-boiler-model.md`.
- **Sections:** Bottom line up front (BLUF), Introduction, Methods, Results, Conclusions, then references.
- **Format:** Markdown with numbered figures and tables. Headings are allowed; bullet lists are not.
- **Voice:** objective, without "we" or "our". Name the thing that acts, such as the model, the test or the study, or state the result: "a range of installed prices" and not "we took a low and a high installed price".
- **Tone:** plain words and verbs, as in explaining the result to a neighbor who is an engineer. Open with the finding and what it means for a house. Join short statements that belong together, so that each sentence leads to the next, and vary their length. Only the BLUF may be clipped. Leave out sentences that announce, repeat or sum up. Contractions are fine.
- **Transitions:** each paragraph says how it follows from the one before. A new subject, such as a second fuel, arrives with the reason it matters to the reader. The introduction moves from the household's situation to the gap in what is known to what the paper does.
- **Citations:** every fact that comes from outside the study carries a source in the sentence that states it, introductions included. Name authors as "Smith et al. [2]", never "Smith and colleagues" or "Smith and others". Number references in the order in which the text first cites them. Give an assumption as one. Name a ratio by its technical term, defined at first use, in figures as well as text: *delivery efficiency*, not "useful heat".
- **Units:** US units only, without metric equivalents: °F, ft², cfm, lb and gallons. Heat and fuel energy in Btu and Btu/h, never kWh. Electricity in kWh and kW. Prices of heat in dollars per million Btu.
- **Spelling:** American.
- **Project history stays out.** No earlier versions, abandoned ideas, fixed bugs or internal names. File names appear only in the closing note on code and data.
- **Terms:** a *unit* is one tested heat pump configuration. *Load* is the heat a building needs; *heat output* is what the unit delivers. A prediction is *calibrated*, *three-point* or *uncalibrated*.
