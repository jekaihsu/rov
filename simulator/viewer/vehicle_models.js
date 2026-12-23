// Vehicle visuals use Three coordinates (-starboard, -down, forward), metres.
import * as THREE from 'three';
import { loadGLTF } from './glb.js';
import { fitCompactThrusters } from './vehicle_details.js';
import { genericVehicleUrl } from './asset_config.js';
import { loadWorkArm } from './work_arm.js';
import {
  FALCON_LOD, HEAVY_LOD, levelIndexForDistance, nearestCover, releaseLodQuality, watchLodQuality,
} from './model_lod.js';

const point = (p) => new THREE.Vector3(-p[1], -p[2], p[0]);
const defaults = {
  x1: { id: 'x1', model: 'models/rov.glb', camera_body: [.39, 0, -.03], gland_body: [.02, 0, -.2],
    lamp_body: [[.36, -.12, .02], [.36, .12, .02]], arm_mount_body: [.27, 0, .16] },
  bluerov2_heavy: { id: 'bluerov2_heavy', model: 'models/bluerov2_heavy.glb', camera_body: [.245, 0, -.015],
    lamp_body: [[.24, -.18, -.09], [.24, .18, -.09]], gland_body: [-.2, 0, -.15], arm_mount_body: [.18, 0, .15],
    cable_rest: [[.305, .186, -.19, .19, .098]] },
  falcon: { id: 'falcon', model: 'models/falcon.glb', camera_body: [.485, 0, -.175],
    lamp_body: [[.418, -.225, .025], [.418, .225, .025]], gland_body: [-.25, 0, -.27], arm_mount_body: [.30, -.12, .40],
    cable_rest: [[.297, .255, -.48, .48]] },
};

// Training X1 LODs (nearest first). Distances are metres from the camera.
// LOD0 (232k triangles) only for close-ups: the third-person chase camera sits about 2.7 m away, where the vehicle
// is a few hundred pixels tall and LOD1 (65k) already has about one triangle per pixel.
const TRAINING_X1_LODS = [
  { url: 'models/rov.glb', distance: 0 },
  { url: 'models/rov_lod1.glb', distance: 2.2 },
  { url: 'models/rov_lod2.glb', distance: 40 },
];

function matchLegacyRotors(rotors, thrusters) {
  // Legacy X1 exports have swapped L/R names, so use the original spatial match.
  const positions=(thrusters?.map((t)=>t.pos) || [[.250,-.193,.032],[.250,.193,.032],[-.251,-.171,-.035],[-.251,.171,-.035],[-.061,-.205,.068],[-.061,.205,.068]]).map(point);
  if(positions.length!==rotors.length) return;
  const mean=(a)=>a.reduce((s,p)=>s.add(p),new THREE.Vector3()).divideScalar(a.length);
  const centre=mean(positions), rotorCentre=mean(rotors.map((r)=>r.pos));
  const a=positions.map((p)=>p.clone().sub(centre)), b=rotors.map((r)=>r.pos.clone().sub(rotorCentre));
  let best=null,bestCost=Infinity; const used=new Set(), candidate=[];
  function visit(i,cost) {
    if(cost>=bestCost) return;
    if(i===a.length){best=candidate.slice();bestCost=cost;return;}
    for(let j=0;j<b.length;j++) if(!used.has(j)) {
      used.add(j);candidate.push(j);visit(i+1,cost+a[i].distanceToSquared(b[j]));candidate.pop();used.delete(j);
    }
  }
  visit(0,0);best?.forEach((rotorIndex,thrusterIndex)=>{rotors[rotorIndex].thrusterIndex=thrusterIndex;});
}

function disposeTree(root) {
  releaseLodQuality(root);
  root.traverse((object) => {
    object.userData.releaseLodStream?.();
  });
  const geometries = new Set(), materials = new Set(), textures = new Set();
  root.traverse((o) => {
    if (o.geometry) geometries.add(o.geometry);
    for (const g of o.userData.levelGeometries || []) geometries.add(g);
    for (const m of (Array.isArray(o.material) ? o.material : o.material ? [o.material] : [])) {
      materials.add(m);
      for (const value of Object.values(m)) if (value?.isTexture) textures.add(value);
    }
  });
  geometries.forEach((g) => g.dispose()); materials.forEach((m) => m.dispose()); textures.forEach((t) => t.dispose());
  root.removeFromParent();
}

function manipulator(mount) {
  const root = new THREE.Group(); root.name = 'Sampling manipulator'; root.position.copy(point(mount));
  const steel = new THREE.MeshStandardMaterial({ color: 0x71838d, metalness: .8, roughness: .3 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x20282e, metalness: .3, roughness: .45 });
  const accent = new THREE.MeshStandardMaterial({ color: 0xb58d30, metalness: .2, roughness: .5 });
  function link(parent, length) {
    for (const x of [-.023, .023]) {
      const bar = new THREE.Mesh(new THREE.BoxGeometry(.025, .032, length), steel);
      bar.position.set(x, 0, length / 2); parent.add(bar);
    }
    const actuator = new THREE.Mesh(new THREE.CylinderGeometry(.016, .016, length * .8, 12), dark);
    actuator.rotation.x = Math.PI/2; actuator.position.set(0,.024,length*.45); parent.add(actuator);
  }
  function hinge(parent, z) {
    const joint = new THREE.Group(); joint.position.z = z; parent.add(joint);
    const pin = new THREE.Mesh(new THREE.CylinderGeometry(.037, .037, .080, 20), accent);
    pin.rotation.z = Math.PI/2; joint.add(pin); return joint;
  }
  const yaw = new THREE.Group(); root.add(yaw);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(.06,.07,.045,24), dark); yaw.add(base);
  const shoulder=hinge(yaw,0); link(shoulder,.32);
  const elbow=hinge(shoulder,.32); link(elbow,.30);
  const wrist=hinge(elbow,.30); link(wrist,.12);
  const jaws=[];
  for (const sign of [-1,1]) {
    const jaw=new THREE.Group(); jaw.position.z=.075; wrist.add(jaw);
    const finger=new THREE.Mesh(new THREE.BoxGeometry(.015,.036,.09), steel); finger.position.z=.04; jaw.add(finger);
    const tip=new THREE.Mesh(new THREE.BoxGeometry(.03,.03,.018), dark); tip.position.set(-sign*.01,0,.087); jaw.add(tip);
    jaws.push({jaw,sign});
  }
  const tip=new THREE.Object3D(); tip.position.z=.12; wrist.add(tip);
  const update=(state={}) => {
    root.visible = state.available !== false;
    const j=state.joints || [0,-15,30,-15], deg=Math.PI/180;
    // Server arm bend is positive toward FRD down (Three -Y), yaw toward starboard.
    yaw.rotation.y = -(j[0] || 0)*deg;
    shoulder.rotation.x = (j[1] || 0)*deg; elbow.rotation.x=(j[2] || 0)*deg; wrist.rotation.x=(j[3] || 0)*deg;
    const opening=THREE.MathUtils.clamp(state.grip ?? 1,0,1);
    for (const {jaw,sign} of jaws) jaw.position.x=sign*(.008+opening*.045);
  };
  update(); return {root,joints:[yaw,shoulder,elbow,wrist],jaws,tip,update};
}

function bindModelArm(root, model) {
  const names=['arm_yaw','arm_shoulder','arm_elbow','arm_wrist'];
  const joints=names.map((name)=>model.getObjectByName(name));
  if(joints.some((joint)=>!joint))return null;
  const jaws=['arm_jaw_left','arm_jaw_right'].map((name)=>model.getObjectByName(name));
  const tip=model.getObjectByName('arm_tip');
  root.attach(joints[0]); // Keep the manipulator visible when onboard hides the hull.
  const update=(state={})=>{
    joints[0].visible=state.available!==false;
    const angles=state.joints || [0,-15,30,-15],rad=Math.PI/180;
    joints[0].rotation.set(0,-(angles[0]||0)*rad,0);
    for(let i=1;i<4;i++)joints[i].rotation.set((angles[i]||0)*rad,0,0);
    const opening=THREE.MathUtils.clamp(state.grip??1,0,1);
    jaws.forEach((jaw,i)=>{if(jaw)jaw.position.x=(i===0?1:-1)*(.009+opening*.035);});
  };
  update();return {root:joints[0],joints,jaws,tip,update};
}

// The detailed arm when its file is there, else the primitives that need no download.
async function standInArm(mount) {
  try {
    return await loadWorkArm(point(mount));
  } catch (error) {
    console.warn('Stand-in arm model unavailable; using primitives', error);
    return manipulator(mount);
  }
}

function fallback(id) {
  const root=new THREE.Group();
  const metal=new THREE.MeshStandardMaterial({color:0x45505a,metalness:.6,roughness:.4});
  const buoy=new THREE.MeshStandardMaterial({color:id==='bluerov2_heavy'?0x1676b9:0xe8b827,roughness:.55});
  const L=id==='falcon'?.86:.48, W=id==='falcon'?.50:.35;
  for(const x of [-W/2,W/2]) {
    const pod=new THREE.Mesh(new THREE.BoxGeometry(.12,.10,L*.85),buoy); pod.position.set(x,.16,0); root.add(pod);
    for(const z of [-L*.4,L*.4]) {const rail=new THREE.Mesh(new THREE.BoxGeometry(.025,.33,.025),metal);rail.position.set(x,0,z);root.add(rail);}
    const skid=new THREE.Mesh(new THREE.BoxGeometry(.035,.03,L),metal);skid.position.set(x,-.17,0);root.add(skid);
  }
  const housing=new THREE.Mesh(new THREE.CylinderGeometry(.065,.065,L*.8,24),metal);housing.rotation.x=Math.PI/2;root.add(housing);
  return root;
}

function collectRotors(model, def) {
  const rotors = [];
  model.traverse((o) => {
    if (o.userData.role !== 'rotor') return;
    const worldQ = o.getWorldQuaternion(new THREE.Quaternion());
    let axis;
    if (Number.isInteger(o.userData.thruster_index)) {
      // Blender +Z local spin axis is glTF +Y after export's axis conversion.
      const t = def.thrusters?.[o.userData.thruster_index];
      axis = t
        ? point(t.axis).applyQuaternion(worldQ.clone().invert()).normalize()
        : new THREE.Vector3(0, 1, 0);
    } else {
      axis = new THREE.Vector3(...(o.userData.axis || [0, 0, 1]))
        .applyQuaternion(worldQ.clone().invert())
        .normalize();
    }
    rotors.push({
      o,
      base: o.quaternion.clone(),
      axis,
      pos: o.getWorldPosition(new THREE.Vector3()),
      ang: 0,
      thrusterIndex: o.userData.thruster_index,
    });
  });
  return rotors;
}

function findRotorNodes(root) {
  const rotors = [];
  root.traverse((o) => {
    if (o.userData.role === 'rotor') rotors.push(o);
  });
  return rotors;
}

function disposeObject(object) {
  object.traverse((o) => {
    o.geometry?.dispose?.();
    for (const material of [].concat(o.material || [])) {
      material?.dispose?.();
    }
  });
  object.removeFromParent();
}

const ROTOR_LODS = {
  falcon: FALCON_LOD,
  bluerov2_heavy: HEAVY_LOD,
};

// Metres. The title camera and the chase camera both sit near 4 m, where training X1 is already on LOD1.
// Closer than the next authored switch (and only while the mesh is visible) pulls the finer file.
const INITIAL_COVER_METRES = 4;
const COVER_DWELL_MS = 400;

function effectiveLodTable(levels, minLod) {
  const start = Math.max(0, Math.min(minLod, levels.length - 1));
  return levels.slice(start).map(function effectiveLevel(level, index) {
    return {
      url: level.url,
      distance: index === 0 ? 0 : level.distance,
    };
  });
}

/**
 * Load a rotor vehicle's LOD files into a THREE.LOD. Spinning rotors (and the
 * falcon arm, when the file has one) are lifted out of every level and kept at
 * the nearest loaded level's detail. options.lod >= 1 skips nearer static levels so
 * peer vehicles start at LOD1 and may still drop to LOD2 by distance.
 * Only the level that covers `coverMetres` is fetched up front. Further levels
 * load when ensureCover or a camera that draws the vehicle asks for them. Below high
 * quality the first level is also the finest that a camera can ask for.
 * Quality mode scales the authored distances (model_lod.js).
 */
async function loadRotorLod(levels, minLod, label, coverMetres) {
  const table = effectiveLodTable(levels, minLod);
  const wrap = new THREE.Group();
  wrap.name = label + 'Visual';
  const rotorRoot = new THREE.Group();
  rotorRoot.name = label + 'Rotors';
  wrap.add(rotorRoot);
  const lod = new THREE.LOD();
  lod.name = label + 'LOD';
  lod.frustumCulled = false;
  const initial = Number.isFinite(coverMetres) ? coverMetres : INITIAL_COVER_METRES;
  lod.userData.nearestCover = initial;
  wrap.add(lod);

  const have = new Array(table.length).fill(false);
  const pending = new Set();
  let alive = true;
  let rotorRank = Infinity;
  const probe = new THREE.Vector3();
  const seenFrom = new THREE.Vector3();
  let inRange = -1;
  let inRangeSince = 0;

  function attachNearestRotors(scene) {
    scene.updateMatrixWorld(true);
    for (const rotor of findRotorNodes(scene)) {
      rotorRoot.attach(rotor);
    }
  }

  function stripRotors(scene) {
    for (const rotor of findRotorNodes(scene)) disposeObject(rotor);
  }

  function stripArm(scene) {
    const arms = [];
    scene.traverse(function findArm(object) {
      if (object.name === 'arm_yaw') arms.push(object);
    });
    for (const arm of arms) disposeObject(arm);
  }

  function stealDetail(scene) {
    const incoming = findRotorNodes(scene);
    if (!rotorRoot.children.length) {
      attachNearestRotors(scene);
      return;
    }
    // Keep the rotor objects the rest of the viewer already holds. The finer file only
    // contributes geometry; the first set becomes the coarse fallback.
    const kept = new Map(rotorRoot.children.map(function byName(rotor) {
      return [rotor.name, rotor];
    }));
    for (const rotor of incoming) {
      const near = kept.get(rotor.name);
      const nearMeshes = [];
      const farMeshes = [];
      near?.traverse(function collectNear(object) {
        if (object.isMesh) nearMeshes.push(object);
      });
      rotor.traverse(function collectFar(object) {
        if (object.isMesh) farMeshes.push(object);
      });
      if (!near || nearMeshes.length !== farMeshes.length) continue;
      nearMeshes.forEach(function swap(mesh, i) {
        const coarse = mesh.geometry;
        const detailed = farMeshes[i].geometry;
        mesh.userData.levelGeometries = [coarse];
        mesh.userData.detailedGeometry = detailed;
        mesh.onBeforeRender = function followLevel() {
          const detailedNow = lod.getCurrentLevel() === 0;
          this.geometry = detailedNow ? this.userData.detailedGeometry : this.userData.levelGeometries[0];
        };
        farMeshes[i].geometry = null;
      });
    }
    for (const rotor of incoming) disposeObject(rotor);
  }

  function adopt(index, scene) {
    if (levels === HEAVY_LOD) fitCompactThrusters(scene);
    scene.name = `LOD${index}`;
    scene.userData.lodBaseDistance = table[index].distance;
    const first = !have.some(Boolean);
    if (first || index < rotorRank) {
      if (!first) {
        for (const level of lod.levels) stripArm(level.object);
      }
      stealDetail(scene);
      rotorRank = index;
    } else {
      // Coarser body only. Rotors stay on the finest loaded level (LOD2 reuses LOD1 blades).
      stripRotors(scene);
      stripArm(scene);
    }
    lod.addLevel(scene, table[index].distance);
    watchLodQuality(lod);
    have[index] = true;
  }

  async function ensureCover(distanceMetres) {
    if (!alive || !table.length) return;
    const index = levelIndexForDistance(table, distanceMetres);
    if (have[index] || pending.has(index)) return;
    pending.add(index);
    try {
      const gltf = await loadGLTF(table[index].url);
      if (!alive) return;
      adopt(index, gltf.scene);
    } catch (error) {
      console.warn(`${label} LOD unavailable (${table[index].url})`, error);
    } finally {
      pending.delete(index);
    }
  }

  // The renderer updates a LOD for every camera that draws it. (It never calls a group's own onBeforeRender, so that
  // cannot be the hook.) A level is fetched once the camera has stayed in its range for a moment: a view that only
  // passes by, such as the change from the pilot's view to the chase view, does not load the finest hull.
  lod.update = function followCamera(camera) {
    THREE.LOD.prototype.update.call(this, camera);
    probe.setFromMatrixPosition(this.matrixWorld);
    const seen = seenFrom.setFromMatrixPosition(camera.matrixWorld).distanceTo(probe) / camera.zoom;
    const metres = Math.max(seen, nearestCover(this));
    const index = levelIndexForDistance(table, metres);
    const now = performance.now();
    if (index !== inRange) {
      inRange = index;
      inRangeSince = now;
    }
    if (now - inRangeSince >= COVER_DWELL_MS) ensureCover(metres);
  };
  wrap.userData.ensureCover = ensureCover;
  wrap.userData.releaseLodStream = function releaseLodStream() {
    alive = false;
  };

  await ensureCover(initial);
  if (!have.some(Boolean)) throw new Error(`${label} LOD failed to load`);
  return wrap;
}

function loadTrainingX1Lod(minLod = 0, coverMetres) {
  return loadRotorLod(TRAINING_X1_LODS, minLod, 'Training', coverMetres);
}

// The training X1 files have their origin on the keel; this is the centre of gravity above it (cad/detailed_x1.py).
const TRAINING_X1_CENTRE = [0, 0.1925, 0];

function trainingX1Centre(model, loadError) {
  if (!loadError) return new THREE.Vector3(...TRAINING_X1_CENTRE);
  return new THREE.Box3().setFromObject(model).getCenter(new THREE.Vector3());
}

/**
 * Load an independent vehicle instance. Lighting intentionally lives outside root.
 * options.assets ('training' | 'generic') overrides the ?assets= query; options.lod picks a LOD.
 * options.coverDistance (metres) is the first level to fetch; omitted starts at 4 m (title and chase).
 * A camera that comes closer than that gets a finer level at high and ultra quality only.
 */
export async function createVehicleModel(definition='x1', options={}) {
  const id=typeof definition==='string'?definition:definition.id || 'x1';
  const def={...(defaults[id] || defaults.x1),...(typeof definition==='object'?definition:{})};
  const root=new THREE.Group(); root.name=`Vehicle ${id}`;
  const genericUrl = genericVehicleUrl(id, options.lod ?? 0, options.assets);
  // Generic visuals are authored about the CG with explicit thruster_index extras, like the fleet GLBs.
  const legacyX1 = id === 'x1' && !genericUrl;
  if (genericUrl) def.model = genericUrl;
  const cover = Number.isFinite(options.coverDistance) ? options.coverDistance : undefined;
  let model, loadError=null;
  try {
    if (legacyX1) model = await loadTrainingX1Lod(options.lod ?? 0, cover);
    else if (ROTOR_LODS[id]) model = await loadRotorLod(ROTOR_LODS[id], options.lod ?? 0, id, cover);
    else model = (await loadGLTF(def.model)).scene;
  } catch (e) {
    loadError = e;
    console.warn(`Vehicle model ${id} unavailable; using fallback`, e);
    model = fallback(id);
  }
  // The training X1 is authored about its keel; fleet GLBs are authored about CG.
  if (legacyX1) model.position.sub(trainingX1Centre(model, loadError));
  // Ducts, floats and frame that stand out of the hull the host collides with: see tether/hull_lift.js.
  if (def.cable_rest) model.userData.cable_rest = def.cable_rest;
  root.add(model); root.updateMatrixWorld(true);
  const rotors = collectRotors(model, def);
  if (legacyX1) matchLegacyRotors(rotors, def.thrusters);
  const arm=id==='falcon'?(bindModelArm(root,model) || await standInArm(def.arm_mount_body)):null;
  if(arm && arm.root.parent!==root) root.add(arm.root);
  const lampAnchors=(def.lamp_body || []).map((p) => ({position:point(p),direction:new THREE.Vector3(0,-.055,1).normalize()}));
  const cameraGimbal = model.getObjectByName('camera_gimbal') || null;
  const lampPivots = [0, 1].map((i) => model.getObjectByName(`lamp_pivot_${i}`)).filter(Boolean);
  const ensureCover = model.userData?.ensureCover || function coverAlreadyLoaded() {};
  return {root,model,rotors,arm,definition:def,loadError,lampAnchors,cameraGimbal,lampPivots,
    cameraAnchor:point(def.camera_body),tetherAnchor:point(def.gland_body),
    ensureCover,
    updateArm:(state) => arm?.update(state), dispose:() => disposeTree(root)};
}
