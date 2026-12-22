/**
 * Node half of cad/pack_detailed_models.py: meshoptimizer simplification, WebP encoding and GLB assembly.
 *
 *   node cad/pack_detailed_models.mjs simplify <dir> <triangles> <error m> <prune 0|1> [normal weight m]
 *   node cad/pack_detailed_models.mjs webp <in.png> <out.webp> <quality>
 *   node cad/pack_detailed_models.mjs compress <in.glb> <out.glb> [bits per vertex colour channel]
 *   node cad/pack_detailed_models.mjs attach <boat.glb> <gear.glb> <out.glb>
 *
 * ROV_PACK_MODULES names a node_modules directory with the build-time packages (never committed).
 */
import {readFileSync, writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';

const require = createRequire(join(process.env.ROV_PACK_MODULES, 'package.json'));

function typed(path, Type) {
  const bytes = readFileSync(path);
  return new Type(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
}

// With a weight, normals.bin counts too: a normal that is off by one is as bad as a surface off by that many metres.
async function simplify(folder, triangles, error, prune, normalWeight = 0) {
  const {MeshoptSimplifier} = require('meshoptimizer');
  await MeshoptSimplifier.ready;
  MeshoptSimplifier.useExperimentalFeatures = true;
  const points = typed(join(folder, 'points.bin'), Float32Array);
  let faces = typed(join(folder, 'faces.bin'), Uint32Array);
  const flags = ['ErrorAbsolute'];
  if (prune === '1') flags.push('Prune');
  const wanted = Number(triangles) * 3;
  const weight = Number(normalWeight) / MeshoptSimplifier.getScale(points, 3);
  const normals = weight > 0 ? typed(join(folder, 'normals.bin'), Float32Array) : null;
  // Repeated passes let the collapse continue where a single pass stops early.
  for (let pass = 0; pass < 4 && faces.length > wanted; pass += 1) {
    const [next] = normals
      ? MeshoptSimplifier.simplifyWithAttributes(faces, points, 3, normals, 3, [weight, weight, weight], null, wanted,
        Number(error), flags)
      : MeshoptSimplifier.simplify(faces, points, 3, wanted, Number(error), flags);
    if (next.length === faces.length) break;
    faces = next;
  }
  writeFileSync(join(folder, 'faces.out'), Buffer.from(faces.buffer, faces.byteOffset, faces.byteLength));
}

async function webp(input, output, quality) {
  const sharp = require('sharp');
  await sharp(input).webp({quality: Number(quality), effort: 6, smartSubsample: true}).toFile(output);
}

// Same coding as the other vehicle files: quantized attributes with EXT_meshopt_compression. Node transforms
// stay as written, because the viewer and the tests read pivots from them.
async function compress(input, output, colourBits = 8) {
  const {NodeIO} = require('@gltf-transform/core');
  const {ALL_EXTENSIONS, EXTMeshoptCompression} = require('@gltf-transform/extensions');
  const {reorder, quantize} = require('@gltf-transform/functions');
  const {MeshoptDecoder, MeshoptEncoder} = require('meshoptimizer');
  await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready]);
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
    .registerDependencies({'meshopt.decoder': MeshoptDecoder, 'meshopt.encoder': MeshoptEncoder});
  const document = await io.read(input);
  await document.transform(
    reorder({encoder: MeshoptEncoder}),
    quantize({
      pattern: /^(NORMAL|TEXCOORD_0|COLOR_0)$/,
      quantizeNormal: 10, quantizeTexcoord: 14, quantizeColor: Number(colourBits),
    }),
  );
  document.createExtension(EXTMeshoptCompression).setRequired(true)
    .setEncoderOptions({method: EXTMeshoptCompression.EncoderMethod.FILTER});
  await io.write(output, document);
}

// Join the deck gear to the boat: children of its LOD groups move to the boat's groups of the same name, and
// placeholder materials give way to the boat's own.
async function attach(boatPath, gearPath, output) {
  const {NodeIO} = require('@gltf-transform/core');
  const {ALL_EXTENSIONS} = require('@gltf-transform/extensions');
  const {mergeDocuments, prune, unpartition} = require('@gltf-transform/functions');
  const {MeshoptDecoder} = require('meshoptimizer');
  await MeshoptDecoder.ready;
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({'meshopt.decoder': MeshoptDecoder});
  const boat = await io.read(boatPath);
  const root = boat.getRoot();
  const materials = new Map(root.listMaterials().map(material => [material.getName(), material]));
  const groups = new Map(root.listNodes().map(node => [node.getName(), node]));
  const count = root.listScenes().length;
  mergeDocuments(boat, await io.read(gearPath));
  for (const scene of root.listScenes().slice(count)) {
    for (const group of scene.listChildren()) {
      const home = groups.get(group.getName());
      if (!home) throw new Error(`The boat has no ${group.getName()} node`);
      for (const child of group.listChildren()) home.addChild(child);
      group.dispose();
    }
    scene.dispose();
  }
  for (const mesh of root.listMeshes()) {
    for (const primitive of mesh.listPrimitives()) {
      const name = primitive.getMaterial()?.getName();
      if (!name) continue;                               // the collision proxy has none
      if (!materials.has(name)) throw new Error(`The boat has no ${name} material`);
      primitive.setMaterial(materials.get(name));
    }
  }
  const coded = root.listExtensionsUsed().find(extension => extension.extensionName === 'EXT_meshopt_compression');
  coded?.dispose();
  groups.get('GearMaterials')?.traverse(node => node.dispose());
  await boat.transform(prune({keepLeaves: true}), unpartition());
  await io.write(output, boat);
}

const [, , command, ...rest] = process.argv;
const commands = {simplify, webp, compress, attach};
await commands[command](...rest);
