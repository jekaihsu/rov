/**
 * Node half of cad/pack_detailed_models.py: meshoptimizer simplification, WebP encoding and GLB assembly.
 *
 *   node cad/pack_detailed_models.mjs simplify <dir> <triangles> <error m> <prune 0|1>
 *   node cad/pack_detailed_models.mjs webp <in.png> <out.webp> <quality>
 *   node cad/pack_detailed_models.mjs compress <in.glb> <out.glb>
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

async function simplify(folder, triangles, error, prune) {
  const {MeshoptSimplifier} = require('meshoptimizer');
  await MeshoptSimplifier.ready;
  MeshoptSimplifier.useExperimentalFeatures = true;
  const points = typed(join(folder, 'points.bin'), Float32Array);
  let faces = typed(join(folder, 'faces.bin'), Uint32Array);
  const flags = ['ErrorAbsolute'];
  if (prune === '1') flags.push('Prune');
  const wanted = Number(triangles) * 3;
  // Repeated passes let the collapse continue where a single pass stops early.
  for (let pass = 0; pass < 4 && faces.length > wanted; pass += 1) {
    const [next] = MeshoptSimplifier.simplify(faces, points, 3, wanted, Number(error), flags);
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
async function compress(input, output) {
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
    quantize({pattern: /^(NORMAL|TEXCOORD_0)$/, quantizeNormal: 10, quantizeTexcoord: 14}),
  );
  document.createExtension(EXTMeshoptCompression).setRequired(true)
    .setEncoderOptions({method: EXTMeshoptCompression.EncoderMethod.FILTER});
  await io.write(output, document);
}

const [, , command, ...rest] = process.argv;
const commands = {simplify, webp, compress};
await commands[command](...rest);
