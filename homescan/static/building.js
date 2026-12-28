// Turns what the user entered and marked into the Building of birches/building.py. Lengths are in feet.

const OPPOSITE = { west: 'east', east: 'west', south: 'north', north: 'south' };
const TYPICAL_WINDOW = [2.5, 5], HEAD_ABOVE_FLOOR = 7.3;

// Lists the windows and doors of a wall, or returns null if nobody knows them.
export function findOpenings(walls, wall, floorHeight) {
  const entry = walls[`${wall.section}-${wall.side}`];
  if (!entry) return null;
  if (entry.photo) return entry.openings;
  if (entry.like === 'none') return [];
  if (entry.like === 'opposite') {
    // Opposite walls share the axis that runs along them, so mirrored windows keep their place on it.
    const opposite = walls[`${wall.section}-${OPPOSITE[wall.side]}`];
    return opposite?.photo ? opposite.openings.filter(item => item.kind === 'window') : null;
  }
  const { count, width, height } = entry, step = (wall.end - wall.start) / count;
  return Array.from({ length: count }, (_, i) => ({
    kind: 'window', along: wall.start + (i + .5) * step, bottom: Math.max(floorHeight + HEAD_ABOVE_FLOOR - height, 0), width, height,
    ...(entry.glazing && { glazing: entry.glazing }),
  }));
}

// state.zones holds what the user entered for each part of the house, in the form of the Zone class. Its count of
// windows is separate, because the Building lists windows by size.
export function createBuilding(state, result, year = null) {
  const zones = result.sections.map((section, index) => {
    const { windows, ...known } = state.zones?.[index] || {};
    const floorHeight = known.foundation?.floor_height_ft ?? section.floor_height_ft;
    const zone = { name: index ? `Part ${index + 1}` : 'Main house', ...known, openings: [], seen_sides: [] };
    for (const wall of result.walls.filter(item => item.section === index)) {
      const openings = findOpenings(state.walls, wall, floorHeight);
      if (!openings) continue;
      zone.seen_sides.push(wall.side);
      for (const { kind, along, bottom, width, height, glazing } of openings) {
        zone.openings.push({ kind, side: wall.side, along_ft: along, bottom_ft: bottom, width_ft: width, height_ft: height, ...(glazing && { glazing }) });
      }
    }
    if (windows !== undefined) {
      // The user counted all windows, so none are left to assume.
      zone.unlisted_windows = { window_share: 0 };
      const others = windows - zone.openings.filter(item => item.kind === 'window').length;
      if (others > 0) zone.openings.push({ kind: 'window', width_ft: TYPICAL_WINDOW[0], height_ft: TYPICAL_WINDOW[1], count: others });
    }
    return zone;
  });
  return { zones, ...(year && { year_built: year }), ...state.house };
}
