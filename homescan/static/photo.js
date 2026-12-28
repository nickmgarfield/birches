// Finds where a photo was taken from the corners of the roof, whose places are known from the laser scan. Any wall in
// the photo can then be seen straight on and measured. Positions are in feet along the axes of the house, z up.

// The same roof shapes as compute_height in shape.py.
export function roofHeight(section, x, y) {
  const { west, east, south, north, axis, slope, ridge_offset: offset, reference_height: height } = section;
  if (section.roof === 'flat') return height;
  if (section.roof === 'hip') return height + slope * Math.max(Math.min(x - west, east - x, y - south, north - y), 0);
  const along = axis === 0 ? x - (west + east) / 2 : y - (south + north) / 2;
  return section.roof === 'shed' ? height + slope * along : height - slope * Math.abs(along - offset);
}

const isX = side => side === 'west' || side === 'east';
// Positions along the wall grow to the left when seen from the north and the west.
const isMirrored = side => side === 'north' || side === 'west';
export const toAlong = (wall, x) => isMirrored(wall.side) ? wall.end - x : wall.start + x;
export const fromAlong = (wall, along) => isMirrored(wall.side) ? wall.end - along : along - wall.start;
export const wallTop = wall => Math.max(...wall.profile.map(point => point[1]));
export const toHouse = (wall, [x, z]) => isX(wall.side) ? [wall.line, toAlong(wall, x), z] : [toAlong(wall, x), wall.line, z];
const outward = side => side === 'east' || side === 'north' ? 1 : -1;

// Moves a wall inward, away from the edge of the roof.
export function insetWall(wall, section, change) {
  if (!change) return wall;
  const moved = { ...wall, line: wall.line - outward(wall.side) * change, start: wall.start + change, end: wall.end - change };
  moved.width = moved.end - moved.start;
  moved.profile = wall.profile.map(([x], i) => {
    const place = i === 0 ? 0 : i === wall.profile.length - 1 ? moved.width : fromAlong(moved, toAlong(wall, x));
    const [a, b] = toHouse(moved, [place, 0]);
    return [place, roofHeight(section, a, b)];
  });
  return moved;
}

// Corners that can be marked on a photo that mainly shows one wall.
export function listCorners(section, wall) {
  const corners = {};
  for (const x of ['west', 'east']) for (const y of ['south', 'north']) {
    corners[`eave-${x}-${y}`] = [section[x], section[y], roofHeight(section, section[x], section[y])];
  }
  if (section.roof === 'gable') {
    const middle = (section.axis === 0 ? section.west + section.east : section.south + section.north) / 2 + section.ridge_offset;
    for (const end of section.axis === 0 ? ['south', 'north'] : ['west', 'east']) {
      const [x, y] = section.axis === 0 ? [middle, section[end]] : [section[end], middle];
      corners[`ridge-${end}`] = [x, y, roofHeight(section, x, y)];
    }
  }
  corners['foot-left'] = toHouse(wall, [0, 0]);
  corners['foot-right'] = toHouse(wall, [wall.width, 0]);
  return corners;
}

// A camera is [x, y, z, heading, tilt, roll, log of the focal length as a share of the longer side of the photo].
// Returns the place in the photo, or null for points behind the camera.
export function project(camera, size, [x, y, z]) {
  const [cx, cy, cz, heading, tilt, roll, zoom] = camera;
  const dx = x - cx, dy = y - cy, dz = z - cz;
  const ahead = Math.cos(heading) * dx + Math.sin(heading) * dy, right = Math.sin(heading) * dx - Math.cos(heading) * dy;
  const depth = Math.cos(tilt) * ahead + Math.sin(tilt) * dz, up = Math.cos(tilt) * dz - Math.sin(tilt) * ahead;
  if (depth < .5) return null;
  const focal = Math.exp(zoom) * Math.max(...size) / depth;
  return [
    size[0] / 2 + focal * (Math.cos(roll) * right + Math.sin(roll) * up),
    size[1] / 2 - focal * (Math.cos(roll) * up - Math.sin(roll) * right),
  ];
}

// The main cameras of phones have a focal length near 25 mm in 35 mm terms.
const USUAL_ZOOM = Math.log(.72);

// A guess: standing some way in front of the wall.
export function guessCamera(wall, distance = 50, sideways = 0) {
  const [x, y] = toHouse(wall, [wall.width / 2, 0]), out = outward(wall.side), height = wallTop(wall) * .5;
  const position = isX(wall.side) ? [x + out * distance, y + sideways] : [x + sideways, y + out * distance];
  const heading = Math.atan2(y - position[1], x - position[0]);
  return [...position, 5.5, heading, Math.atan2(height - 5.5, Math.hypot(distance, sideways)), 0, USUAL_ZOOM];
}

// Solves a small linear system by elimination with pivoting.
function solve(matrix, values) {
  const n = values.length, rows = matrix.map((row, i) => [...row, values[i]]);
  for (let i = 0; i < n; i++) {
    let best = i;
    for (let j = i + 1; j < n; j++) if (Math.abs(rows[j][i]) > Math.abs(rows[best][i])) best = j;
    if (Math.abs(rows[best][i]) < 1e-14) return null;
    [rows[i], rows[best]] = [rows[best], rows[i]];
    for (let j = 0; j < n; j++) {
      if (j === i) continue;
      const factor = rows[j][i] / rows[i][i];
      for (let k = i; k <= n; k++) rows[j][k] -= factor * rows[i][k];
    }
  }
  return rows.map((row, i) => row[n] / row[i]);
}

// Finds the camera that puts the corners at their marks. Marks are pairs of a point of the house and its place in the
// photo. With only three marks, the usual lens and eye height of a person settle what the marks leave open.
export function findCamera(marks, size, starts) {
  const scale = .003 * Math.max(...size);
  const compute = camera => {
    const errors = [(camera[6] - USUAL_ZOOM) / .12, (camera[2] - 5) / 3, camera[5] / .06];
    for (const [point, place] of marks) {
      const seen = project(camera, size, point);
      errors.push(...(seen ? [(seen[0] - place[0]) / scale, (seen[1] - place[1]) / scale] : [1e4, 1e4]));
    }
    return errors;
  };
  const total = errors => errors.reduce((sum, value) => sum + value * value, 0);
  let best = null;
  for (const start of starts) {
    let camera = [...start], errors = compute(camera), cost = total(errors), damping = 1e-2;
    for (let round = 0; round < 80 && damping < 1e9; round++) {
      const slopes = camera.map((value, i) => {
        const step = i < 3 ? 1e-4 : 1e-6, moved = [...camera];
        moved[i] += step;
        return compute(moved).map((error, k) => (error - errors[k]) / step);
      });
      const square = slopes.map(a => slopes.map(b => a.reduce((sum, value, k) => sum + value * b[k], 0)));
      const gradient = slopes.map(a => -a.reduce((sum, value, k) => sum + value * errors[k], 0));
      const change = solve(square.map((row, i) => row.map((value, j) => i === j ? value * (1 + damping) + 1e-12 : value)), gradient);
      const next = change && camera.map((value, i) => value + change[i]);
      const nextErrors = next && compute(next), nextCost = next ? total(nextErrors) : Infinity;
      if (nextCost < cost) {
        const isDone = cost - nextCost < 1e-9 * cost;
        [camera, errors, cost, damping] = [next, nextErrors, nextCost, damping / 5];
        if (isDone) break;
      } else damping *= 4;
    }
    if (!best || cost < best.cost) best = { camera, cost };
  }
  // The typical miss, in feet at the distance of each corner.
  const misses = marks.map(([point, place]) => {
    const seen = project(best.camera, size, point);
    if (!seen) return Infinity;
    const distance = Math.hypot(...point.map((value, i) => value - best.camera[i]));
    return Math.hypot(seen[0] - place[0], seen[1] - place[1]) / (Math.exp(best.camera[6]) * Math.max(...size)) * distance;
  });
  return { camera: best.camera, miss: Math.sqrt(misses.reduce((sum, value) => sum + value * value, 0) / misses.length) };
}

// The share of a wall that is inside the photo, or 0 if the photo was taken from behind it or along it.
export function computeVisibleShare(camera, size, wall) {
  const [x, y] = toHouse(wall, [0, 0]);
  const away = outward(wall.side) * (isX(wall.side) ? camera[0] - x : camera[1] - y);
  if (away < 4) return 0;
  let count = 0;
  for (let i = 0; i < 12; i++) for (let j = 0; j < 12; j++) {
    const place = project(camera, size, toHouse(wall, [(i + .5) / 12 * wall.width, (j + .5) / 12 * wallTop(wall)]));
    if (place && place[0] >= 0 && place[1] >= 0 && place[0] < size[0] && place[1] < size[1]) count++;
  }
  return count / 144;
}

// Tells whether another part of the house stands between the camera and a point.
export function isHidden(camera, point, others) {
  const change = [0, 1, 2].map(i => point[i] - camera[i]), distance = Math.hypot(...change);
  return others.some(section => {
    // The part of the line of sight that lies above the section, then steps along it.
    let from = 0, to = 1 - .3 / distance;
    for (const [i, low, high] of [[0, section.west, section.east], [1, section.south, section.north]]) {
      if (Math.abs(change[i]) < 1e-9) { if (camera[i] < low || camera[i] > high) return false; continue; }
      const a = (low - camera[i]) / change[i], b = (high - camera[i]) / change[i];
      from = Math.max(from, Math.min(a, b)); to = Math.min(to, Math.max(a, b));
    }
    if (from >= to) return false;
    const count = Math.max(2, Math.ceil((to - from) * distance));
    for (let i = 0; i <= count; i++) {
      const [x, y, z] = change.map((value, k) => camera[k] + value * (from + (to - from) * i / count));
      if (z < roofHeight(section, x, y)) return true;
    }
    return false;
  });
}

// Draws the wall as seen straight on. Other parts of the house that hide it are left out.
export function straighten(image, wall, camera, pixelsPerFoot, others = []) {
  const width = Math.round(wall.width * pixelsPerFoot), height = Math.round(wallTop(wall) * pixelsPerFoot);
  const source = document.createElement('canvas'), size = [image.width, image.height];
  [source.width, source.height] = size;
  const context = source.getContext('2d', { willReadFrequently: true });
  context.drawImage(image, 0, 0);
  const pixels = context.getImageData(0, 0, ...size).data;
  const canvas = document.createElement('canvas');
  canvas.width = width; canvas.height = height;
  const target = canvas.getContext('2d'), output = target.createImageData(width, height);
  const block = 4, columns = Math.ceil(width / block), hidden = new Uint8Array(columns * Math.ceil(height / block));
  if (others.length) for (let i = 0; i < hidden.length; i++) {
    const x = (i % columns + .5) * block, y = (Math.floor(i / columns) + .5) * block;
    hidden[i] = isHidden(camera, toHouse(wall, [x / pixelsPerFoot, (height - y) / pixelsPerFoot]), others);
  }
  for (let row = 0; row < height; row++) for (let column = 0; column < width; column++) {
    const isOpen = !hidden[Math.floor(row / block) * columns + Math.floor(column / block)];
    const place = isOpen && project(camera, size, toHouse(wall, [(column + .5) / pixelsPerFoot, (height - row - .5) / pixelsPerFoot]));
    const at = (row * width + column) * 4, x = place ? place[0] - .5 : -1, y = place ? place[1] - .5 : -1;
    const left = Math.floor(x), top = Math.floor(y);
    output.data[at + 3] = 255;
    for (let channel = 0; channel < 3; channel++) {
      // Parts of the wall outside the photo take the color of the model.
      if (left < 0 || top < 0 || left + 1 >= size[0] || top + 1 >= size[1]) { output.data[at + channel] = [241, 237, 228][channel]; continue; }
      const base = (top * size[0] + left) * 4 + channel, below = base + size[0] * 4;
      const a = pixels[base] + (pixels[base + 4] - pixels[base]) * (x - left);
      const b = pixels[below] + (pixels[below + 4] - pixels[below]) * (x - left);
      output.data[at + channel] = a + (b - a) * (y - top);
    }
  }
  target.putImageData(output, 0, 0);
  return canvas;
}
