# Home heat-loss scan

Type a US address and get a 3D model of the house, an estimate of its heat loss, and the odds of each kind of
insulation and window. A second tab shows every step, from the aerial photo to the fitted roof.

    python -m homescan.server                                   # then open http://localhost:8220
    python -m homescan.scan "address" --year 1900 --out house.html   # one page that opens without a server

The first scan takes about a minute, while an index of the maps is downloaded. Later ones take about ten seconds.

## Where the data come from

| Step | Source |
|---|---|
| Address to coordinates | Census Bureau geocoder, then the address points of Overture Maps |
| Outline | Overture Maps, which combines OpenStreetMap, Microsoft and government data |
| Heights and roofs | Laser scans of the USGS 3D Elevation Program |
| Aerial photo | USDA NAIP, served by the USGS |
| Insulation, windows, leaks | NREL ResStock, a statistical sample of the homes in each state |
| Heat loss | `birches/house.py`, which runs the simulator OCHRE, described in `docs/house-model.md` |

## What to trust

**Shape: measured.** On a simple house, most laser points lie within 2 in. of the fitted roof. The walls are assumed
to stand 1 ft inside the edge of the roof. Large houses with many gables do not fit the simple shapes used here, and
the page then shows a warning.

**Which house: usually right.** Without a surveyed address point, the scan takes the building nearest to the Census
estimate, which can be a neighbor. The page warns about that too.

**Stories: inferred** from the height of the walls. Correct them in the table.

**Porches, decks and chimneys: measured, but some are missed**, mostly under trees. Their posts and the width of
chimneys are drawn from habit. They do not change the heat loss.

**Windows: assumed.** They cannot be seen from above. The page draws as many as similar homes have, spread evenly over
the walls. Enter your own count in the table to correct the heat loss, or measure them on photos.

## Enter what you know

The scan, your entries and your photos all describe the same `Building` (see `birches/building.py`): a list of zones, each
with its walls, attic, foundation, windows and doors. Anything unknown stays blank, and similar homes fill it 240 times
to give odds. The form "What you know" fixes the foundation, insulation, window type or blower door result. "Save as
building.toml" writes the building in the form of the table `[building]` in `heating/house.toml`. Run
`python -m heating.envelope building.toml` on it, or paste it there. It also works here:

    python -m homescan.scan "address" --building building.toml --meter 600

Its zones must be the parts of the house, largest first. Their width and length always come from the laser scan.

## Add photos

Under "Add photos", choose a photo of the house and drag at least three circles onto the corners of its roof. The page
works out where you stood, because the laser scan knows where those corners are. It then shows each wall in the photo
straight on, and you draw boxes around the windows and doors to measure them. On one house, the marked corners fitted
the scan within 2 in. Anything that stands out from the wall, such as a bay window, measures several percent too large.
All windows of a marked wall count as known, so mark every one, also those that a bush hides. For a wall that you
cannot photograph, choose "No windows", "Same windows as the opposite wall", or a number of windows of one size.

"Save as a page" writes a copy with the photos that opens without the server.

**Insulation: odds.** Nothing in the air can see it. The odds come from homes of the same state and age. ResStock says
that nearly all wood walls from before 1960 are empty; we assumed that half have been filled since. A heat loss from
the meter, such as the one from `python -m heating.stove_history`, narrows the odds.

## Privacy

Photos stay in the browser, which also remembers them; only your entries and the sizes of the marks go to the server on your computer.
The address is sent only to the Census Bureau. The other services see which map area is requested. The server accepts
connections from this computer alone. Downloads are kept in `data/homescan/`, which git ignores. A page written with
`--out` contains the address, so take care where you share it.
