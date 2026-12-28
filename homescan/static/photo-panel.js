// The tab where photos of the walls are lined up with the model and their windows and doors are marked.
// Photos stay in this browser. Only the positions and sizes of the marks go to the dashboard's own server.
import { findOpenings } from 'building';
import { computeVisibleShare, findCamera, fromAlong, guessCamera, insetWall, listCorners, project, straighten, toAlong, toHouse, wallTop } from 'photo';

const $ = id => document.getElementById(id);
const PIXELS_PER_FOOT = 24, MAX_PHOTO_SIDE = 2000, MARGIN = .12;
const COLORS = { window: '#ffd21f', door: '#ff6fae' };
const inches = feet => Math.round(feet * 12);

// Keeps the work of each address in the browser's own database.
const store = {
  open: () => new Promise((resolve, reject) => {
    const request = indexedDB.open('homescan', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('photos');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  }),
  async run(mode, action) {
    const database = await this.open();
    return new Promise((resolve, reject) => {
      const transaction = database.transaction('photos', mode), request = action(transaction.objectStore('photos'));
      transaction.oncomplete = () => { database.close(); resolve(request.result); };
      transaction.onerror = transaction.onabort = () => { database.close(); reject(transaction.error); };
    });
  },
};

const loadImage = source => new Promise((resolve, reject) => {
  const image = new Image();
  image.onload = () => resolve(image);
  image.onerror = () => reject(new Error('unreadable'));
  image.src = source;
});

const keyOf = wall => `${wall.section}-${wall.side}`;
const newState = result => ({ photos: [], walls: {}, overhang: result.assumptions.overhang_ft, zones: result.sections.map(() => ({})), house: {} });

// What the user added to a house: pictures with their marked corners, windows and doors of the walls, and facts about
// each part, in the form that createBuilding expects.
export async function loadState(result) {
  let saved;
  try { saved = await store.run('readonly', table => table.get(result.address)); } catch { /* Nothing was kept. */ }
  // Marks belong to the model only while the shape of the house stays the same.
  const shape = describeShape(result);
  return saved?.shape === shape ? { ...newState(result), ...saved, isSaved: true } : newState(result);
}
export async function saveState(state, result) {
  state.shape = describeShape(result);
  try { await store.run('readwrite', table => table.put(state, result.address)); return true; } catch { return false; }
}
const describeShape = result => result.sections.map(s => [s.west, s.south, s.north, s.reference_height].map(Math.round).join()).join(';');

export const listTextures = state => Object.fromEntries(Object.entries(state.walls).filter(([, wall]) => wall.texture).map(([key, wall]) => [key, wall.texture]));

export function createPanel(onChange) {
  let result, state = null, photo = null, image = null, wall = null, straight = null, selected = -1, drag = null, lastSize = null;
  let openings = [];

  const say = text => { $('photo-status').textContent = text; };
  const sizeOf = () => [image.width, image.height];
  const getWalls = () => result.walls.map(item => insetWall(item, result.sections[item.section], state.overhang - result.assumptions.overhang_ft));
  const getOthers = item => result.sections.filter((_, i) => i !== item.section);
  const getMainWall = () => getWalls().find(item => keyOf(item) === photo.mainWall);
  const getCorners = () => { const main = getMainWall(); return listCorners(result.sections[main.section], main); };

  const save = () => saveState(state, result);

  // For walls that no photo shows, the user can say what is on them.
  function listOtherWalls() {
    $('other-walls').replaceChildren(...result.walls.filter(item => !state.walls[keyOf(item)]?.photo).map(item => {
      const key = keyOf(item), entry = state.walls[key], row = document.createElement('div');
      const choice = document.createElement('select'), sizes = document.createElement('span');
      choice.append(new Option('Not known', ''), new Option('No windows', 'none'), new Option('Same windows as the opposite wall', 'opposite'), new Option('Windows of one size', 'size'));
      choice.value = entry?.like || '';
      choice.setAttribute('aria-label', item.label);
      const create = (label, value, max) => {
        const box = document.createElement('label'), input = document.createElement('input');
        Object.assign(input, { type: 'number', min: 1, max, required: true, value });
        box.append(label, input);
        sizes.append(box);
        return input;
      };
      const count = create('Number', entry?.count ?? 1, 40);
      const width = create('Width, in.', inches(entry?.width ?? 2.5), 240), height = create('Height, in.', inches(entry?.height ?? 5), 120);
      const glazing = document.createElement('select');
      glazing.append(new Option('Glass like the others', ''), new Option('Single pane', 'single'), new Option('Double pane', 'double'), new Option('Double pane, low-E', 'double_low_e'));
      glazing.value = entry?.glazing || '';
      glazing.setAttribute('aria-label', `Glass of ${item.label}`);
      sizes.append(glazing);
      row.onchange = () => {
        sizes.hidden = choice.value !== 'size';
        if (choice.value === 'opposite' && !findOpenings({ ...state.walls, [key]: { like: 'opposite' } }, item)) say('The opposite wall has no marks yet, so this wall stays unknown until it does.');
        if (!choice.value) delete state.walls[key];
        else if (choice.value !== 'size') state.walls[key] = { like: choice.value };
        else if ([count, width, height].every(input => input.reportValidity())) state.walls[key] = { like: 'size', count: Number(count.value), width: width.value / 12, height: height.value / 12, glazing: glazing.value };
        save();
      };
      sizes.hidden = choice.value !== 'size';
      const name = document.createElement('b');
      name.textContent = item.label;
      row.append(name, choice, sizes);
      return row;
    }));
  }

  function listPhotos() {
    $('photo-list').replaceChildren(...state.photos.map((item, i) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = `Photo ${i + 1}`;
      button.setAttribute('aria-pressed', item === photo);
      button.onclick = () => openPhoto(item);
      return button;
    }));
  }

  async function openPhoto(item) {
    photo = item; wall = straight = null;
    image = await loadImage(item.source);
    $('photo-main').value = item.mainWall;
    say('');
    listPhotos();
    update();
  }

  async function readFile(file) {
    if (!file) return;
    const url = URL.createObjectURL(file);
    try {
      const original = await loadImage(url);
      // Drawing the photo anew also drops the location that phones store in it.
      const scale = Math.min(1, MAX_PHOTO_SIDE / Math.max(original.naturalWidth, original.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(original.naturalWidth * scale);
      canvas.height = Math.round(original.naturalHeight * scale);
      canvas.getContext('2d').drawImage(original, 0, 0, canvas.width, canvas.height);
      const used = state.photos.map(item => item.mainWall);
      const free = result.walls.map(keyOf).find(key => !used.includes(key)) || keyOf(result.walls[0]);
      const item = { id: crypto.randomUUID(), source: canvas.toDataURL('image/jpeg', .88), mainWall: free, marks: {}, camera: null };
      state.photos.push(item);
      await openPhoto(item);
      save();
    } catch {
      say('This browser cannot read that file. Save the photo as JPEG and try again.');
    } finally {
      URL.revokeObjectURL(url);
      $('photo-file').value = '';
    }
  }

  function fit() {
    const corners = getCorners(), marks = Object.entries(photo.marks).map(([name, place]) => [corners[name], place]);
    if (marks.length < 3) { photo.camera = null; return; }
    const main = getMainWall();
    const starts = [-45, -20, 0, 20, 45].map(sideways => guessCamera(main, 45, sideways));
    if (photo.camera) starts.push(photo.camera);
    const found = findCamera(marks, sizeOf(), starts);
    photo.camera = found.camera;
    photo.miss = found.miss;
  }

  function update() {
    listOtherWalls();
    $('photo-editor').hidden = !photo;
    if (!photo) return;
    $('photo-overhang').value = state.overhang;
    listWalls();
    $('photo-mark').hidden = !straight;
    drawPhoto();
    if (straight) drawWall();
  }

  function listWalls() {
    const count = Object.keys(photo.marks).length;
    $('photo-fit').textContent = count < 3
      ? `${count} of at least 3 corners placed.`
      : `The ${count} corners fit the laser scan within about ${Math.max(1, Math.round(photo.miss * 12))} in.${photo.miss > 1 ? ' That is a lot. A circle may be on the wrong corner, or the photo may show another wall.' : ''}`;
    const seen = photo.camera ? getWalls().filter(item => computeVisibleShare(photo.camera, sizeOf(), item) > .3) : [];
    $('photo-walls').hidden = !seen.length;
    $('wall-list').replaceChildren(...seen.map(item => {
      const known = state.walls[keyOf(item)], entry = known?.photo ? known : null, button = document.createElement('button'), detail = document.createElement('span');
      button.type = 'button';
      button.setAttribute('aria-pressed', wall !== null && keyOf(item) === keyOf(wall));
      const number = kind => entry.openings.filter(opening => opening.kind === kind).length;
      detail.textContent = entry ? `${number('window')} windows, ${number('door')} doors${entry.photo === photo.id ? '' : ', from another photo'}` : 'Not marked yet';
      button.append(item.label, detail);
      button.onclick = () => openWall(item);
      return button;
    }));
  }

  function openWall(item) {
    wall = item;
    openings = structuredClone(state.walls[keyOf(item)]?.openings || []);
    straight = straighten(image, wall, photo.camera, PIXELS_PER_FOOT, getOthers(wall));
    selected = -1;
    $('mark-title').textContent = `${item.label}: ${Math.round(item.width)} ft wide`;
    $('wall-remove').hidden = !state.walls[keyOf(item)];
    update();
    $('photo-mark').scrollIntoView({ block: 'start' });
  }

  function prepare(canvas, ratio, maxHeight) {
    const available = canvas.parentElement.clientWidth, width = Math.min(available, maxHeight / ratio);
    const scale = window.devicePixelRatio || 1;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${width * ratio}px`;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(width * ratio * scale);
    const context = canvas.getContext('2d');
    context.scale(scale, scale);
    return [context, width];
  }

  // The photo has a margin, because a corner may lie outside the picture.
  const photoScale = width => width / (image.width * (1 + 2 * MARGIN));
  const toScreen = ([x, y], scale) => [(x + MARGIN * image.width) * scale, (y + MARGIN * image.width) * scale];
  const fromScreen = ([x, y], scale) => [x / scale - MARGIN * image.width, y / scale - MARGIN * image.width];
  const getCamera = () => photo.camera || guessCamera(getMainWall());

  // Where each circle is: at its mark, or where the model expects that corner.
  function placeHandles() {
    const camera = getCamera(), handles = {};
    for (const [name, point] of Object.entries(getCorners())) {
      const place = photo.marks[name] || project(camera, sizeOf(), point);
      if (!place) continue;
      const limit = MARGIN * image.width * .9;
      handles[name] = [Math.min(Math.max(place[0], -limit), image.width + limit), Math.min(Math.max(place[1], -limit), image.height + limit)];
    }
    return handles;
  }

  function drawPhoto() {
    const canvas = $('photo-canvas');
    const [context, width] = prepare(canvas, (image.height + 2 * MARGIN * image.width) / (image.width * (1 + 2 * MARGIN)), window.innerHeight * .75);
    const scale = photoScale(width), camera = getCamera();
    canvas.scaleOfPhoto = scale;
    context.drawImage(image, ...toScreen([0, 0], scale), image.width * scale, image.height * scale);
    const trace = (points, shade, thickness) => {
      const places = points.map(point => project(camera, sizeOf(), point));
      if (places.includes(null)) return;
      context.beginPath();
      places.forEach((place, i) => context[i ? 'lineTo' : 'moveTo'](...toScreen(place, scale)));
      context.strokeStyle = 'rgba(255,255,255,.8)'; context.lineWidth = thickness + 2; context.stroke();
      context.strokeStyle = shade; context.lineWidth = thickness; context.stroke();
    };
    result.sections.forEach((section, i) => {
      if (!photo.camera && i !== getMainWall().section) return;
      const corners = listCorners(section, getWalls().find(item => item.section === i));
      const at = name => corners[name], ends = Object.keys(corners).filter(name => name.startsWith('ridge-'));
      trace([at('eave-west-south'), at('eave-east-south'), at('eave-east-north'), at('eave-west-north'), at('eave-west-south')], '#257de0', 1.5);
      if (ends.length) trace(ends.map(at), '#257de0', 1.5);
      for (const end of ends) {
        const side = end.slice(6), pair = side === 'south' || side === 'north' ? [`eave-west-${side}`, `eave-east-${side}`] : [`eave-${side}-south`, `eave-${side}-north`];
        trace([at(pair[0]), at(end), at(pair[1])], '#257de0', 1.5);
      }
    });
    const main = getMainWall();
    trace([[0, 0], ...main.profile, [main.width, 0], [0, 0]].map(point => toHouse(main, point)), '#e0457d', 1.5);

    const handles = placeHandles();
    canvas.handles = Object.fromEntries(Object.entries(handles).map(([name, place]) => [name, toScreen(place, scale)]));
    for (const [name, place] of Object.entries(handles)) {
      const [x, y] = toScreen(place, scale), isPlaced = name in photo.marks;
      context.beginPath(); context.arc(x, y, isPlaced ? 10 : 7, 0, 7);
      context.fillStyle = isPlaced ? 'rgba(37,125,224,.25)' : 'rgba(255,255,255,.75)'; context.fill();
      context.strokeStyle = '#fff'; context.lineWidth = 4; context.stroke();
      context.strokeStyle = isPlaced ? '#0b4fa3' : '#5c6166'; context.lineWidth = 2; context.stroke();
    }
    if (!drag?.corner) return;
    // A magnifier shows what the finger covers.
    const place = handles[drag.corner], [x] = toScreen(place, scale);
    const size = 150, zoom = 4, left = x < width / 2 ? width - size - 8 : 8, from = size / zoom / scale;
    context.save();
    context.beginPath(); context.rect(left, 8, size, size); context.clip();
    context.fillStyle = '#222'; context.fillRect(left, 8, size, size);
    context.drawImage(image, left - (place[0] - from / 2) * scale * zoom, 8 - (place[1] - from / 2) * scale * zoom, image.width * scale * zoom, image.height * scale * zoom);
    context.strokeStyle = '#ff2d55'; context.lineWidth = 1;
    context.beginPath(); context.moveTo(left + size / 2, 8); context.lineTo(left + size / 2, 8 + size);
    context.moveTo(left, 8 + size / 2); context.lineTo(left + size, 8 + size / 2); context.stroke();
    context.restore();
  }

  function drawWall() {
    const canvas = $('wall-canvas'), top = wallTop(wall);
    const [context, width] = prepare(canvas, top / wall.width, window.innerHeight * .75);
    const scale = width / wall.width;
    canvas.scaleOfWall = scale;
    context.drawImage(straight, 0, 0, width, top * scale);
    context.beginPath();
    wall.profile.forEach(([x, y], i) => context[i ? 'lineTo' : 'moveTo'](x * scale, (top - y) * scale));
    context.strokeStyle = '#257de0'; context.lineWidth = 2; context.stroke();
    openings.forEach((opening, i) => {
      const x = (fromAlong(wall, opening.along) - opening.width / 2) * scale, y = (top - opening.bottom - opening.height) * scale;
      context.lineWidth = i === selected ? 7 : 5; context.strokeStyle = i === selected ? '#fff' : '#111';
      context.strokeRect(x, y, opening.width * scale, opening.height * scale);
      context.lineWidth = 2.5; context.strokeStyle = COLORS[opening.kind];
      context.strokeRect(x, y, opening.width * scale, opening.height * scale);
    });
    const opening = openings[selected], count = kind => openings.filter(item => item.kind === kind).length;
    $('mark-note').textContent = opening
      ? `Selected ${opening.kind}: ${inches(opening.width)} by ${inches(opening.height)} in., ${inches(opening.bottom)} in. above the ground.`
      : `${count('window')} windows and ${count('door')} doors marked.`;
    $('mark-delete').disabled = !opening;
  }

  const position = event => {
    const box = event.target.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  };

  const photoCanvas = $('photo-canvas'), wallCanvas = $('wall-canvas');
  photoCanvas.onpointerdown = event => {
    const [x, y] = position(event), scale = photoCanvas.scaleOfPhoto;
    const near = Object.entries(placeHandles()).map(([name, place]) => {
      const [a, b] = toScreen(place, scale);
      return { name, offset: [a - x, b - y], distance: Math.hypot(a - x, b - y) };
    }).sort((a, b) => a.distance - b.distance)[0];
    if (!near || near.distance > 35) return;
    drag = { corner: near.name, offset: near.offset, hasMoved: false };
    photoCanvas.setPointerCapture(event.pointerId);
    drawPhoto();
  };
  photoCanvas.onpointermove = event => {
    if (!drag?.corner) return;
    const [x, y] = position(event);
    photo.marks[drag.corner] = fromScreen([x + drag.offset[0], y + drag.offset[1]], photoCanvas.scaleOfPhoto);
    drag.hasMoved = true;
    drawPhoto();
  };
  photoCanvas.onpointerup = photoCanvas.onpointercancel = () => {
    if (!drag?.corner) return;
    // A click on a placed circle lets go of it.
    if (!drag.hasMoved) delete photo.marks[drag.corner];
    drag = null;
    wall = straight = null;
    fit();
    update();
    save();
  };

  const wallPoint = event => {
    const [x, y] = position(event), scale = wallCanvas.scaleOfWall;
    return [Math.min(Math.max(x / scale, 0), wall.width), Math.min(Math.max(wallTop(wall) - y / scale, 0), wallTop(wall))];
  };
  const makeOpening = ([x0, y0], [x1, y1]) => ({
    kind: document.querySelector('input[name=mark-kind]:checked').value,
    along: toAlong(wall, (x0 + x1) / 2), bottom: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0),
  });
  wallCanvas.onpointerdown = event => {
    drag = { start: wallPoint(event) };
    wallCanvas.setPointerCapture(event.pointerId);
  };
  wallCanvas.onpointermove = event => {
    if (!drag?.start) return;
    const opening = makeOpening(drag.start, wallPoint(event));
    if (drag.index === undefined && Math.max(opening.width, opening.height) < .7) return;
    drag.index ??= openings.length;
    openings[drag.index] = opening;
    selected = drag.index;
    drawWall();
  };
  wallCanvas.onpointerup = event => {
    if (!drag?.start) return;
    const [x, y] = drag.start;
    if (drag.index === undefined) {
      selected = openings.findIndex(o => Math.abs(fromAlong(wall, o.along) - x) < o.width / 2 && y > o.bottom && y < o.bottom + o.height);
      const kind = document.querySelector('input[name=mark-kind]:checked').value;
      // A click on bare wall repeats the last size, because most windows of a house are alike.
      if (selected < 0 && lastSize?.kind === kind) {
        const { width, height } = lastSize;
        openings.push({ kind, along: toAlong(wall, x), bottom: Math.max(y - height / 2, 0), width, height });
        selected = openings.length - 1;
      }
    } else if (Math.min(openings[drag.index].width, openings[drag.index].height) < .7) {
      openings.splice(drag.index, 1);
      selected = -1;
    }
    if (selected >= 0) lastSize = { ...openings[selected] };
    drag = null;
    drawWall();
  };
  wallCanvas.onpointercancel = () => {
    if (drag?.index !== undefined) openings.splice(drag.index, 1);
    drag = null; selected = -1; drawWall();
  };

  const removeSelected = () => { if (selected >= 0) { openings.splice(selected, 1); selected = -1; drawWall(); } };
  $('mark-delete').onclick = removeSelected;
  wallCanvas.onkeydown = event => { if (event.key === 'Delete' || event.key === 'Backspace') { event.preventDefault(); removeSelected(); } };
  $('photo-file').onchange = event => readFile(event.target.files[0]);
  $('photo-main').onchange = event => {
    Object.assign(photo, { mainWall: event.target.value, marks: {}, camera: null });
    wall = straight = null;
    update();
  };
  $('photo-overhang').onchange = event => {
    if (!event.target.checkValidity() || event.target.value === '') return;
    state.overhang = Number(event.target.value);
    wall = straight = null;
    fit();
    update();
    save();
  };
  $('wall-save').onclick = () => {
    state.walls[keyOf(wall)] = { photo: photo.id, openings, texture: straight.toDataURL('image/jpeg', .85) };
    wall = straight = null;
    say('Marks kept. Choose another wall, or update the model.');
    update();
    save();
    $('photo-walls').scrollIntoView({ block: 'nearest' });
  };
  $('wall-remove').onclick = () => { delete state.walls[keyOf(wall)]; wall = straight = null; update(); save(); };
  $('photo-apply').onclick = async () => {
    // The straightened photos follow the walls, which move with the overhang.
    for (const item of getWalls()) {
      const entry = state.walls[keyOf(item)], source = state.photos.find(one => one.id === entry?.photo);
      if (source?.camera) entry.texture = straighten(await loadImage(source.source), item, source.camera, PIXELS_PER_FOOT, getOthers(item)).toDataURL('image/jpeg', .85);
    }
    onChange();
  };
  $('photo-remove').onclick = () => {
    state.photos = state.photos.filter(item => item !== photo);
    for (const [key, entry] of Object.entries(state.walls)) if (entry.photo === photo.id) delete state.walls[key];
    photo = image = wall = straight = null;
    say('Photo removed. Update the model to see the change.');
    listPhotos();
    update();
    save();
  };
  window.addEventListener('resize', () => { if (!$('panel-photos').hidden) update(); });

  return {
    show(newResult, newState) {
      result = newResult; state = newState; photo = image = wall = straight = null;
      $('photo-main').replaceChildren(...result.walls.map(item => new Option(item.label, keyOf(item))));
      say('');
      listPhotos();
      update();
    },
    redraw: () => { if (photo) update(); },
  };
}
