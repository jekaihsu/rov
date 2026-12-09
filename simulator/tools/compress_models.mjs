// Meshopt-compress viewer GLBs and build the missing distance LODs.
// Build-time only. Run through tools/compress_models.py, which installs
// @gltf-transform and meshoptimizer. The viewer already decodes meshopt
// (viewer/glb.js) and does not need a new runtime package.
//
// Quantized meshopt (falcon, BlueROV LODs) changes integer component
// types. Fish and rocks stay bit-exact floats: those parsers read the
// accessor arrays themselves, so they only get the lossless encoder.
import { readdir, readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression } from '@gltf-transform/extensions';
import { cloneDocument, meshopt, simplify } from '@gltf-transform/functions';
import { MeshoptDecoder, MeshoptEncoder, MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MODELS = process.env.Q1_MODELS || path.join(ROOT, 'viewer', 'models');

const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({
    'meshopt.encoder': MeshoptEncoder,
    'meshopt.decoder': MeshoptDecoder,
  });

function hasMeshopt(doc) {
  return doc.getRoot().listExtensionsUsed().some((ext) => ext.extensionName === 'EXT_meshopt_compression');
}

function triangles(doc) {
  let count = 0;
  for (const mesh of doc.getRoot().listMeshes()) {
    for (const prim of mesh.listPrimitives()) {
      const index = prim.getIndices();
      const position = prim.getAttribute('POSITION');
      count += index ? index.getCount() / 3 : (position ? position.getCount() / 3 : 0);
    }
  }
  return count;
}

function names(doc) {
  return new Set(doc.getRoot().listNodes().map((node) => node.getName()));
}

function requireNames(doc, required, label) {
  const have = names(doc);
  for (const name of required) {
    if (!have.has(name)) throw new Error(`${label} is missing node ${name}`);
  }
}

function rotorOrigins(doc) {
  return doc.getRoot().listNodes()
    .filter((node) => node.getExtras().role === 'rotor')
    .map((node) => ({
      index: node.getExtras().thruster_index,
      name: node.getName(),
      t: Array.from(node.getWorldTranslation()),
    }))
    .sort((a, b) => a.index - b.index);
}

function assertRotors(before, after, label) {
  if (before.length !== after.length) {
    throw new Error(`${label} rotor count ${before.length} -> ${after.length}`);
  }
  for (let i = 0; i < before.length; i++) {
    for (let k = 0; k < 3; k++) {
      const delta = Math.abs(before[i].t[k] - after[i].t[k]);
      if (delta > 1e-4) {
        throw new Error(`${label} rotor ${before[i].name} moved by ${delta} m`);
      }
    }
  }
}

async function fileSize(file) {
  return (await stat(file)).size;
}

function logSize(label, before, after, tris) {
  console.log(`${label}: ${(before / 1e6).toFixed(2)} MB -> ${(after / 1e6).toFixed(2)} MB, ${tris} tris`);
}

async function quantizeFile(file, guards) {
  const doc = await io.read(file);
  if (hasMeshopt(doc)) {
    console.log(`skip meshopt ${path.basename(file)}`);
    return;
  }
  const before = await fileSize(file);
  const origins = rotorOrigins(doc);
  requireNames(doc, guards, path.basename(file));
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium' }));
  assertRotors(origins, rotorOrigins(doc), path.basename(file));
  requireNames(doc, guards, path.basename(file));
  await io.write(file, doc);
  logSize(path.basename(file), before, await fileSize(file), triangles(doc));
}

async function writeLod(sourceDoc, dest, ratio, error, guards) {
  if (await exists(dest) && hasMeshopt(await io.read(dest))) {
    console.log(`skip lod ${path.basename(dest)}`);
    return;
  }
  const doc = cloneDocument(sourceDoc);
  const origins = rotorOrigins(doc);
  await doc.transform(
    simplify({ simplifier: MeshoptSimplifier, ratio, error, lockBorder: false }),
    meshopt({ encoder: MeshoptEncoder, level: 'medium' }),
  );
  assertRotors(origins, rotorOrigins(doc), path.basename(dest));
  requireNames(doc, guards, path.basename(dest));
  await io.write(dest, doc);
  logSize(path.basename(dest), 0, await fileSize(dest), triangles(doc));
}

async function exists(file) {
  try {
    await stat(file);
    return true;
  } catch {
    return false;
  }
}

async function compressVehicle(spec) {
  const file = path.join(MODELS, spec.file);
  const doc = await io.read(file);
  for (const lod of spec.lods) {
    await writeLod(doc, path.join(MODELS, lod.file), lod.ratio, lod.error, spec.guards);
  }
  await quantizeFile(file, spec.guards);
}

function floatSnapshot(doc) {
  const rows = [];
  doc.getRoot().listMeshes().forEach((mesh, meshIndex) => {
    mesh.listPrimitives().forEach((prim, primIndex) => {
      for (const semantic of prim.listSemantics()) {
        const accessor = prim.getAttribute(semantic);
        if (!accessor || accessor.getComponentType() !== 5126) continue;
        rows.push({
          key: `${meshIndex}:${primIndex}:${semantic}`,
          array: Float32Array.from(accessor.getArray()),
        });
      }
    });
  });
  return rows;
}

function triangleKeys(indices) {
  const keys = [];
  for (let i = 0; i < indices.length; i += 3) {
    const tri = [indices[i], indices[i + 1], indices[i + 2]];
    let start = 0;
    if (tri[1] < tri[start]) start = 1;
    if (tri[2] < tri[start]) start = 2;
    keys.push(tri[start] + ',' + tri[(start + 1) % 3] + ',' + tri[(start + 2) % 3]);
  }
  keys.sort();
  return keys.join('|');
}

function sameFloats(doc, rows) {
  const again = new Map(floatSnapshot(doc).map((row) => [row.key, row.array]));
  return rows.every((row) => {
    const array = again.get(row.key);
    if (!array || array.length !== row.array.length) return false;
    for (let i = 0; i < array.length; i++) {
      if (array[i] !== row.array[i]) return false;
    }
    return true;
  });
}

async function losslessMeshopt(file) {
  const doc = await io.read(file);
  if (hasMeshopt(doc)) {
    console.log(`skip lossless ${path.relative(MODELS, file)}`);
    return;
  }
  const before = await fileSize(file);
  const original = await readFile(file);
  const snapshot = floatSnapshot(doc);
  const trianglesBefore = doc.getRoot().listMeshes().map((mesh) => mesh.listPrimitives().map((prim) => {
    const index = prim.getIndices();
    return index ? triangleKeys(index.getArray()) : '';
  }));
  doc.createExtension(EXTMeshoptCompression)
    .setRequired(true)
    .setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
  await io.write(file, doc);
  const after = await io.read(file);
  const shrunk = await fileSize(file);
  const floats = sameFloats(after, snapshot);
  const trianglesAfter = after.getRoot().listMeshes().map((mesh) => mesh.listPrimitives().map((prim) => {
    const index = prim.getIndices();
    return index ? triangleKeys(index.getArray()) : '';
  }));
  const trianglesMatch = JSON.stringify(trianglesBefore) === JSON.stringify(trianglesAfter);
  if (!floats || !trianglesMatch || shrunk >= before) {
    await writeFile(file, original);
    const why = !floats ? 'float mismatch' : (!trianglesMatch ? 'triangle mismatch' : 'not smaller');
    console.log(`keep ${path.relative(MODELS, file)} (${why})`);
    return;
  }
  logSize(path.relative(MODELS, file), before, shrunk, triangles(after));
}

async function walkGlbs(dir) {
  const found = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) found.push(...await walkGlbs(full));
    else if (entry.name.endsWith('.glb')) found.push(full);
  }
  return found;
}

// Maps the medium and low tiers already display at 512. A sibling file avoids downloading the full WebP.
const HALF_SCANS = [
  'sand_c', 'mud_c', 'shell_c', 'gravel_c', 'rockbed_c',
  'ripple_n', 'coating_n', 'concrete_n', 'rust_n', 'grating_n',
  'rocks_c', 'rocks_n',
];

async function packHalfScans() {
  const dir = path.join(MODELS, 'scan');
  for (const name of HALF_SCANS) {
    const source = path.join(dir, `${name}.webp`);
    const dest = path.join(dir, `${name}_512.webp`);
    const meta = await sharp(source).metadata();
    if (!meta.width || meta.width <= 512) {
      console.log(`skip ${name} (${meta.width || 0} px)`);
      continue;
    }
    const quality = name.endsWith('_n') ? 95 : 90;
    await sharp(source)
      .resize(512, 512, {fit: 'fill', kernel: 'lanczos3'})
      .webp({quality, effort: 6})
      .toFile(dest);
    const bytes = await fileSize(dest);
    console.log(`${name}_512.webp ${(bytes / 1024).toFixed(0)} KB from ${meta.width}px`);
    if (bytes > 600 * 1024) throw new Error(`${name}_512.webp exceeds 600 KB`);
  }
}

async function main() {
  await MeshoptEncoder.ready;
  await MeshoptDecoder.ready;
  await MeshoptSimplifier.ready;
  const only = process.argv[2] || 'all';
  const known = ['all', 'vehicles', 'lossless', 'harbor', 'scans'];
  if (!known.includes(only)) throw new Error(`unknown step ${only}`);
  if (only === 'all' || only === 'vehicles') {
  await compressVehicle({
    file: 'falcon.glb',
    guards: ['arm_yaw', 'arm_shoulder', 'arm_elbow', 'arm_wrist', 'arm_jaw_left', 'arm_jaw_right', 'arm_tip'],
    lods: [
      { file: 'falcon_lod1.glb', ratio: 0.4, error: 0.04 },
      { file: 'falcon_lod2.glb', ratio: 0.15, error: 0.12 },
    ],
  });
  await compressVehicle({
    file: 'bluerov2_heavy.glb',
    guards: [],
    lods: [
      { file: 'bluerov2_heavy_lod1.glb', ratio: 0.4, error: 0.04 },
      { file: 'bluerov2_heavy_lod2.glb', ratio: 0.15, error: 0.12 },
    ],
  });
  }
  if (only === 'all' || only === 'lossless') {
    for (const file of await walkGlbs(path.join(MODELS, 'fish'))) {
      if (file.endsWith('.glb')) await losslessMeshopt(file);
    }
    await losslessMeshopt(path.join(MODELS, 'scan', 'rocks.glb'));
  }
  // harbor_props.js bends and merges the decoded float attributes, so the harbour props take the lossless encoder.
  if (only === 'all' || only === 'harbor') {
    for (const file of await walkGlbs(path.join(MODELS, 'harbor'))) await losslessMeshopt(file);
  }
  if (only === 'all' || only === 'scans') await packHalfScans();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
