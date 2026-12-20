// Sample the exact game mesh and camera path, in cable radii, for build_shear_animation.py.
// node cad/sample_shear.mjs /tmp/shear_anim
import {register} from 'node:module';
import {appendFileSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {interpolateVector, interpolateScalar} from '../simulator/viewer/trailer/camera_path.js';
import {shearPose} from '../simulator/viewer/story/cinematic/shear_motion.js';

register('../simulator/tools/three_resolve_hooks.mjs', import.meta.url);
const {createSample} = await import('../simulator/viewer/story/cinematic/shear_cable.js');
const boardUrl = new URL('../simulator/viewer/story/cinematic/harbor.json', import.meta.url);
const board = JSON.parse(readFileSync(boardUrl));
const {duration, camera: {path}} = board.shots.find(shot => shot.set === 'shear');
const folder = resolve(process.argv[2] || '/tmp/shear_anim');
mkdirSync(folder, {recursive: true});
const sample = createSample();
const fps = 24;
const frames = [];
const meshes = sample.object.children.map(function describe(mesh, index) {
  const {name, geometry, material} = mesh;
  const {color, roughness, metalness} = material;
  const file = index + '.bin';
  writeFileSync(resolve(folder, file), '');
  return {name, color: '#' + color.getHexString(), roughness, metalness, file,
    colors: Array.from(geometry.attributes.color.array), count: geometry.attributes.position.count,
    indices: Array.from(geometry.index.array)};
});
for (let frame = 0; frame <= fps * duration; frame++) {
  const t = frame / fps;
  const pose = shearPose(t);
  sample.update(pose);
  for (const [i, mesh] of sample.object.children.entries()) {
    const positions = mesh.geometry.attributes.position.array;
    appendFileSync(resolve(folder, meshes[i].file), Buffer.from(positions.buffer));
  }
  frames.push({camera: interpolateVector(path, 'position', t), target: interpolateVector(path, 'target', t),
    fov: interpolateScalar(path, 'fov', t), tool: pose.tool, edge: pose.edge});
}
writeFileSync(resolve(folder, 'scene.json'), JSON.stringify({fps, frames, meshes}));
