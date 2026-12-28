// Tests of the browser code that turns entries and marks into a Building.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createBuilding, findOpenings } from '../homescan/static/building.js';

const wall = (section, side) => ({ section, side, start: -10, end: 20 });
const result = {
  sections: [{ floor_height_ft: 1.5 }, { floor_height_ft: 1.5 }],
  walls: [wall(0, 'south'), wall(0, 'north'), wall(0, 'east'), wall(1, 'north'), wall(1, 'west')],
};
const window = { kind: 'window', along: 4, bottom: 5, width: 3, height: 5 };
const south = { photo: 'a', openings: [window, { ...window, kind: 'door' }] };

test('an opposite wall mirrors windows but not doors', () => {
  assert.deepEqual(findOpenings({ '0-south': south, '0-north': { like: 'opposite' } }, wall(0, 'north'), 1.5), [window]);
  assert.equal(findOpenings({ '0-north': { like: 'opposite' } }, wall(0, 'north'), 1.5), null);
});

test('windows of one size are spread along the wall with their heads aligned', () => {
  const found = findOpenings({ '1-west': { like: 'size', count: 2, width: 2, height: 2, glazing: 'double' } }, wall(1, 'west'), 3);
  assert.deepEqual(found.map(item => item.along), [-2.5, 12.5]);
  assert.ok(Math.abs(found[0].bottom - 8.3) < 1e-9);
  assert.equal(found[0].glazing, 'double');
});

test('a building holds what is known and leaves out the rest', () => {
  const state = { walls: { '0-south': south, '1-north': { like: 'none' } }, zones: [{ foundation: { kind: 'slab' }, windows: 6 }, {}], house: {} };
  const { zones, ...house } = createBuilding(state, result);
  assert.deepEqual(house, {});
  assert.deepEqual(zones[0].seen_sides, ['south']);
  assert.equal(zones[0].foundation.kind, 'slab');
  assert.deepEqual(zones[0].unlisted_windows, { window_share: 0 });
  assert.equal(zones[0].openings.at(-1).count, 5);
  assert.deepEqual(zones[1], { name: 'Part 2', openings: [], seen_sides: ['north'] });
});
