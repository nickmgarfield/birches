import * as THREE from 'three';
import { OrbitControls } from 'orbit-controls';
import { roofHeight, toAlong, wallTop } from 'photo';
import { createBuilding } from 'building';
import { showCosts } from 'costs';
import { createPanel, listTextures, loadState, saveState } from 'photo-panel';

const $ = id => document.getElementById(id);
const color = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const round = value => Math.round(value).toLocaleString('en-US');
const saved = JSON.parse($('data').textContent);
const percent = share => `${Math.round(share * 100)}%`;
// What the user can enter for each part of the house: its label, its place in the Zone class, and its choices or limits.
const FACTS = [
  ['Below the floor', ['foundation', 'kind'], [['sealed_crawlspace', 'Sealed crawlspace'], ['vented_crawlspace', 'Vented crawlspace'], ['unheated_basement', 'Unheated basement'], ['heated_basement', 'Heated basement'], ['slab', 'Slab']]],
  ['R-value on foundation walls', ['foundation', 'wall_r'], { max: 60, step: 'any' }],
  ['R-value under the floor', ['foundation', 'floor_insulation_r'], { max: 60, step: 'any' }],
  ['First floor above ground, ft', ['foundation', 'floor_height_ft'], { max: 12, step: 'any' }],
  ['R-value between the studs', ['walls', 'cavity_r'], { max: 60, step: 'any' }],
  ['R-value in the attic', ['attic', 'insulation_r'], { max: 100, step: 'any' }],
  ['Windows', ['glazing'], [['single', 'Single pane'], ['single_with_storm', 'Single pane with storm'], ['single_with_low_e_storm', 'Single pane with low-E storm'], ['double', 'Double pane'], ['double_low_e', 'Double pane, low-E']]],
];

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function ridgeLine(section) {
  if (section.roof !== 'gable') return null;
  return (section.axis === 0 ? section.west + section.east : section.south + section.north) / 2 + section.ridge_offset;
}

function steps(from, to, extra, count) {
  const values = Array.from({ length: count + 1 }, (_, i) => from + (to - from) * i / count);
  if (extra !== null && extra > from && extra < to) values.push(extra);
  return values.sort((a, b) => a - b);
}

function buildSection(section, overhang) {
  const group = new THREE.Group();
  const ridge = ridgeLine(section), detail = section.roof === 'hip' ? 48 : 1;
  const xRidge = section.axis === 0 ? ridge : null, yRidge = section.axis === 1 ? ridge : null;
  const wallMaterial = new THREE.MeshStandardMaterial({ color: 0xf1ede4, roughness: .9, side: THREE.DoubleSide });
  const roofMaterial = new THREE.MeshStandardMaterial({ color: 0x59626b, roughness: .85, side: THREE.DoubleSide, flatShading: true });
  const add = (vertices, material) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.castShadow = mesh.receiveShadow = true;
    group.add(mesh);
  };
  const quad = (list, a, b, c, d) => list.push(...a, ...b, ...c, ...a, ...c, ...d);
  const w = section.west + overhang, e = section.east - overhang, s = section.south + overhang, n = section.north - overhang;
  const walls = [];
  const top = (x, y) => roofHeight(section, x, y);
  for (const y of [s, n]) {
    const xs = steps(w, e, xRidge, detail);
    for (let i = 1; i < xs.length; i++) quad(walls, [xs[i - 1], -3, -y], [xs[i], -3, -y], [xs[i], top(xs[i], y), -y], [xs[i - 1], top(xs[i - 1], y), -y]);
  }
  for (const x of [w, e]) {
    const ys = steps(s, n, yRidge, detail);
    for (let i = 1; i < ys.length; i++) quad(walls, [x, -3, -ys[i - 1]], [x, -3, -ys[i]], [x, top(x, ys[i]), -ys[i]], [x, top(x, ys[i - 1]), -ys[i - 1]]);
  }
  add(walls, wallMaterial);
  // The foundation shows below the floor framing, which is about a foot thick.
  if (section.floor_height_ft > 1.2) {
    const height = section.floor_height_ft - 1;
    const base = new THREE.Mesh(new THREE.BoxGeometry(e - w + .1, height + 3, n - s + .1), new THREE.MeshStandardMaterial({ color: 0x9a5a48, roughness: .95 }));
    base.position.set((w + e) / 2, (height - 3) / 2, -(s + n) / 2);
    group.add(base);
  }
  const roof = [], xs = steps(section.west, section.east, xRidge, detail), ys = steps(section.south, section.north, yRidge, detail);
  for (const lift of [.05, .5]) for (let i = 1; i < xs.length; i++) for (let j = 1; j < ys.length; j++) {
    const corner = (x, y) => [x, top(x, y) + lift, -y];
    quad(roof, corner(xs[i - 1], ys[j - 1]), corner(xs[i], ys[j - 1]), corner(xs[i], ys[j]), corner(xs[i - 1], ys[j]));
  }
  const edge = (x0, y0, x1, y1) => quad(roof, [x0, top(x0, y0) + .05, -y0], [x1, top(x1, y1) + .05, -y1], [x1, top(x1, y1) + .5, -y1], [x0, top(x0, y0) + .5, -y0]);
  for (let i = 1; i < xs.length; i++) for (const y of [section.south, section.north]) edge(xs[i - 1], y, xs[i], y);
  for (let j = 1; j < ys.length; j++) for (const x of [section.west, section.east]) edge(x, ys[j - 1], x, ys[j]);
  add(roof, roofMaterial);
  return group;
}

// Porches, decks and chimneys from the scan. Posts and the width of a chimney are drawn from habit, not measured.
function buildDetails(result) {
  const group = new THREE.Group();
  const paint = shade => new THREE.MeshStandardMaterial({ color: shade, roughness: .9, side: THREE.DoubleSide });
  const wood = paint(0xa88d6c), trim = paint(0xf1ede4), shingle = paint(0x59626b), brick = paint(0x9a4a39);
  const block = (x0, x1, y0, y1, z0, z1, material) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, z1 - z0, y1 - y0), material);
    mesh.position.set((x0 + x1) / 2, (z0 + z1) / 2, -(y0 + y1) / 2);
    mesh.castShadow = mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
  };
  for (const item of result.platforms || []) {
    const { west, east, south, north, side, wall_height: height, slope } = item;
    const isX = side === 'west' || side === 'east', isPositive = side === 'east' || side === 'north';
    const depth = isX ? east - west : north - south, length = isX ? north - south : east - west;
    const isDeck = item.kind === 'deck', outer = height - slope * depth;
    const surface = block(west, east, south, north, height - .5, height, isDeck ? wood : shingle);
    // Tilts the porch roof: corners far from the wall are lowered.
    const corners = surface.geometry.attributes.position;
    for (let i = 0; i < corners.count; i++) {
      const away = (isX ? corners.getX(i) : -corners.getZ(i)) * (isPositive ? 1 : -1) + depth / 2;
      corners.setY(i, corners.getY(i) - slope * away);
    }
    surface.geometry.computeVertexNormals();
    // A photo shows what really stands below a porch roof, so nothing is guessed there.
    if (!isDeck && Object.keys(result.wall_photos || {}).some(key => key.endsWith(`-${side}`))) continue;
    const floor = result.sections[0].floor_height_ft;
    if (!isDeck) block(west, east, south, north, -1, floor, wood);
    const count = Math.max(1, Math.round(length / 7)), inset = .5;
    const edge = isX ? (isPositive ? east - inset : west + inset) : (isPositive ? north - inset : south + inset);
    for (let i = 0; i <= count; i++) {
      const along = (isX ? south : west) + inset + (length - 2 * inset) * i / count;
      const [x, y] = isX ? [edge, along] : [along, edge];
      block(x - .25, x + .25, y - .25, y + .25, isDeck ? -1 : floor, outer - .4, isDeck ? wood : trim);
    }
  }
  for (const { x, y, height } of result.chimneys || []) {
    const roofs = result.sections.filter(s => x > s.west && x < s.east && y > s.south && y < s.north).map(s => roofHeight(s, x, y));
    block(x - 1.2, x + 1.2, y - 1.2, y + 1.2, Math.max(...roofs, 3) - 3, height, brick);
  }
  return group;
}

function buildWindows(windows) {
  const group = new THREE.Group();
  const frame = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: .7 });
  const wood = new THREE.MeshStandardMaterial({ color: 0x6b4a35, roughness: .8 });
  const glass = new THREE.MeshStandardMaterial({ color: 0x3d5566, roughness: .25 });
  for (const { x, y, bottom, width, height, side, kind } of windows) {
    const isX = side === 'west' || side === 'east';
    const pane = (wide, tall, thick, up, material) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(isX ? thick : wide, tall, isX ? wide : thick), material);
      mesh.position.set(x, bottom + up, -y);
      group.add(mesh);
    };
    pane(width + .5, height + .5, .25, height / 2, frame);
    if (kind === 'door') { pane(width, height, .4, height / 2, wood); continue; }
    pane(width, height / 2 - .1, .4, height * .25, glass);
    pane(width, height / 2 - .1, .4, height * .75, glass);
  }
  return group;
}

// Lays the straightened photos on their walls.
function buildPhotos(result, onLoad) {
  const group = new THREE.Group();
  for (const wall of result.walls || []) {
    const source = result.wall_photos?.[`${wall.section}-${wall.side}`];
    if (!source) continue;
    const isX = wall.side === 'west' || wall.side === 'east', outward = wall.side === 'east' || wall.side === 'north' ? .08 : -.08;
    const top = wallTop(wall), outline = [[0, 0], ...wall.profile, [wall.width, 0]], positions = [], places = [];
    const put = ([x, height]) => {
      const along = toAlong(wall, x), line = wall.line + outward;
      positions.push(isX ? line : along, height, -(isX ? along : line));
      places.push(x / wall.width, height / top);
    };
    for (let i = 1; i < outline.length - 1; i++) [outline[0], outline[i], outline[i + 1]].forEach(put);
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(places, 2));
    geometry.computeVertexNormals();
    const texture = new THREE.TextureLoader().load(source, onLoad);
    texture.colorSpace = THREE.SRGBColorSpace;
    // The photo already holds its own light and shade.
    group.add(new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ map: texture, side: THREE.DoubleSide })));
  }
  return group;
}

let viewer = null;
function buildView(result) {
  const box = $('view');
  if (viewer) viewer.dispose();
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }); } catch {
    box.append(element('p', 'This browser cannot show 3D graphics.', 'note'));
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  box.append(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(color('--sky'));
  scene.add(new THREE.HemisphereLight(0xffffff, 0x9aa08f, 1.7));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2);
  const turn = result.rotation_deg * Math.PI / 180;
  sun.position.set(40, 90, 80).applyAxisAngle(new THREE.Vector3(0, 1, 0), turn);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -80, right: 80, top: 80, bottom: -80, far: 300 });
  sun.shadow.bias = -.0005;
  sun.shadow.normalBias = .3;
  scene.add(sun);

  const size = result.photo_half_width_ft * 2;
  const lawn = new THREE.MeshStandardMaterial({ color: 0xa9b59a, roughness: 1 });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(size, size), lawn);
  let photo = lawn;
  if (result.photo) {
    const texture = new THREE.TextureLoader().load(`data:image/jpeg;base64,${result.photo}`);
    texture.colorSpace = THREE.SRGBColorSpace;
    photo = new THREE.MeshStandardMaterial({ map: texture, roughness: 1 });
  }
  ground.rotation.set(-Math.PI / 2, 0, turn);
  ground.receiveShadow = true;
  scene.add(ground);
  for (const section of result.sections) scene.add(buildSection(section, result.assumptions.overhang_ft));

  const assumed = buildWindows((result.windows || []).filter(item => !item.known));
  const hasPhoto = item => Boolean(result.wall_photos?.[`${item.section}-${item.side}`]);
  const known = buildWindows((result.windows || []).filter(item => item.known && !hasPhoto(item)));
  const photographed = buildWindows((result.windows || []).filter(item => item.known && hasPhoto(item)));
  const wallPhotos = buildPhotos(result, () => draw());
  scene.add(buildDetails(result), assumed, known, photographed, wallPhotos);
  $('photos-toggle').hidden = !wallPhotos.children.length;

  const cloud = result.lidar.cloud, positions = [], colors = [];
  const low = new THREE.Color(color('--point-low')), high = new THREE.Color(color('--point-high'));
  for (let i = 0; i < cloud.length; i += 3) {
    positions.push(cloud[i], cloud[i + 2] + .1, -cloud[i + 1]);
    const shade = low.clone().lerp(high, Math.min(Math.max(cloud[i + 2] / 40, 0), 1));
    colors.push(shade.r, shade.g, shade.b);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  const points = new THREE.Points(geometry, new THREE.PointsMaterial({ size: .8, vertexColors: true }));
  scene.add(points);

  const camera = new THREE.PerspectiveCamera(40, 1, 1, 1000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.maxPolarAngle = Math.PI / 2 - .03;
  controls.minDistance = 30;
  controls.maxDistance = 350;
  const middle = axis => (Math.min(...result.sections.map(s => s[axis[0]])) + Math.max(...result.sections.map(s => s[axis[1]]))) / 2;
  const span = Math.max(...result.sections.flatMap(s => [s.east - s.west, s.north - s.south, s.ridge_height]));
  const draw = () => renderer.render(scene, camera);
  const reset = () => {
    controls.target.set(middle(['west', 'east']), 10, -middle(['south', 'north']));
    camera.position.copy(controls.target).add(new THREE.Vector3(-1.1, .75, 1.5).multiplyScalar(span * 1.75));
    controls.update();
    draw();
  };
  const update = () => {
    ground.material = $('show-photo').checked ? photo : lawn;
    points.visible = $('show-points').checked;
    assumed.visible = $('show-windows').checked;
    wallPhotos.visible = $('show-photos').checked;
    photographed.visible = !wallPhotos.visible;
    draw();
  };
  const resize = () => {
    if (!box.clientWidth) return;
    renderer.setSize(box.clientWidth, box.clientHeight);
    camera.aspect = box.clientWidth / box.clientHeight;
    camera.updateProjectionMatrix();
    draw();
  };
  controls.addEventListener('change', draw);
  if (photo.map) photo.map.onUpdate = null;
  THREE.DefaultLoadingManager.onLoad = draw;
  const observer = new ResizeObserver(resize);
  observer.observe(box);
  $('show-photo').onchange = $('show-points').onchange = $('show-windows').onchange = $('show-photos').onchange = update;
  $('reset-view').onclick = reset;
  resize(); reset(); update();
  viewer = { dispose() { observer.disconnect(); controls.dispose(); renderer.dispose(); renderer.domElement.remove(); } };
}

function addBars(box, rows) {
  const largest = Math.max(...rows.map(row => row.share));
  for (const row of rows) {
    const bar = element('div', undefined, 'bar'), track = element('i'), fill = element('b');
    fill.style.width = `${100 * row.share / (row.full ? 1 : largest)}%`;
    track.append(fill);
    bar.append(element('span', row.label), track, element('span', percent(row.share)));
    box.append(bar);
  }
}

function showHouse(result) {
  const { estimate, sections } = result;
  $('loss').textContent = round(estimate.heat_loss.middle);
  const { low, high } = estimate.heat_loss;
  let note = `Likely between ${round(low)} and ${round(high)}, for homes like this one`;
  note += estimate.uses_meter ? ` that also roughly fit the metered ${round(estimate.metered_loss)}.` : '.';
  if (estimate.metered_loss && !estimate.uses_meter) note += ` The metered ${round(estimate.metered_loss)} fits almost none of them, so it was not used. Check the number and the stories.`;
  if (!estimate.uses_meter && !estimate.metered_loss) note += ' A metered heat loss would narrow this range.';
  note += ` On a 0 °F night with 68 °F inside, that is about ${round(estimate.heat_loss.middle * 68 / 1000)},000 Btu/h.`;
  $('loss-note').textContent = note;

  const total = Object.values(estimate.parts).reduce((a, b) => a + b, 0);
  $('parts').replaceChildren();
  addBars($('parts'), Object.entries(estimate.parts).map(([label, value]) => ({ label, share: value / total })).sort((a, b) => b.share - a.share));

  const age = result.building.year_built ? '' : ' Enter the year built for better odds.';
  $('odds-note').textContent = `Odds, not measurements, except where you entered a value. Insulation cannot be seen from the air.${age}`;
  $('odds').replaceChildren();
  for (const [topic, { known, odds }] of Object.entries(estimate.construction)) {
    $('odds').append(element('h4', topic));
    if (known && odds.length === 1) $('odds').append(element('p', `${odds[0].label}. You entered this.`));
    else addBars($('odds'), odds.map(item => ({ label: item.label, share: item.share, full: true })));
  }

  const pane = `${result.assumptions.window_width_ft * 12} by ${result.assumptions.window_height_ft * 12} in.`;
  const knownCount = result.windows.filter(item => item.known && item.kind === 'window').length;
  const photoCount = Object.keys(result.wall_photos || {}).length;
  const isSeen = wall => (result.building.zones[wall.section].seen_sides || []).includes(wall.side);
  const seenCount = result.walls.filter(isSeen).length;
  $('windows-note').textContent = seenCount
    ? `${knownCount} windows on ${seenCount} of ${result.walls.length} walls are known, ${photoCount} of those walls from photos. ${seenCount < result.walls.length ? 'Those on other walls are assumed.' : 'None are assumed.'}`
    : state?.zones?.some(zone => zone.windows !== undefined)
    ? `The number of windows is yours. Their places, and their size of ${pane}, are assumed.`
    : `Windows cannot be seen from above. Their number is typical of similar homes, and their places and size of ${pane} are assumed.${saved ? '' : ' Count yours and correct the table, or add photos.'}`;

  const table = $('sections');
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  for (const text of ['Part', 'Walls', 'Stories', 'Windows', 'Eaves', 'Ridge', 'Roof', 'Share of heat loss']) head.append(element('th', text));
  const body = table.createTBody();
  sections.forEach((section, index) => {
    const row = body.insertRow();
    const roof = section.roof === 'flat' ? 'flat' : `${section.roof}, ${Math.round(section.pitch)}/12`;
    const cells = [index ? `Part ${index + 1}` : 'Main house', `${round(section.width_ft)} × ${round(section.length_ft)} ft`, 'stories', 'windows',
      `${round(section.wall_height)} ft`, `${round(section.ridge_height)} ft`, roof, percent(section.heat_loss_share)];
    cells.forEach(text => {
      const cell = row.insertCell();
      if (text !== 'stories' && text !== 'windows') { cell.textContent = text; return; }
      if (saved) { cell.textContent = section[text]; return; }
      const input = element('input');
      Object.assign(input, { type: 'number', required: true, min: text === 'stories' ? 1 : 0, max: text === 'stories' ? 5 : 99, value: section[text], className: `count ${text}` });
      input.setAttribute('aria-label', `${text === 'stories' ? 'Stories' : 'Windows'} of ${cells[0]}`);
      input.onchange = () => {
        if (![...table.querySelectorAll('input')].every(box => box.reportValidity())) return;
        readFacts();
        state.zones[index][text] = Number(input.value);
        update();
      };
      cell.append(input);
    });
  });
}

const getFact = (zone, path) => path.reduce((value, name) => value?.[name], zone);

// Fills the form with what the user entered earlier.
function showFacts(result) {
  $('facts').hidden = Boolean(saved);
  if (saved) return;
  const table = $('facts-table');
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  const names = result.sections.map((_, index) => index ? `Part ${index + 1}` : 'Main house');
  for (const text of ['', ...names]) head.append(element('th', text));
  const body = table.createTBody();
  for (const [label, path, kind] of FACTS) {
    const row = body.insertRow();
    row.insertCell().textContent = label;
    names.forEach((name, index) => {
      const input = element(Array.isArray(kind) ? 'select' : 'input');
      if (Array.isArray(kind)) input.append(new Option('Not known', ''), ...kind.map(([value, text]) => new Option(text, value)));
      else Object.assign(input, { type: 'number', min: 0, ...kind });
      input.value = getFact(state.zones[index], path) ?? '';
      input.setAttribute('aria-label', `${label}, ${name}`);
      Object.assign(input, { zone: index, path });
      row.insertCell().append(input);
    });
  }
  $('blower-door').value = state.house.air_changes_at_50_pa ?? '';
}

function readFacts() {
  for (const input of $('facts-table').querySelectorAll('input, select')) {
    const value = input.value === '' ? undefined : input.type === 'number' ? Number(input.value) : input.value;
    const zone = state.zones[input.zone], [name, detail] = input.path;
    if (detail) zone[name] = { ...zone[name], [detail]: value };
    else zone[name] = value;
  }
  state.house = $('blower-door').value ? { air_changes_at_50_pa: Number($('blower-door').value) } : {};
}

function prepareCanvas(canvas, ratio) {
  const width = canvas.clientWidth || 600, scale = window.devicePixelRatio || 1;
  canvas.width = width * scale;
  canvas.height = width * ratio * scale;
  canvas.style.height = `${width * ratio}px`;
  const context = canvas.getContext('2d');
  context.scale(scale, scale);
  context.font = '12px system-ui, sans-serif';
  return [context, width, width * ratio];
}

function drawOutline(canvas, result) {
  const [context, width, height] = prepareCanvas(canvas, .75);
  const half = 65, scale = width / (2 * half);
  const angle = -result.rotation_deg * Math.PI / 180;
  const place = ([x, y]) => {
    const east = Math.cos(angle) * x - Math.sin(angle) * y, north = Math.sin(angle) * x + Math.cos(angle) * y;
    return [width / 2 + east * scale, height / 2 - north * scale];
  };
  const outline = () => {
    context.beginPath();
    result.outline.traced.forEach((corner, i) => context[i ? 'lineTo' : 'moveTo'](...place(corner)));
    context.strokeStyle = '#fff'; context.lineWidth = 5; context.stroke();
    context.strokeStyle = '#257de0'; context.lineWidth = 2.5; context.stroke();
  };
  if (!result.photo) return outline();
  const image = new Image();
  image.onload = () => {
    const size = 2 * result.photo_half_width_ft * scale;
    context.drawImage(image, (width - size) / 2, (height - size) / 2, size, size);
    outline();
  };
  image.src = `data:image/jpeg;base64,${result.photo}`;
}

function drawCloud(canvas, result) {
  const [context, width, height] = prepareCanvas(canvas, .75);
  const scale = width / 130, cloud = result.lidar.cloud;
  const low = new THREE.Color(color('--point-low')), high = new THREE.Color(color('--point-high'));
  for (let i = 0; i < cloud.length; i += 3) {
    const share = Math.min(Math.max(cloud[i + 2] / 40, 0), 1);
    context.fillStyle = `#${low.clone().lerp(high, share).getHexString()}`;
    context.fillRect(width / 2 + cloud[i] * scale - 1.5, height / 2 - cloud[i + 1] * scale - 1.5, 3, 3);
  }
}

// A cut through one part of the house, across its ridge.
function drawCut(canvas, result, section) {
  const [context, width, height] = prepareCanvas(canvas, .5);
  const across = section.axis, cloud = result.lidar.cloud;
  const from = across ? section.south : section.west, to = across ? section.north : section.east;
  const low = (across ? section.west : section.south) + 2, high = (across ? section.east : section.north) - 2;
  const start = from - 20, scale = Math.min(width / (to - from + 40), (height - 30) / Math.max(section.ridge_height + 6, 30));
  const left = (width - (to - from + 40) * scale) / 2, base = height - 24;
  context.strokeStyle = color('--line'); context.fillStyle = color('--muted'); context.lineWidth = 1;
  for (let level = 0; level * scale < base; level += 10) {
    context.beginPath(); context.moveTo(36, base - level * scale); context.lineTo(width, base - level * scale); context.stroke();
    context.fillText(`${level} ft`, 4, base - level * scale + 4);
  }
  context.fillStyle = color('--gray');
  for (let i = 0; i < cloud.length; i += 3) {
    const along = cloud[i + 1 - across], position = cloud[i + across];
    if (along > low && along < high && position > start && position < to + 20) {
      context.beginPath(); context.arc(left + (position - start) * scale, base - cloud[i + 2] * scale, 2, 0, 7); context.fill();
    }
  }
  context.beginPath();
  const middle = (low + high) / 2;
  for (let i = 0; i <= 100; i++) {
    const position = from + (to - from) * i / 100;
    const top = across ? roofHeight(section, middle, position) : roofHeight(section, position, middle);
    context[i ? 'lineTo' : 'moveTo'](left + (position - start) * scale, base - top * scale);
  }
  context.strokeStyle = color('--blue'); context.lineWidth = 2; context.stroke();
}

function drawHistogram(canvas, estimate) {
  const [context, width, height] = prepareCanvas(canvas, .5);
  const { edges, before, after } = estimate.histogram, base = height - 42, left = 10;
  const largest = Math.max(...before, ...(estimate.uses_meter ? after : [0])), end = edges.at(-1);
  const x = value => left + value / end * (width - 2 * left);
  const bars = (values, name) => {
    context.fillStyle = color(name);
    values.forEach((value, i) => {
      const tall = value / largest * (base - 34);
      if (tall) context.fillRect(x(edges[i]) + 1, base - tall, x(edges[i + 1]) - x(edges[i]) - 2, tall);
    });
  };
  if (estimate.uses_meter) { bars(after, '--blue'); context.globalAlpha = .65; bars(before, '--gray'); context.globalAlpha = 1; } else bars(before, '--blue');
  context.strokeStyle = color('--line'); context.beginPath(); context.moveTo(left, base); context.lineTo(width - left, base); context.stroke();
  context.fillStyle = color('--muted'); context.textAlign = 'center';
  const step = [100, 200, 250, 500, 1000, 2000].find(size => end / size <= 7) || 5000;
  for (let value = 0; value <= end; value += step) context.fillText(round(value), Math.max(x(value), left + 4), base + 16);
  context.fillText('Heat loss, Btu/h per °F', width / 2, base + 34);
  if (estimate.metered_loss && estimate.metered_loss < end) {
    context.strokeStyle = context.fillStyle = color('--ink'); context.lineWidth = 1.5;
    context.beginPath(); context.moveTo(x(estimate.metered_loss), 16); context.lineTo(x(estimate.metered_loss), base); context.stroke();
    context.textAlign = 'left'; context.fillText('Meter', x(estimate.metered_loss) + 5, 24);
  }
}

function showSteps(result) {
  const { outline, lidar, estimate, sections, place } = result;
  const list = $('steps');
  list.replaceChildren();
  const add = (title, paragraphs, figures = [], legend = []) => {
    const item = element('li'), text = element('div'), figure = element('div');
    text.append(element('h3', `${list.children.length + 1}. ${title}`), ...paragraphs.map(p => element('p', p)));
    for (const [draw, label] of figures) {
      const canvas = element('canvas');
      canvas.setAttribute('role', 'img'); canvas.setAttribute('aria-label', label);
      figure.append(canvas);
      item.draw = [...(item.draw || []), () => draw(canvas)];
    }
    if (legend.length) {
      const row = element('div', undefined, 'legend');
      for (const [name, label] of legend) {
        const entry = element('span'), swatch = element('i');
        swatch.style.background = `var(${name})`;
        entry.append(swatch, label); row.append(entry);
      }
      figure.append(row);
    }
    item.append(text, figure);
    list.append(item);
  };

  add('Find the address', [
    'The Census Bureau’s geocoder places the address along its street.',
    place.is_surveyed
      ? `A public list of address points then gives the exact spot, ${round(place.geocoder_error_ft)} ft away.`
      : 'No surveyed address point was found, so the scan may have chosen a neighbor. Check the photo below.',
  ]);
  add('Find the outline', [
    `Of ${outline.buildings_nearby} buildings nearby, the one at this spot covers ${round(outline.area_ft2)} ft².`,
    `The outline comes from ${outline.sources.join(', ')}, through Overture Maps. The photo is from the federal NAIP program.`,
  ], [[canvas => drawOutline(canvas, result), 'Aerial photo with the outline of the house']]);
  add('Load the laser scan', [
    `An airplane scanned this area with a laser${lidar.year ? ` around ${lidar.year}` : ''} for the US Geological Survey.`,
    `The square around the house holds ${round(lidar.count)} points, about one every ${(1 / Math.sqrt(lidar.points_per_ft2)).toFixed(1)} ft on the roof. The ground around the house varies by ${lidar.ground_range_ft.toFixed(1)} ft.`,
  ], [[canvas => drawCloud(canvas, result), 'Laser points seen from above, colored by height']], [['--point-low', 'Ground'], ['--point-high', '40 ft and higher']]);
  add('Fit walls and roofs', [
    'The outline is divided into rectangles. Each gets the simplest roof that most points lie on, so trees above it are ignored.',
    ...sections.map((s, i) => `${i ? `Part ${i + 1}` : 'Main house'}: ${s.roof} roof. ${percent(s.explained_share)} of the points above it lie on the fitted surface, typically within ${(s.roughness * 12).toFixed(1)} in.`),
    `The walls are assumed to stand ${result.assumptions.overhang_ft} ft inside the edge of the roof.`,
  ], sections.map((s, i) => [canvas => drawCut(canvas, result, s), `Cut through part ${i + 1}, with laser points and fitted roof`]), [['--gray', 'Laser points'], ['--blue', 'Fitted roof']]);
  const platforms = (result.platforms || []).map(item => {
    const isX = item.side === 'west' || item.side === 'east';
    const [length, depth] = isX ? [item.north - item.south, item.east - item.west] : [item.east - item.west, item.north - item.south];
    return `${item.kind === 'deck' ? 'Deck' : 'Porch roof'}: ${round(length)} × ${round(depth)} ft, ${round(item.wall_height)} ft above the ground, from ${item.point_count} points.`;
  });
  const chimneys = (result.chimneys || []).map(item => `Chimney: top ${round(item.height)} ft above the ground, from ${item.point_count} points.`);
  add('Look for porches, decks and chimneys', [
    'Flat groups of points against a wall are decks or porch roofs. A small, isolated group above the roof is a chimney.',
    ...(platforms.length + chimneys.length ? [...platforms, ...chimneys] : ['None were found. Trees can hide them.']),
    'Posts and the width of chimneys are not measured. These parts do not change the heat loss.',
  ]);
  const meter = estimate.uses_meter
    ? `Only ${percent(estimate.agreeing_share)} of the combinations come close to the metered heat loss. The odds favor those, in proportion to how well they fit.`
    : 'No metered heat loss was used, so all combinations count equally.';
  add('Compare with similar homes', [
    `The National Renewable Energy Laboratory publishes a statistical sample of homes in each state. We used ${round(estimate.similar_count)} detached homes ${estimate.similar_homes}, and combined their insulation, windows, air leaks and foundations with the shape of this house in 600 ways.`,
    'The sample treats nearly all wood walls from before 1960 as empty. We assumed that half have been filled since.',
    meter,
  ], [[canvas => drawHistogram(canvas, estimate), 'Heat loss of the 240 combinations']],
  estimate.uses_meter ? [['--gray', 'All combinations'], ['--blue', 'Weighted by the meter']] : []);
  add('What this cannot see', [
    'Insulation, window types and basements are odds from similar homes. The places of the windows are only an illustration. Looking in the attic, and removing an outlet cover on an outside wall, tells more than any scan.',
    result.assumptions.overhang_ft === 1 ? 'The walls could stand closer to the edge of the roof, or farther from it. A photo settles that.' : 'The overhang of the roof was set by hand.',
    'Stories are inferred from the height of the walls. Dormers, and anything newer than the laser scan, are missing. A porch, deck or chimney under a tree can be missed.',
  ]);
}

function drawSteps() { for (const item of $('steps').children) for (const draw of item.draw || []) draw(); }

function selectTab(name) {
  for (const tab of ['house', 'costs', 'photos', 'steps']) {
    $(`tab-${tab}`).setAttribute('aria-selected', tab === name);
    $(`panel-${tab}`).hidden = tab !== name;
  }
  if (name === 'steps') drawSteps();
  if (name === 'photos') panel?.redraw();
}
$('tab-house').onclick = () => selectTab('house');
$('tab-costs').onclick = () => selectTab('costs');
$('cost-form').onsubmit = event => event.preventDefault();
$('tab-photos').onclick = () => selectTab('photos');
$('tab-steps').onclick = () => selectTab('steps');
let resizing;
window.addEventListener('resize', () => { clearTimeout(resizing); resizing = setTimeout(() => { if (!$('panel-steps').hidden) drawSteps(); }, 150); });

function show(result) {
  current = result;
  panel?.show(result, state);
  $('result').hidden = false;
  $('place').textContent = result.address;
  const warnings = [];
  if (!result.place.is_surveyed) warnings.push('This address has no surveyed point, so the scan may show a neighbor’s house. Check the outline in “How it was made”.');
  if (!result.is_good_fit) warnings.push(`Only ${percent(result.fit_share)} of the laser points lie on the fitted roofs. This house is too complex, or too hidden by trees, for the simple shapes used here. Treat the model and its heat loss as a rough guess.`);
  $('warning').hidden = !warnings.length;
  $('warning').textContent = warnings.join(' ');
  selectTab('house');
  showCosts(result);
  showHouse(result);
  showFacts(result);
  showSteps(result);
  buildView(result);
}

function setStatus(text, isError = false) {
  $('status').textContent = text;
  $('status').className = isError ? 'error' : '';
}

let running = false;
async function runScan(values) {
  const reply = await fetch('/api/scan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
  const started = await reply.json();
  if (!reply.ok) throw new Error(started.error);
  for (;;) {
    await new Promise(resolve => setTimeout(resolve, 300));
    const job = await (await fetch(`/api/scan/${started.id}`)).json();
    if (job.error) throw new Error(job.error);
    if (job.result) return job.result;
    setStatus(`${job.status}…`);
  }
}

// The house on screen, and what the user entered and marked for it.
let state = null, current = null;
const panel = saved ? null : createPanel(update);

async function update() {
  const isKept = await saveState(state, current);
  startScan(state, isKept ? '' : 'The model is up to date, but this browser could not keep your entries. They will be gone after a reload.');
}
$('facts').onsubmit = event => { event.preventDefault(); readFacts(); update(); };

function download(text, type, name) {
  const link = element('a');
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}
$('save-building').onclick = () => download(current.building_toml, 'application/toml', 'building.toml');

$('save-page').onclick = async () => {
  try {
    const page = await (await fetch('/')).text();
    const data = JSON.stringify(current).replaceAll('<', '\\u003c');
    const marker = '<script type="application/json" id="data">null</' + 'script>';
    if (!page.includes(marker)) throw new Error();
    download(page.replace(marker, () => marker.replace('null', () => data)), 'text/html', 'house.html');
    setStatus('Saved. The page contains the address and any photos, so take care where you share it.');
  } catch { setStatus('The page could not be saved. Is the dashboard still running?', true); }
};

async function startScan(given = null, message = '') {
  if (running) return;
  running = true;
  const number = id => $(id).value.trim() ? Number($(id).value) : null;
  $('go').disabled = true;
  $('panel-photos').inert = $('facts').inert = $('sections').inert = true;
  setStatus('Starting');
  try {
    const year = number('year'), values = { address: given ? current.address : $('address').value, meter: number('meter') };
    let used = given, result = current;
    if (!used) {
      result = await runScan({ ...values, building: { year_built: year } });
      // This address may have entries and photos from an earlier visit.
      used = await loadState(result);
    }
    if (given || used.isSaved) result = await runScan({ ...values, building: createBuilding(used, result, year), overhang: used.overhang });
    state = used;
    result.wall_photos = listTextures(state);
    setStatus(message);
    show(result);
  } catch (error) {
    setStatus(error instanceof TypeError ? 'The dashboard is not running. Start it with: python -m homescan.server' : error.message, true);
  } finally {
    $('go').disabled = false;
    $('panel-photos').inert = $('facts').inert = $('sections').inert = false;
    running = false;
  }
}
$('form').onsubmit = event => { event.preventDefault(); startScan(); };

if (saved) {
  $('form').hidden = $('tab-photos').hidden = $('save-page').hidden = true;
  show(saved);
}
