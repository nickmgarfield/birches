// Tests of the photo measurements. Run with `node --test tests/test_photo.mjs`, or through pytest.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

const code = fs.readFileSync(new URL('../homescan/static/photo.js', import.meta.url), 'utf8');
const photo = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);

const section = { west: -14, east: 14, south: -19, north: 19, roof: 'gable', axis: 0, slope: .9, ridge_offset: 0, reference_height: 34 };
const top = x => photo.roofHeight(section, x, 0);
const south = { side: 'south', line: -18, start: -13, end: 13, width: 26, profile: [[0, top(-13)], [13, 34], [26, top(13)]] };
const west = { side: 'west', line: -13, start: -18, end: 18, width: 36, profile: [[0, top(-13)], [36, top(-13)]] };
const size = [2000, 1500];
const camera = [-38, -52, 4.6, 0, 0, .02, Math.log(.76)];
camera[3] = Math.atan2(50, 32);
camera[4] = .2;

function mark(names, error = 0) {
  const corners = photo.listCorners(section, south);
  return names.map((name, i) => {
    const [x, y] = photo.project(camera, size, corners[name]);
    return [corners[name], [x + error * [1, -1, 1, -1][i % 4], y + error * [1, 1, -1, -1][i % 4]]];
  });
}
const starts = [-45, -20, 0, 20, 45].map(sideways => photo.guessCamera(south, 45, sideways));
// How far a point of a wall moves in the photo, in feet, when seen with the found camera.
function computeError(found, wall, place) {
  const point = photo.toHouse(wall, place), a = photo.project(camera, size, point), b = photo.project(found, size, point);
  const distance = Math.hypot(...point.map((value, i) => value - camera[i]));
  return Math.hypot(a[0] - b[0], a[1] - b[1]) / (.76 * 2000) * distance;
}

test('five corners give the place of the camera', () => {
  const found = photo.findCamera(mark(['eave-west-south', 'eave-east-south', 'ridge-south', 'eave-west-north', 'foot-left']), size, starts);
  assert.ok(Math.hypot(...[0, 1, 2].map(i => found.camera[i] - camera[i])) < 1.5);
  assert.ok(found.miss < .05);
});

test('corners marked a little off still measure the walls within a few inches', () => {
  const found = photo.findCamera(mark(['eave-west-south', 'eave-east-south', 'ridge-south', 'eave-west-north', 'foot-left'], 3), size, starts);
  for (const place of [[4, 4], [20, 4], [13, 25]]) assert.ok(computeError(found.camera, south, place) < .5);
  assert.ok(computeError(found.camera, west, [20, 10]) < .7);
});

test('three corners are enough for a rough fit', () => {
  const found = photo.findCamera(mark(['eave-west-south', 'eave-east-south', 'ridge-south']), size, starts);
  assert.ok(computeError(found.camera, south, [10, 12]) < 1);
});

test('only walls that face the camera are offered', () => {
  assert.ok(photo.computeVisibleShare(camera, size, south) > .8);
  assert.ok(photo.computeVisibleShare(camera, size, west) > .8);
  assert.equal(photo.computeVisibleShare(camera, size, { ...south, side: 'north', line: 18 }), 0);
  assert.equal(photo.computeVisibleShare(camera, size, { ...west, side: 'east', line: 13 }), 0);
});

test('places along a wall survive the change of view', () => {
  for (const side of ['west', 'south', 'east', 'north']) {
    const wall = { ...south, side };
    assert.ok(Math.abs(photo.fromAlong(wall, photo.toAlong(wall, 7)) - 7) < 1e-9);
  }
  // From outside, the west wall has the north at its left.
  assert.equal(photo.toAlong(west, 0), 18);
  assert.equal(photo.toAlong(south, 0), -13);
});

test('a larger overhang moves the wall inward and up', () => {
  const moved = photo.insetWall(south, section, .5);
  assert.equal(moved.line, -17.5);
  assert.equal(moved.width, 25);
  assert.ok(Math.abs(moved.profile[0][1] - top(-12.5)) < 1e-9);
  assert.ok(Math.abs(moved.profile[1][0] - 12.5) < 1e-9);
});

test('a wall behind another part of the house is hidden', () => {
  const ell = { west: -42, east: -13, south: -9, north: 7, roof: 'gable', axis: 1, slope: .8, ridge_offset: 0, reference_height: 20 };
  const see = place => !photo.isHidden(camera, photo.toHouse(west, place), [ell]);
  assert.ok(!see([20, 5]));
  // Above the ell, and beside it at the near end.
  assert.ok(see([20, 22]));
  assert.ok(see([33, 5]));
});
