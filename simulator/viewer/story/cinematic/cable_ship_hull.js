// Lofted hull for the film cable ship: sheer line rising to the bow, a raked and flared stem, a rounded bilge, a
// square transom and bulwarks along the sheer. The paint (hull colour, boot-top, antifouling) and the weathering
// (rust runs from scuppers, freeing ports and the hawse pipe, waterline grime, plate seams) are one procedural
// canvas mapped by length and height. Also the bow wave and wake ribbons, faded in with the ship's speed.
// Local axes: +Z bow, +Y up, waterline at y = 0. Original generic design; no name, mark or livery.
import * as THREE from 'three';

export const HULL = Object.freeze({
  length: 78,
  beam: 15,
  draft: 4.6,
  freeboard: 5.2,
  bulwark: 1.15,
});
const HALF = HULL.beam / 2;
const STERN = -HULL.length / 2;
const TOP = HULL.freeboard + 2.4 + HULL.bulwark;
const SPAN = TOP + HULL.draft;
const BILGE = 1.7;
const STEM_RAKE = 5.5;
const COLUMNS = 112;
const ROWS = 28;

// Seeded PRNG so every render of the ship has the same rust.
function random(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

/** Main deck height at station z: a sheer rising forward to the forecastle and a little aft. */
export function deckHeight(z) {
  const forward = Math.max(0, (z - 6) / (HULL.length / 2 - 6));
  const aft = Math.max(0, (-z - 26) / 13);
  return HULL.freeboard + 2.3 * forward ** 1.8 + 0.35 * aft ** 2;
}

/** Stem position at height fraction v (0 keel, 1 deck): the stem rakes forward as it rises. */
function stemZ(v) {
  return HULL.length / 2 - STEM_RAKE + STEM_RAKE * v ** 0.75;
}

/** Half-breadth at station z and height y; `v` is the height fraction, used for the bow flare. */
export function halfBreadth(z, y, v) {
  let breadth = HALF;
  const entrance = 4;
  if (z > entrance) {
    const s = Math.min(1, (z - entrance) / (stemZ(v) - entrance));
    breadth *= Math.max(0, 1 - s ** (2.1 - 0.5 * v)) ** (0.62 - 0.12 * v);
  }
  if (z < -28) breadth *= 1 - 0.14 * (1 - v) * ((-28 - z) / 11);
  const turn = -HULL.draft + BILGE;
  if (y < turn) {
    const depth = turn - y;
    breadth -= BILGE - Math.sqrt(Math.max(0, BILGE * BILGE - depth * depth));
  }
  return Math.max(0, breadth);
}

function sidePoint(i, j) {
  const v = j / ROWS;
  const u = i / COLUMNS;
  const z = STERN + u * (stemZ(v) - STERN);
  const y = -HULL.draft + v * (deckHeight(z) + HULL.draft);
  return [halfBreadth(z, y, v), y, z];
}

function mapUv(z, y) {
  return [(z - STERN) / HULL.length, (y + HULL.draft) / SPAN];
}

// Indexed strip mesh from a grid of points (rows of columns); DoubleSide materials take care of facing.
function gridGeometry(grid) {
  const positions = [];
  const uvs = [];
  const index = [];
  const width = grid[0].length;
  for (const row of grid) {
    for (const [x, y, z] of row) {
      positions.push(x, y, z);
      uvs.push(...mapUv(z, y));
    }
  }
  for (let j = 0; j < grid.length - 1; j++) {
    for (let i = 0; i < width - 1; i++) {
      const a = j * width + i;
      const b = a + 1;
      const d = a + width;
      const c = d + 1;
      index.push(a, d, b, b, d, c);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

function mirror(grid) {
  return grid.map(row => row.map(([x, y, z]) => [-x, y, z]));
}

function sideGrid() {
  const grid = [];
  for (let j = 0; j <= ROWS; j++) {
    const row = [];
    for (let i = 0; i <= COLUMNS; i++) row.push(sidePoint(i, j));
    grid.push(row);
  }
  return grid;
}

// Bulwark: the sheer line raised by HULL.bulwark, flaring slightly outboard, from the working deck aft to the bow.
function bulwarkGrid(side, from) {
  const top = side.at(-1).slice(from);
  const raised = top.map(([x, y, z]) => [x + Math.sign(x || 1) * 0.06, y + HULL.bulwark, z]);
  return [top, raised];
}

// Deck plate between the two sheer lines (a plain fan of quads between port and starboard).
function deckGrid(side) {
  const top = side.at(-1);
  return [top.map(([x, y, z]) => [-x, y, z]), top];
}

function transomGrid(side) {
  const aft = side.map(row => row[0]);
  return [aft.map(([x, y, z]) => [-x, y, z]), aft];
}

function paintBands(ctx, width, height) {
  const level = y => height * (1 - (y + HULL.draft) / SPAN);
  const hull = ctx.createLinearGradient(0, 0, 0, level(0.8));
  hull.addColorStop(0, '#2f4d68');
  hull.addColorStop(1, '#2a4660');
  ctx.fillStyle = hull;
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = '#7d2a22';
  ctx.fillRect(0, level(0.75), width, level(-0.45) - level(0.75));
  ctx.fillStyle = '#5c2a24';
  ctx.fillRect(0, level(-0.45), width, height - level(-0.45));
  // Thin white boot-top line and the waterline scum just above it.
  ctx.fillStyle = 'rgba(225, 228, 222, 0.85)';
  ctx.fillRect(0, level(0.82), width, 3);
  const scum = ctx.createLinearGradient(0, level(1.6), 0, level(0.8));
  scum.addColorStop(0, 'rgba(70, 76, 52, 0)');
  scum.addColorStop(1, 'rgba(70, 76, 52, 0.55)');
  ctx.fillStyle = scum;
  ctx.fillRect(0, level(1.6), width, level(0.8) - level(1.6));
  return level;
}

function plateSeams(ctx, width, level) {
  ctx.strokeStyle = 'rgba(10, 18, 26, 0.22)';
  ctx.lineWidth = 1;
  for (let frame = 0; frame < HULL.length; frame += 6.5) {
    const x = (frame / HULL.length) * width;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, level(0.8));
    ctx.stroke();
  }
  for (const y of [2.4, 4.6, 6.8]) {
    ctx.beginPath();
    ctx.moveTo(0, level(y));
    ctx.lineTo(width, level(y));
    ctx.stroke();
  }
}

function rustRun(ctx, x, top, length, spread, alpha) {
  const gradient = ctx.createLinearGradient(0, top, 0, top + length);
  gradient.addColorStop(0, `rgba(120, 58, 26, ${alpha})`);
  gradient.addColorStop(0.35, `rgba(104, 54, 30, ${alpha * 0.6})`);
  gradient.addColorStop(1, 'rgba(90, 50, 32, 0)');
  ctx.fillStyle = gradient;
  ctx.beginPath();
  ctx.moveTo(x - spread * 0.4, top);
  ctx.lineTo(x + spread * 0.4, top);
  ctx.lineTo(x + spread, top + length);
  ctx.lineTo(x - spread, top + length);
  ctx.closePath();
  ctx.fill();
}

// Freeing ports along the bulwark foot, scuppers below the deck edge and the hawse pipe, each with its rust run.
function weathering(ctx, width, height, level) {
  const next = random(7);
  for (let z = STERN + 10; z < HULL.length / 2 - 8; z += 4.2) {
    const x = ((z - STERN) / HULL.length) * width;
    const deck = level(deckHeight(z));
    ctx.fillStyle = 'rgba(14, 18, 22, 0.9)';
    ctx.fillRect(x - 7, deck - 9, 14, 8);
    rustRun(ctx, x, deck, 22 + next() * 60, 3 + next() * 4, 0.35 + next() * 0.3);
    if (next() > 0.45) rustRun(ctx, x + 18 + next() * 20, deck + 10, 12 + next() * 40, 2, 0.25);
  }
  for (let i = 0; i < 70; i++) {
    const x = next() * width;
    rustRun(ctx, x, level(0.9 + next() * 7), 6 + next() * 28, 1 + next() * 2, 0.08 + next() * 0.15);
  }
  const hawseZ = HULL.length / 2 - 8;
  const hawseX = ((hawseZ - STERN) / HULL.length) * width;
  const hawseY = level(deckHeight(hawseZ) - 1.6);
  ctx.fillStyle = '#0e1114';
  ctx.beginPath();
  ctx.ellipse(hawseX, hawseY, 13, 9, 0, 0, Math.PI * 2);
  ctx.fill();
  rustRun(ctx, hawseX, hawseY + 6, level(0.9) - hawseY - 6, 9, 0.7);
  // Fender scrapes amidships where tenders come alongside.
  ctx.fillStyle = 'rgba(30, 32, 34, 0.35)';
  for (let i = 0; i < 26; i++) ctx.fillRect(width * (0.3 + next() * 0.3), level(2 + next() * 2.5), 8 + next() * 30, 2);
}

function hullTexture() {
  const width = 2048;
  const height = 512;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  const level = paintBands(ctx, width, height);
  plateSeams(ctx, width, level);
  weathering(ctx, width, height, level);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

// A plan projection for the deck (the shell UVs would collapse the entire beam to one line).
// Paint at 25.6 texels per metre, including wear at the walking lanes and grime around the hold rims.
function deckPaint() {
  const canvas = document.createElement('canvas');
  canvas.width = 384;
  canvas.height = 1997;
  const ctx = canvas.getContext('2d');
  const next = random(19);
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.scale(canvas.width / HULL.beam, canvas.height / HULL.length);
  ctx.fillStyle = '#42695e';
  ctx.fillRect(-HALF, STERN, HULL.beam, HULL.length);
  ctx.fillStyle = '#697477';
  ctx.fillRect(-2, STERN, 4, 19.3);
  for (let z = STERN; z < -19.9; z += .24) {
    ctx.fillStyle = '#484f4a';
    ctx.fillRect(-1.98, z, 3.96, .049);
  }
  for (let z = STERN; z < -1; z += 2.7) {
    ctx.fillStyle = '#172b294b';
    ctx.fillRect(-HALF, z, HULL.beam, .047);
    ctx.fillStyle = '#c0d2c139';
    ctx.fillRect(-HALF, z + .055, HULL.beam, .045);
  }
  for (const s of [-1, 1]) {
    ctx.fillStyle = '#66877d';
    ctx.fillRect(s * 5.72, STERN, s * 1.32, 41);
    ctx.fillStyle = '#efd579';
    for (const x of [1.99, 5.7, 7.04]) ctx.fillRect(s * x, STERN, .104 * s, x < 2 ? 19.4 : 41);
    for (let z = STERN; z < 0; z += .57) {
      ctx.fillStyle = '#c9d6c78a';
      ctx.fillRect(s * 6.35, z, .08, .24);
      ctx.fillStyle = '#15231e';
      ctx.fillRect(s * 7.26, z, .085, .21);
    }
    ctx.fillStyle = '#132923a0';
    for (const [start, w, l] of [[-26.18, 4, 5.4], [-30.9, 2.12, 4.21], [-38.4, 1.65, 3.87]]) {
      ctx.fillRect(s * (start < -33 ? 4 : start < -28 ? 2.44 : 1.38), start, s * w, l);
    }
  }
  for (const z of [-4.2, -14.8]) {
    const shadow = ctx.createRadialGradient(0, z, 3.8, 0, z, 5.19);
    shadow.addColorStop(0, '#101716');
    shadow.addColorStop(.6, '#051214ca');
    shadow.addColorStop(1, '#12282600');
    ctx.fillStyle = shadow;
    ctx.fillRect(-5.2, z - 5.2, 10.4, 10.4);
    ctx.strokeStyle = '#ecda99';
    ctx.lineWidth = .08;
    ctx.beginPath();
    ctx.arc(0, z, 5.07, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.filter = 'blur(9px)';
  ctx.fillStyle = '#09171482';
  for (const side of [-1, 1]) {
    ctx.fillRect(side * 1.23, -26.28, side * 4.2, 5.6);
    ctx.fillRect(side * 2.37, -31.12, side * 2.31, 4.55);
    ctx.fillRect(side * 4.12, -38.66, side * 1.41, 6.83);
  }
  ctx.fillRect(-1.33, STERN, 2.66, 16.7);
  ctx.fillRect(-5.26, 1.75, 10.52, 5);
  ctx.filter = 'none';
  for (let i = 0; i < 39000; i++) {
    ctx.fillStyle = next() < .4 ? '#d3d0a937' : '#1e241f3a';
    ctx.fillRect(next() * 15 - HALF, next() * 78 + STERN, .02 + next() * .08, .03 + next() ** 6 * .56);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

function fitDeck(side, material) {
  material.map = deckPaint();
  const geometry = gridGeometry(deckGrid(side));
  const {position, uv} = geometry.attributes;
  for (let i = 0; i < position.count; i++) {
    uv.setXY(i, .5 + position.getX(i) / HULL.beam, .5 - position.getZ(i) / HULL.length);
  }
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.y = .02;
  return mesh;
}

// Alpha map for foam: blurred streaks along v, fading out towards both long edges (u = 0 and 1).
function foamTexture() {
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, size, size);
  ctx.filter = 'blur(3px)';
  const next = random(11);
  for (let i = 0; i < 700; i++) {
    const x = next() * size;
    const y = next() * size;
    ctx.fillStyle = `rgba(255, 255, 255, ${0.3 + 0.5 * next()})`;
    for (const shift of [-size, 0, size]) {
      ctx.beginPath();
      ctx.ellipse(x, y + shift, 2 + next() * 5, 5 + next() * 16, (next() - 0.5) * 0.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.filter = 'none';
  const edges = ctx.createLinearGradient(0, 0, size, 0);
  edges.addColorStop(0, '#000');
  edges.addColorStop(0.3, '#fff');
  edges.addColorStop(0.7, '#fff');
  edges.addColorStop(1, '#000');
  ctx.globalCompositeOperation = 'multiply';
  ctx.fillStyle = edges;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

// A ribbon of foam: `points` are [x, z] along its centre, `widths` its width at each point, laid just above y = 0.
// Vertex alpha fades the foam out towards the far end.
function ribbon(points, widths, repeat) {
  const positions = [];
  const uvs = [];
  const colors = [];
  const index = [];
  for (let i = 0; i < points.length; i++) {
    const [x, z] = points[i];
    const [nx, nz] = points[Math.min(points.length - 1, i + 1)];
    const [px, pz] = points[Math.max(0, i - 1)];
    const length = Math.hypot(nx - px, nz - pz) || 1;
    const across = [(nz - pz) / length, -(nx - px) / length];
    for (const side of [-0.5, 0.5]) {
      positions.push(x + across[0] * widths[i] * side, 0.32, z + across[1] * widths[i] * side);
      uvs.push(side + 0.5, (i / (points.length - 1)) * repeat);
      colors.push(1, 1, 1, Math.pow(1 - i / (points.length - 1), 1.4));
    }
    if (i > 0) index.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i - 1, 2 * i + 1, 2 * i);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 4));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

// Bow wave peeling off both sides of the stem and the wake spreading behind the transom.
function wakeMeshes(material) {
  const meshes = [];
  for (const sign of [-1, 1]) {
    const bow = [];
    const widths = [];
    for (let i = 0; i <= 16; i++) {
      const z = HULL.length / 2 - 4.5 - i * 2.2;
      bow.push([sign * (halfBreadth(z, 0.2, 0.45) + 0.4 + i * 0.32), z]);
      widths.push(1.2 + i * 0.22);
    }
    meshes.push(new THREE.Mesh(ribbon(bow, widths, 3), material));
  }
  const trail = [];
  const spread = [];
  for (let i = 0; i <= 24; i++) {
    trail.push([0, STERN + 1 - i * 6]);
    spread.push(HULL.beam * 0.8 + i * 1.6);
  }
  meshes.push(new THREE.Mesh(ribbon(trail, spread, 8), material));
  return meshes;
}

/** Builds the hull, deck, bulwarks and wake. `setSpeed(metresPerSecond)` fades the foam in with way on. */
export function buildHull(materials) {
  const group = new THREE.Group();
  const map = hullTexture();
  // Weathered matte paint: a glossier finish banded with the sky reflection on the long flat sides.
  const paint = new THREE.MeshStandardMaterial({map, roughness: 0.86, metalness: 0, envMapIntensity: 0.35,
    side: THREE.DoubleSide});
  const side = sideGrid();
  const from = Math.round(COLUMNS * 0.14);
  const stern = transomGrid(side);
  const shell = [side, mirror(side), stern, bulwarkGrid(side, from), bulwarkGrid(mirror(side), from)];
  for (const grid of shell) {
    const mesh = new THREE.Mesh(gridGeometry(grid), paint);
    if (grid === stern) {
      const {position, uv} = mesh.geometry.attributes;
      for (let i = 0; i < position.count; i++) uv.setX(i, .6 + position.getX(i) / HULL.length);
    }
    // Double-sided plating shadowing itself gives acne bands; the shell casts shadows but does not receive them.
    mesh.userData.shell = true;
    group.add(mesh);
  }
  group.add(fitDeck(side, materials.deck));
  // Close the keel along the bottom strakes; the shell's longitudinal texture pinches at the transom.
  const bottom = side[0];
  group.add(new THREE.Mesh(gridGeometry([mirror([bottom])[0], bottom]), materials.hull));
  // Capping rail on the bulwark.
  for (const grid of [side, mirror(side)]) {
    const top = grid.at(-1).slice(from).map(([x, y, z]) => new THREE.Vector3(x * 1.006, y + HULL.bulwark, z));
    const cap = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(top), 96, 0.09, 6), materials.white);
    group.add(cap);
  }
  const foam = new THREE.MeshStandardMaterial({color: 0xf4f7f8, alphaMap: foamTexture(), transparent: true,
    vertexColors: true, opacity: 0, depthWrite: false, roughness: 0.9, polygonOffset: true, polygonOffsetFactor: -4,
    side: THREE.DoubleSide});
  const wake = wakeMeshes(foam);
  for (const mesh of wake) {
    mesh.castShadow = false;
    mesh.receiveShadow = false;
    mesh.renderOrder = 10;
    group.add(mesh);
  }
  function setSpeed(speed) {
    foam.opacity = Math.min(1, Math.max(0, speed / 3));
    for (const mesh of wake) mesh.visible = foam.opacity > 0.02;
  }
  setSpeed(0);
  return {group, setSpeed, wake};
}
