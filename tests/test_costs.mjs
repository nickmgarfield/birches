// Tests of the browser code that compares heating costs.
import assert from 'node:assert/strict';
import test from 'node:test';
import { describeAmounts, formatDollars, rankSystems, summarize } from '../homescan/static/costs.js';

const system = (key, name, amounts) => ({ key, name, amounts: { low: amounts, middle: amounts, high: amounts } });
const systems = [
  system('oil', 'Oil boiler', { electricity_kwh: 100, oil_gallon: 1000 }),
  system('ductless', 'Ductless heat pumps', { electricity_kwh: 10000 }),
  system('wood', 'Wood stove', { wood_cord: 7 }),
];
const dollars = { electricity_kwh: .3, oil_gallon: 4.7, wood_cord: 350 };

test('systems are ranked by cost, and a new price changes the order', () => {
  assert.deepEqual(rankSystems(systems, dollars).map(item => item.key), ['wood', 'ductless', 'oil']);
  assert.deepEqual(rankSystems(systems, { ...dollars, oil_gallon: 2 }).map(item => item.key), ['oil', 'wood', 'ductless']);
});

test('the summary leaves out the stove and admits a near tie', () => {
  assert.equal(summarize(rankSystems(systems, dollars)), 'Lowest running cost: ductless heat pumps, about $3,000 a year');
  assert.match(summarize(rankSystems(systems, { ...dollars, oil_gallon: 3 })), /are close/);
});

test('amounts are rounded, with the fuel first', () => {
  assert.equal(describeAmounts({ electricity_kwh: 457, oil_gallon: 1001.6 }), '1,000 gallons of oil, 460 kWh of electricity');
  assert.equal(formatDollars(4833), '$4,850');
});
