// Macro insert for the maintenance rehearsal. The sample rig uses radii, not dive-world metres.
// Render directly through the shared film renderer so no dive camera effects leak into the close lens.
import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {createSample} from './shear_cable.js';
import {shearPose} from './shear_motion.js';
import {dressSample} from './shear_surface.js';
import {inspectionLight} from './shear_water.js';

export async function buildRepairInsert(detail) {
  const low = detail === 'low';
  const scene = new THREE.Scene();
  const loader = new GLTFLoader();
  const source = new URL('./repair_shear.glb', import.meta.url);
  const {scene: tool} = await loader.loadAsync(source.href);
  const slide = tool.getObjectByName('slide');
  if (!slide) throw new Error('Missing shear slide');
  const sample = createSample();
  dressSample(sample.object, tool, low);
  const drift = inspectionLight(scene, low);
  scene.add(sample.object, tool);

  function draw(t, camera, renderer, render) {
    const pose = shearPose(t);
    slide.position.y = pose.edge;
    tool.position.fromArray(pose.tool);
    sample.update(pose);
    drift(pose);
    const exposure = renderer.toneMappingExposure;
    const shadows = renderer.shadowMap.enabled;
    const filter = renderer.shadowMap.type;
    try {
      renderer.toneMappingExposure = .95;
      renderer.shadowMap.enabled = !low;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      render(scene, camera);
    } finally {
      renderer.shadowMap.enabled = shadows;
      renderer.shadowMap.type = filter;
      renderer.toneMappingExposure = exposure;
    }
    return renderer.domElement;
  }

  function dispose() {
    const resources = new Set([scene.environment]);
    scene.traverse(function collect(item) {
      if (item.isInstancedMesh) resources.add(item);
      if (item.shadow) resources.add(item.shadow);
      if (!item.material) return;
      resources.add(item.geometry);
      resources.add(item.material);
      resources.add(item.material.map);
      resources.add(item.material.bumpMap);
    });
    for (const item of resources) item?.dispose();
  }
  return {draw, dispose};
}
