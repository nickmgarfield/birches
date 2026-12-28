// The tab that compares the yearly cost of heating systems. Prices can be changed, and the costs follow at once.
export const FUELS = [
  ['electricity_kwh', 'Electricity', 'kWh', .01],
  ['gas_therm', 'Natural gas', 'therm', .01],
  ['oil_gallon', 'Heating oil', 'gallon', .01],
  ['propane_gallon', 'Propane', 'gallon', .01],
  ['wood_cord', 'Firewood', 'cord', 5],
];
const PLURALS = { kWh: 'kWh', therm: 'therms', gallon: 'gallons', cord: 'cords' };

export const computeCost = (amounts, dollars) => Object.entries(amounts).reduce((sum, [fuel, amount]) => sum + amount * dollars[fuel], 0);

// Computes the costs of all systems with the given prices, cheapest first.
export function rankSystems(systems, dollars) {
  return systems.map(system => {
    const cost = name => computeCost(system.amounts[name], dollars);
    const quality = system.good_install && [system.good_install, system.poor_install].map(amounts => computeCost(amounts, dollars));
    return { ...system, middle: cost('middle'), low: cost('low'), high: cost('high'), quality };
  }).sort((a, b) => a.middle - b.middle);
}

// Three figures at most, because the estimate deserves no more.
export function roundCost(value) {
  const step = value < 1000 ? 10 : value < 10000 ? 50 : 100;
  return Math.round(value / step) * step;
}
export const formatDollars = value => `$${roundCost(value).toLocaleString('en-US')}`;

export function describeAmounts(amounts) {
  return FUELS.filter(([fuel]) => amounts[fuel] > 0).sort((a, b) => (a[0] === 'electricity_kwh') - (b[0] === 'electricity_kwh')).map(([fuel, , unit]) => {
    const text = Number(amounts[fuel].toPrecision(2)).toLocaleString('en-US');
    return `${text} ${PLURALS[unit]}${fuel === 'electricity_kwh' ? ' of electricity' : fuel === 'oil_gallon' ? ' of oil' : fuel === 'propane_gallon' ? ' of propane' : fuel === 'gas_therm' ? ' of gas' : fuel === 'wood_cord' ? ' of wood' : ''}`;
  }).join(', ');
}

const $ = id => document.getElementById(id);
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// Says which system costs the least. A stove is left out, because it rarely heats a whole house.
export function summarize(ranked) {
  const [best, next] = ranked.filter(system => system.key !== 'wood');
  if (best.middle > .9 * next.middle) return `Lowest running cost: ${best.name.toLowerCase()} and ${next.name.toLowerCase()} are close, at ${formatDollars(best.middle)} and ${formatDollars(next.middle)} a year`;
  return `Lowest running cost: ${best.name.toLowerCase()}, about ${formatDollars(best.middle)} a year`;
}

let entered = { address: null, dollars: {}, current: '', hasGas: null };

function drawRows(heating) {
  const dollars = heating.prices.dollars;
  const ranked = rankSystems(heating.systems.filter(system => system.key !== 'gas' || entered.hasGas), dollars);
  const now = ranked.find(system => system.key === entered.current);
  const largest = Math.max(...ranked.map(system => system.high), 1);
  const position = value => `${100 * value / largest}%`;
  $('cost-rows').replaceChildren(...ranked.map(system => {
    const row = element('li', undefined, system === now ? 'cost-row now' : 'cost-row');
    const label = element('div'), track = element('div', undefined, 'cost-track'), bar = element('b'), range = element('i'), figure = element('div', undefined, 'cost-figure');
    label.append(element('strong', system.name), element('span', `${describeAmounts(system.amounts.middle)} (${system.size})`));
    bar.style.width = position(system.middle);
    range.style.left = position(system.low);
    range.style.width = position(system.high - system.low);
    track.append(bar, range);
    figure.append(element('strong', formatDollars(system.middle)));
    figure.append(element('span', `${formatDollars(system.low)} to ${formatDollars(system.high)}`));
    if (now && system !== now) {
      const difference = system.middle - now.middle;
      figure.append(element('span', `${formatDollars(Math.abs(difference))} ${difference < 0 ? 'less' : 'more'} than now`));
    } else if (now) figure.append(element('span', 'What you have now'));
    row.append(label, track, figure);
    return row;
  }));

  $('cost-answer').textContent = summarize(ranked);
  const spread = ranked.filter(system => system.quality).map(system => `${system.name.toLowerCase()} ${formatDollars(system.quality[0])} to ${formatDollars(system.quality[1])}`);
  $('cost-quality').textContent = `Heat pumps differ most with the installation. In homes where they were measured, the middle half would give: ${spread.join(', ')}.`;
}

export function showCosts(result) {
  const { heating } = result;
  $('costs-missing').hidden = Boolean(heating);
  $('costs-content').hidden = !heating;
  if (!heating) return;
  if (entered.address !== result.address) entered = { address: result.address, dollars: {}, current: '', hasGas: heating.gas_share >= .4 };
  Object.assign(heating.prices.dollars, entered.dollars);

  const { low, middle, high } = heating.heat_btu, million = value => Math.round(value / 1e6);
  $('cost-heat').textContent = `In a typical year this house needs about ${million(middle)} million Btu of heat to stay at 68 °F, likely ${million(low)} to ${million(high)}. On a very cold night, ${Math.round(heating.design_temp_f)} °F, it needs ${(Math.round(heating.design_heat_btu_per_h / 1000) * 1000).toLocaleString('en-US')} Btu/h.`;
  const { areas, notes } = heating.prices;
  $('cost-prices').replaceChildren(...FUELS.map(([fuel, name, unit, step]) => {
    const label = element('label', `${name}, $ per ${unit}`), input = element('input');
    Object.assign(input, { type: 'number', min: 0, max: 5000, step: 'any', required: true, value: heating.prices.dollars[fuel] });
    input.oninput = () => {
      if (input.value === '' || !input.checkValidity()) return;
      entered.dollars[fuel] = heating.prices.dollars[fuel] = Number(input.value);
      drawRows(heating);
    };
    label.append(input);
    if (areas[fuel]) label.append(element('small', `Average for: ${areas[fuel]}`));
    return label;
  }));
  $('cost-sources').replaceChildren(...notes.filter(note => !note.startsWith('Created')).map(note => element('li', note)), element('li', 'wood: a usual price for a cord of seasoned hardwood in New England, not a survey.'));
  $('cost-gas').checked = entered.hasGas;
  $('cost-gas-share').textContent = `About ${Math.round(heating.gas_share * 100)}% of houses in this state heat with it.`;
  $('cost-gas').onchange = () => { entered.hasGas = $('cost-gas').checked; drawRows(heating); };
  const current = $('cost-current');
  current.replaceChildren(new Option('Choose', ''), ...heating.systems.map(system => new Option(system.name, system.key)));
  current.value = entered.current;
  current.onchange = () => {
    entered.current = current.value;
    if (current.value === 'gas') $('cost-gas').checked = entered.hasGas = true;
    drawRows(heating);
  };
  drawRows(heating);
}
