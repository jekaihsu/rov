// Deterministic daylight review of the production crew on the production workboat.
// This page shares the game's renderer, daylight, rig, animation and material paths.
import * as THREE from 'three';
import {actionPose} from './actions.js';
import {createCrewRadio} from './props.js';
import {addScreenProp} from './screen_prop.js';
import {loadCrewMember, loadCrewLibs, spawnCrew, guardCrewCamera} from './stage.js';
import {DECK_FOUR} from './roster.js';
import {DeployIntro, placeWorkBoat} from '../deploy_intro.js';
import {createDaylight} from '../fx/daylight.js';
import {loadGLTF} from '../glb.js';

const WORK = {
  lin_cen: 'radio', zhou_kai: 'cable', fang_qing: 'grab',
  ma_li: 'screen', yeh_li: 'point', weng_ci: 'radio',
};
const params = new URLSearchParams(location.search);
const id = params.get('id') || 'lin_cen';
const shot = params.get('shot') === 'work' ? 'work' : 'full';
const renderer = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true});
renderer.setPixelRatio(1);
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1;
// Match the game's medium tier: one daylight colour pass, no shadow-map pass.
renderer.shadowMap.enabled = false;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const upAxis = new THREE.Vector3(0, 1, 0);
const daylight = createDaylight(scene);
const camera = new THREE.PerspectiveCamera(32, window.innerWidth / window.innerHeight, 0.05, 6000);

function mat(color, roughness = 0.75) {
  return new THREE.MeshStandardMaterial({color, roughness});
}

function box(parent, size, position, material) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size), material);
  mesh.position.set(...position);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function tube(parent, points, radius, material) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)));
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, 32, radius, 6, false), material);
  mesh.castShadow = true;
  parent.add(mesh);
  return mesh;
}

// Unmarked work props give the poses their real contact points. No imaginary gripping in empty space.
let vehicleTemplate = null;

function workProps(human, action) {
  const props = new THREE.Group();
  props.name = 'WorkContactProps';
  human.root.add(props);
  const dark = mat(0x252b2d);
  const yellow = mat(0xb69625);
  const steel = mat(0x788085, 0.4);
  if (action === 'radio') {
    const radio = createCrewRadio(human);
    radio.update();
    props.attach(radio.group);
  }
  if (action === 'screen') {
    addScreenProp(props, human, {measureOnly: id === 'ma_li'});
  }
  if (action === 'cable') {
    const left = human.root.worldToLocal(human.b.MiddleHandL.getWorldPosition(new THREE.Vector3()));
    const right = human.root.worldToLocal(human.b.MiddleHandR.getWorldPosition(new THREE.Vector3()));
    tube(props, [[-0.7, 0.04, -0.3], [0.08, 0.5, 0.29], left.toArray(), right.toArray(),
      [-0.35, 0.45, 0.8], [-0.55, 0.05, 1.3]], 0.0065, yellow);
  }
  if (action === 'grab' && vehicleTemplate) {
    const vehicle = vehicleTemplate.clone(true);
    vehicle.traverse(function shared(node) {
      if (node.isMesh) node.userData.reviewShared = true;
    });
    const bounds = new THREE.Box3().setFromObject(vehicle);
    const size = bounds.getSize(new THREE.Vector3());
    const center = bounds.getCenter(new THREE.Vector3());
    // The same production observation ROV, placed on a waist-height service cradle.
    const scale = 0.55 / size.x;
    vehicle.scale.multiplyScalar(scale);
    vehicle.position.set(-center.x * scale, 0.68 - center.y * scale, 0.62 - center.z * scale);
    props.add(vehicle);
    box(props, [0.52, 0.035, 0.42], [0, 0.49, 0.62], steel);
    for (const x of [-0.2, 0.2]) {
      box(props, [0.035, 0.47, 0.035], [x, 0.235, 0.62], steel);
    }
  }
  return props;
}

function skinPoints(human) {
  const points = new Map();
  human.root.updateMatrixWorld(true);
  human.model.traverse(function updateSkeleton(node) {
    if (node.isSkinnedMesh) node.skeleton.update();
  });
  human.model.traverse(function vertices(node) {
    if (!node.isMesh) return;
    const list = [];
    for (let i = 0; i < node.geometry.attributes.position.count; i += 1) {
      const point = new THREE.Vector3();
      node.getVertexPosition(i, point);
      point.applyMatrix4(node.matrixWorld);
      list.push(point);
    }
    points.set(node.uuid, list);
  });
  return points;
}

function inspect(human, rest) {
  const points = skinPoints(human);
  let maxVestStretch = 1;
  let maxBodyStretch = 1;
  let maxBodyEdgeExpansion = 0;
  let minY = Infinity;
  let maxY = -Infinity;
  let invalid = 0;
  let worstBodyEdge = null;
  let triangles = 0;
  let textured = 0;
  let vestArmWeights = 0;
  let textureEdge = 0;
  human.model.traverse(function meshStats(node) {
    if (!node.isMesh) return;
    const geometry = node.geometry;
    const index = geometry.index;
    const p = points.get(node.uuid);
    const original = rest.get(node.uuid);
    const vest = /^(Vest|VestTape)$/.test(node.material.name);
    triangles += (index ? index.count : p.length) / 3;
    for (const point of p) {
      if (![point.x, point.y, point.z].every(Number.isFinite)) invalid += 1;
      minY = Math.min(minY, point.y);
      maxY = Math.max(maxY, point.y);
    }
    if (node.material.normalMap) textured += 1;
    for (const key of ['map', 'normalMap', 'roughnessMap']) {
      const image = node.material[key]?.image;
      if (image) textureEdge = Math.max(textureEdge, image.width || 0, image.height || 0);
    }
    if (vest && node.isSkinnedMesh) {
      const joints = geometry.attributes.skinIndex;
      const weights = geometry.attributes.skinWeight;
      for (let i = 0; i < weights.count; i += 1) {
        for (let j = 0; j < 4; j += 1) {
          const bone = node.skeleton.bones[joints.getComponent(i, j)];
          if (/Arm|Shoulder|Hand|Palm|Finger|Thumb/.test(bone.name)) {
            vestArmWeights += weights.getComponent(i, j);
          }
        }
      }
    }
    const count = index ? index.count : p.length;
    for (let i = 0; i < count; i += 3) {
      const face = [0, 1, 2].map((j) => index ? index.getX(i + j) : i + j);
      for (let j = 0; j < 3; j += 1) {
        const a = face[j];
        const b = face[(j + 1) % 3];
        const before = original[a].distanceTo(original[b]);
        if (before < 0.002) continue;
        const ratio = p[a].distanceTo(p[b]) / before;
        if (!vest) maxBodyEdgeExpansion = Math.max(maxBodyEdgeExpansion, p[a].distanceTo(p[b]) - before);
        if (vest) maxVestStretch = Math.max(maxVestStretch, ratio);
        else if (ratio > maxBodyStretch) {
          maxBodyStretch = ratio;
          worstBodyEdge = {material: node.material.name, a, b, before, after: p[a].distanceTo(p[b]),
            from: p[a].toArray(), to: p[b].toArray()};
        }
      }
    }
  });
  return {triangles, textured, textureEdge, invalid, minY, maxY, maxVestStretch, maxBodyStretch,
    maxBodyEdgeExpansion, vestArmWeights, worstBodyEdge};
}

try {
  const [assets, lib, vehicle] = await Promise.all([
    DeployIntro.loadBoatAssets('models/', {tier: 'medium'}), loadCrewMember(id),
    loadGLTF('models/observation_rov.glb'),
  ]);
  vehicleTemplate = vehicle.scene;
  if (!assets.boat) throw new Error('production workboat missing');
  const boat = placeWorkBoat(assets, [0, 0, 0], [-10, 0, 0]);
  boat.position.set(0, 0, 0);
  boat.rotation.set(0, Math.PI, 0);
  scene.add(boat);
  const deck = boat.userData.deckY;
  const human = spawnCrew(lib, lib.character);
  human.root.position.set(id === 'ma_li' ? 0.95 : 0.1, deck,
    boat.userData.sternZ + (id === 'ma_li' ? 3.95 : 1.8));
  boat.add(human.root);
  const rest = skinPoints(human);
  human.play('Idle', {fade: 0});
  let props = null;
  camera.position.set(id === 'ma_li' ? 4.1 : 2.65, deck + 1.68,
    human.root.position.z + (id === 'ma_li' ? 1.4 : 3.6)).applyAxisAngle(upAxis, Math.PI);
  const look = new THREE.Vector3(human.root.position.x, deck + 1.04, human.root.position.z + 0.1)
    .applyAxisAngle(upAxis, Math.PI);
  camera.lookAt(look);
  guardCrewCamera(camera, look, [{human}]);
  const world = {scenario: {water_type: 'shelf'}};
  daylight.update({camera, world, dt: 12, renderer});
  // Tighten the production sun shadow for this medium deck shot (same 1024² map).
  daylight.sun.shadow.camera.left = -6;
  daylight.sun.shadow.camera.right = 6;
  daylight.sun.shadow.camera.top = 6;
  daylight.sun.shadow.camera.bottom = -6;
  daylight.sun.shadow.camera.updateProjectionMatrix();

  window.__crewSeatContact = function seatContact() {
    const points = skinPoints(human);
    const candidates = [];
    let triangleIntersections = 0;
    const seat = new THREE.Box3(new THREE.Vector3(-0.199, 0.425, -0.179),
      new THREE.Vector3(0.199, 0.475, 0.179));
    const triangle = new THREE.Triangle();
    human.model.traverse(function pants(node) {
      if (!node.isMesh || node.material.name !== 'Pants') return;
      const local = points.get(node.uuid).map((point) => human.root.worldToLocal(point.clone()));
      const index = node.geometry.index;
      const count = index ? index.count : local.length;
      for (let i = 0; i < count; i += 3) {
        const a = index ? index.getX(i) : i;
        const b = index ? index.getX(i + 1) : i + 1;
        const c = index ? index.getX(i + 2) : i + 2;
        triangle.set(local[a], local[b], local[c]);
        if (seat.intersectsTriangle(triangle)) triangleIntersections += 1;
      }
      for (const point of local) {
        if (Math.abs(point.x) < 0.199 && Math.abs(point.z) < 0.179 && point.y > 0.25 && point.y < 0.7) {
          candidates.push(point.toArray());
        }
      }
    });
    candidates.sort((a, b) => a[1] - b[1]);
    return {lowest: candidates.slice(0, 8), count: candidates.length, triangleIntersections,
      supportGap: candidates.length ? candidates[0][1] - 0.475 : null,
      insideSeat: candidates.filter((point) => point[1] > 0.425 && point[1] < 0.475).length};
  };
  window.__crewClipRepeat = function repeatClip() {
    const frames = [];
    for (const dt of [0, 0, 1 / 60]) {
      human.update(dt, {});
      frames.push(['L', 'R'].map((side) => human.root.worldToLocal(human.hand(side)).toArray()));
    }
    return frames;
  };
  window.__crewFloor = function floorContact() {
    const ray = new THREE.Raycaster();
    return ['L', 'R'].map(function foot(side) {
      const position = human.b[`Foot${side}`].getWorldPosition(new THREE.Vector3());
      position.y += 0.2;
      ray.set(position, new THREE.Vector3(0, -1, 0));
      const hits = ray.intersectObject(boat, true).filter(function deckHit(hit) {
        let node = hit.object;
        while (node) {
          if (node === human.root) return false;
          node = node.parent;
        }
        return true;
      });
      return hits.slice(0, 3).map((hit) => ({name: hit.object.name, y: hit.point.y, distance: hit.distance}));
    });
  };
  let reviewAngle = 'front';
  function frameReviewCamera() {
    const offsets = {front: [2.65, 1.68, 3.6], side: [4.4, 1.6, 0.2], back: [-3.4, 1.68, -2.9]};
    const offset = id === 'ma_li' && reviewAngle === 'front' ? [4.1, 1.68, 1.4]
      : offsets[reviewAngle] || offsets.front;
    camera.position.set(offset[0], deck + offset[1], human.root.position.z + offset[2])
      .applyAxisAngle(upAxis, Math.PI);
    look.set(id === 'ma_li' ? human.root.position.x : 0, deck + 1.04, human.root.position.z + 0.1)
      .applyAxisAngle(upAxis, Math.PI);
    camera.lookAt(look);
  }
  window.__crewAngle = function angle(side) {
    reviewAngle = side;
    frameReviewCamera();
    daylight.update({camera, world, renderer});
    renderer.render(scene, camera);
  };

  window.__crewFrame = function frame(action, time = 0.85, render = true) {
    if (id === 'ma_li') {
      human.root.position.z = boat.userData.sternZ + (action === 'screen' ? 3.95 : 3.2);
      frameReviewCamera();
    }
    const posed = actionPose(action, time, human.height);
    human.action.time = time;
    human.update(0, posed.pose);
    if (props) {
      props.traverse(function release(node) {
        if (!node.isMesh || node.userData.reviewShared) return;
        node.geometry.dispose();
        node.material.dispose();
      });
      props.removeFromParent();
    }
    props = workProps(human, action);
    const stats = inspect(human, rest);
    if (render) renderer.render(scene, camera);
    const hands = ['L', 'R'].map((side) => human.root.worldToLocal(human.hand(side)).toArray());
    return {id, shot, action, deck, hands, screenContact: props.userData.screenContact, ...stats,
      seatContact: action === 'screen' ? window.__crewSeatContact() : null,
      draws: renderer.info.render.calls,
      sceneTriangles: renderer.info.render.triangles};
  };
  window.__crewFour = async function four() {
    props?.removeFromParent();
    human.root.visible = false;
    const cast = [];
    for (const [i, member] of DECK_FOUR.entries()) {
      const memberLib = await loadCrewMember(member);
      const figure = spawnCrew(memberLib, memberLib.character);
      figure.root.position.set(i % 2 ? 0.72 : -0.72, deck, boat.userData.sternZ + 1.25 + Math.floor(i / 2) * 1.5);
      boat.add(figure.root);
      figure.play('Idle', {fade: 0});
      figure.update(0, actionPose('idle', 0.85, figure.height).pose);
      cast.push(figure);
    }
    camera.position.set(4.1, deck + 3, boat.userData.sternZ - 4.4).applyAxisAngle(upAxis, Math.PI);
    camera.lookAt(new THREE.Vector3(0, deck + 0.95, boat.userData.sternZ + 2.1).applyAxisAngle(upAxis, Math.PI));
    daylight.update({camera, world, renderer});
    window.__perfProbe?.reset();
    for (let frame = 0; frame < 4; frame += 1) {
      await new Promise(function draw(resolve) {
        requestAnimationFrame(function frame() {
          renderer.render(scene, camera);
          resolve();
        });
      });
    }
    let meshes = 0;
    for (const figure of cast) {
      figure.model.traverse(function countMeshes(node) {
        if (node.isSkinnedMesh) meshes += 1;
      });
    }
    return {people: cast.length, skinnedMeshes: meshes, draws: renderer.info.render.calls,
      triangles: renderer.info.render.triangles, profile: window.__perfProbe?.snapshot(4)};
  };
  window.__crewLaunch = async function launchReview() {
    boat.visible = false;
    const loaded = await loadCrewLibs();
    const launchAssets = {...assets, human: loaded.worker, crew: loaded.crew};
    const intro = new DeployIntro(scene, {spool: [0, 0, 0], start: [-10, 0, 6], assets: launchAssets});
    const launchRest = new Map(intro.people.map((member) => [member.id, skinPoints(member.human)]));
    const rov = vehicleTemplate.clone(true);
    scene.add(rov);
    intro.play(rov, camera, function complete() {});
    window.__crewLaunchFrame = function launchFrame(time) {
      intro.t = time;
      intro.update(0);
      daylight.update({camera, world, renderer});
      renderer.render(scene, camera);
      return intro.people.map((member) => ({id: member.id, time, ...inspect(member.human, launchRest.get(member.id))}));
    };
    return window.__crewLaunchFrame(0.85);
  };
  window.__crewReady = window.__crewFrame(shot === 'work' ? WORK[id] : 'idle');
} catch (error) {
  window.__crewError = String(error?.stack || error);
}
