// The live 3D background behind every menu screen: the chosen dive site, the chosen vehicle on a turntable,
// and one camera pose per screen that the camera glides between. Owns the menu's WebGL renderer.
import * as THREE from 'three';
import { Environment } from '../environment.js';
import { buildStructures } from '../structures.js';
import { createVehicleModel } from '../vehicle_models.js';
import { releaseLodQuality } from '../model_lod.js';
import { placeSceneModelLow } from '../scene_models.js';
import { applyVehicleSticker } from '../vehicle_stickers.js';
import { applyVehicleTools } from '../career/tool_models.js';
import { automaticSceneDetail, configureRenderQuality, updateRenderQuality } from '../render_quality.js';
import { createPortrait } from './portrait.js';
import { createFrameGate } from '../prefs/display.js';
import { Humanoid } from '../humanoid.js';
import { loadCrewMember, spawnCrew } from '../crew/stage.js';
// Camera per screen: eye offset from the vehicle (metres, three.js axes); shift moves the vehicle right of
// the screen centre by that many metres (the menus sit on the left), lift raises the look point.
const POSES = {
  title: { eye: [-3.6, 1.1, 4.6], shift: 1.4, lift: 0.35, orbit: 0.03 },
  main: { eye: [-2.2, 0.7, 2.8], shift: 1.0, lift: 0.15, orbit: 0.019 },
  modes: { eye: [-2.3, 0.45, 3.0], shift: 0.9, lift: -0.3, orbit: 0 },
  hangar: { eye: [0.9, 0.35, 1.5], shift: 0.42, lift: 0, orbit: 0 },
  // Overview of the site itself: eye direction scaled by the site's extent, looking at its structures.
  sites: { eye: [-0.55, 0.42, 0.72], shift: 0, lift: -0.22, orbit: 0.02, site: true },
  preview: { eye: [-0.55, 0.42, 0.72], shift: 0, lift: 0, orbit: 0, site: true },
  training: { eye: [1.45, .48, 1.86], shift: 1.03, lift: -.04, orbit: 0 },
  fitting: { eye: [1.18, 0.47, 1.16], shift: 0.49, lift: 0, orbit: 0 },
  briefing: { eye: [-1.3, 0.5, -1.9], shift: 0.8, lift: 0.05, orbit: 0 },
  multiplayer: { eye: [-2.6, 1.2, 3.2], shift: 1.4, lift: 0.1, orbit: 0 },
  settings: { eye: [1.25, .44, 1.69], shift: .9, lift: -.08, orbit: 0 },
  shop: { eye: [0.9, 0.35, 1.5], shift: 0.42, lift: 0, orbit: 0 },
  launch: { eye: [-0.25, 0.12, -0.55], shift: 0, lift: -0.2, orbit: 0 },
};
const NARROW = 850;
// A clean water column for the vehicle showcase, at the depth and position of the jacket site.
// The journal and work order screens each build their own dive site. Anchor in NED metres.
export const SHOWCASE = {
  scene: 'jacket_inspection',
  anchor: [6.5, 1.0, 12.5],
  fog: ['#05202b', 4, 30],
  poses: {
    title: { eye: [.88, .26, 1.10], shift: .36, lift: -.015, orbit: 0 },
    main: { eye: [1.04, .31, 1.27], shift: .37, lift: -.04, orbit: 0 },
    // YX 裝備部: the vehicle close up, where the equipment goes.
    shop: { eye: [0.9, 0.3, -1.7], shift: 0.5, lift: 0.1, orbit: 0 },
  },
};

const P = function nedToThree(p, out = new THREE.Vector3()) {
  return out.set(-p[1], -p[2], p[0]);
};

// Reference half-diagonal of the vehicle the menu poses were framed for, in metres.
const FRAMED_RADIUS = 0.42;

function fitScale(root) {
  const size = new THREE.Box3().setFromObject(root).getSize(new THREE.Vector3());
  const radius = size.length() / 2;
  return Math.max(1, Math.min(3, radius / FRAMED_RADIUS));
}

function disposeTree(group) {
  releaseLodQuality(group);
  const geometries = new Set();
  const materials = new Set();
  group.traverse(function release(object) {
    if (object.geometry) geometries.add(object.geometry);
    const list = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of list) {
      if (material) materials.add(material);
    }
  });
  for (const geometry of geometries) geometry.dispose();
  for (const material of materials) material.dispose();
  group.clear();
}

/** Drop habitat clutter and loose rocks from the journal shot so piles / walls and the vehicle stay the subject. */
function journalWorld(world) {
  const obstacles = (world.obstacles || []).filter(function keep(obstacle) {
    if (obstacle.kind === 'habitat') return false;
    if (obstacle.type === 'snag' && obstacle.item === 'rock') return false;
    if (obstacle.kind === 'toe_rock' || obstacle.kind === 'scour_rock') return false;
    return true;
  });
  // Kelp and seagrass read as flat green slabs under soft lighting; keep fish only.
  const habitat = world.habitat ? {
    ...world.habitat,
    entities: (world.habitat.entities || []).filter(function living(entity) {
      return !['rock', 'kelp', 'seagrass', 'seastar'].includes(entity.kind);
    }),
  } : world.habitat;
  return {...world, obstacles, habitat};
}

// A close three-quarter view. Keep the pilot camera and the umbilical visible together.
const JOURNAL_MAIN = { eye: [.86, .4, 1.02], shift: .345, lift: -.015, orbit: 0 };

export function createStage(host, { quality = 'auto' } = {}) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const scene = new THREE.Scene();
  const SEA = ['#0c3342', 7, 36];
  scene.background = new THREE.Color(SEA[0]);
  scene.fog = new THREE.Fog(SEA[0], SEA[1], SEA[2]);
  // The vehicle's lamps, switched on for the showcase backdrop only.
  const lamps = new THREE.Group();
  for (const side of [-0.16, 0.16]) {
    const lamp = new THREE.SpotLight(0xfff0d8, 60, 22, 0.42, 0.55, 1.4);
    lamp.position.set(side, 0.05, 0.3);
    lamp.target.position.set(side * 4, -0.6, 6);
    lamps.add(lamp, lamp.target);
  }
  lamps.visible = false;
  scene.add(new THREE.HemisphereLight(0xc9eeff, 0x29362b, 2));
  const keyLight = new THREE.DirectionalLight(0xffffff, 3);
  keyLight.position.set(3, 7, 6);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.camera.near = 1;
  keyLight.shadow.camera.far = 60;
  keyLight.shadow.camera.left = -18;
  keyLight.shadow.camera.right = 18;
  keyLight.shadow.camera.top = 18;
  keyLight.shadow.camera.bottom = -18;
  scene.add(keyLight);
  const fill = new THREE.DirectionalLight(0x64c4dc, 2);
  fill.position.set(-4, 2, -1);
  scene.add(fill);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.className = 'menu-canvas';
  host.prepend(renderer.domElement);
  configureRenderQuality(renderer, quality);
  let qualityMode = quality;
  const camera = new THREE.PerspectiveCamera(42, innerWidth / innerHeight, 0.02, 5000);
  const structures = new THREE.Group();
  scene.add(structures);
  const dressing = new THREE.Group();
  scene.add(dressing);
  const anchor = new THREE.Vector3(0, -12, 0);
  const siteFocus = new THREE.Vector3(0, -12, 0);
  let siteExtent = 10;
  let seabed = -12;
  const eye = new THREE.Vector3();
  const look = new THREE.Vector3();
  const targetEye = new THREE.Vector3();
  const targetLook = new THREE.Vector3();
  let pose = POSES.title;
  let poseName = 'title';
  let snapped = false;
  let model = null;
  let foreground = null;
  let environment = null;
  let modelTicket = 0;
  let sceneTicket = 0;
  let elapsed = 0;
  let spin = 0.45;
  let spinVelocity = 0;
  let sticker = 'none';
  let toolModel = '';
  let tools = [];
  let showcase = false;
  let journal = '';
  let clearForeground = false;
  let still = false;
  let disposed = false;
  let raf = 0;
  let crewLib = null;
  let crewTicket = 0;
  // The fog set by setSea (SEA or SHOWCASE.fog); site cards widen it per frame and other poses restore it.
  let sea = SEA;
  // Large vehicles push the hangar camera back so they are never cropped (1 = the size the poses were set for).
  let modelScale = 1;
  let last = performance.now();
  const state = { modelReady: false, sceneReady: false, modelId: '', sceneKey: '' };

  function resize() {
    if (disposed) return;
    still = false;
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
  }
  async function setModel(id) {
    if (disposed) return;
    if (state.modelId === id && model) return;
    state.modelId = id;
    state.modelReady = false;
    const ticket = ++modelTicket;
    // The medium menu budget covers the 80k hull. Reserve the close-up mesh for explicit high quality.
    const detailed = qualityMode === 'high' || qualityMode === 'ultra';
    const next = await createVehicleModel(id, { lod: detailed ? 0 : 1, coverDistance: detailed ? 1.4 : 4 });
    if (ticket !== modelTicket || disposed) {
      next.dispose();
      return;
    }
    if (next.loadError) {
      next.dispose();
      throw next.loadError;
    }
    foreground?.dispose();
    model?.root.removeFromParent();
    model?.dispose();
    model = next;
    scene.add(model.root);
    model.root.add(lamps);
    model.root.traverse(function shade(object) {
      if (object.isMesh) object.castShadow = true;
    });
    modelScale = fitScale(model.root);
    foreground = createPortrait(model, scene);
    model.root.position.copy(anchor);
    model.updateArm({ joints: [0, -15, 30, -15], grip: 0.7 });
    applyVehicleSticker(model, sticker);
    if (id === toolModel) applyVehicleTools(model, tools);
    state.modelReady = true;
    still = false;
  }
  function setTools(id, mounted) {
    still = false;
    toolModel = id;
    tools = mounted;
    if (model?.definition.id === id) applyVehicleTools(model, mounted);
  }
  function setSticker(preset) {
    still = false;
    sticker = preset;
    if (model) applyVehicleSticker(model, preset);
  }
  // Where a site's interest is: its structures, else the living patch nearest the vehicle; and how far it spreads.
  function placeSiteFocus(world) {
    const points = [];
    for (const obstacle of world.obstacles || []) {
      if (obstacle.kind === 'habitat') continue;
      if (obstacle.type === 'cylinder') points.push(P(obstacle.p0).lerp(P(obstacle.p1), 0.5));
      else if (obstacle.type === 'box' || obstacle.type === 'ship_hull') points.push(P(obstacle.center));
      else if (obstacle.type === 'model') points.push(P(obstacle.origin));
    }
    if (!points.length) {
      const living = (world.habitat?.entities || []).filter(function showcase(entity) {
        return ['coral', 'seagrass', 'kelp'].includes(entity.kind);
      }).map(function position(entity) {
        return P(entity.pos);
      }).sort(function nearest(a, b) {
        return a.distanceTo(anchor) - b.distanceTo(anchor);
      });
      points.push(...living.slice(0, 12));
    }
    if (!points.length) points.push(anchor.clone());
    siteFocus.set(0, 0, 0);
    for (const point of points) siteFocus.add(point);
    siteFocus.divideScalar(points.length);
    seabed = -world.seabed_depth;
    const fittings = world.obstacles?.filter(ob => ['frayed_end', 'splice'].includes(ob.kind)) || [];
    if (fittings.length) {
      // Frame the gap or the joint at inspection scale. A full 26 m overview hides both in the silt.
      const tips = fittings.flatMap(ob => ob.kind === 'splice' ? [ob.p0, ob.p1] : [ob.p1]);
      siteFocus.set(0, 0, 0);
      for (const point of tips) siteFocus.add(P(point));
      siteFocus.divideScalar(tips.length);
      siteExtent = 2.3;
      return;
    }
    // Lift the look point off the sand so a half-buried wreck's deck stays in frame.
    siteFocus.y = Math.max(seabed + 4, Math.min(-2, siteFocus.y + 3));
    let spread = 0;
    for (const point of points) spread = Math.max(spread, point.distanceTo(siteFocus));
    // Single authored models need a mid-hull overview inside the menu fog far plane.
    const floor = spread > 1 ? 8 : 14;
    siteExtent = Math.max(floor, Math.min(26, spread * 1.3 + 6));
  }
  function placeAnchor(world) {
    if (showcase) {
      anchor.copy(P(SHOWCASE.anchor));
      return;
    }
    seabed = -world.seabed_depth;
    if (journal) {
      // Frame the working piles / walls, not a stray habitat patch that pulls the shot onto a rock.
      const piles = (world.obstacles || []).filter(function pile(obstacle) {
        return obstacle.type === 'cylinder' && (!obstacle.kind || obstacle.kind === 'pile');
      });
      if (piles[0]) {
        const pile = piles[0];
        const mid = P(pile.p0).lerp(P(pile.p1), 0.55);
        const out = new THREE.Vector3(mid.x, 0, mid.z).normalize();
        if (!Number.isFinite(out.x)) out.set(0, 0, -1);
        anchor.copy(mid).addScaledVector(out, -(pile.radius || 0.65) - 2.2);
        anchor.y = Math.max(seabed + 1.6, Math.min(-2.5, mid.y));
        return;
      }
      const wall = (world.obstacles || []).find(function pool(obstacle) {
        return obstacle.kind === 'pool_wall' || obstacle.type === 'wall';
      });
      if (wall?.p0) {
        anchor.copy(P(world.start_pos || [0, 0, 3]));
        // Sit the vehicle just off the pool floor so the spare cable reads as a short drape, not a pole.
        anchor.y = seabed + 1.35;
        return;
      }
    }
    anchor.copy(P(world.start_pos || [0, 0, 0]));
    anchor.y = -world.seabed_depth + 1.4;
    const living = (world.habitat?.entities || []).filter(function showcase(entity) {
      return ['coral', 'seagrass', 'kelp'].includes(entity.kind);
    }).sort(function nearest(a, b) {
      return Math.hypot(a.pos[0], a.pos[1]) - Math.hypot(b.pos[0], b.pos[1]);
    });
    if (living[0]?.pos) {
      anchor.copy(P(living[0].pos));
      anchor.y += 1.5;
    }
  }
  function setSea([color, near, far]) {
    sea = [color, near, far];
    scene.background.set(color);
    scene.fog.color.set(color);
    scene.fog.near = near;
    scene.fog.far = far;
  }
  function placeCrew(position, yaw) {
    if (!crewLib) return;
    const crew = crewLib.character
      ? spawnCrew(crewLib, crewLib.character)
      : new Humanoid(crewLib, {
        shirt: 0x2b3f55, pants: 0x2a2f36, vest: 0xff6a13, helmet: 0xf4f4ef,
      });
    crew.root.position.copy(position);
    crew.root.rotation.y = yaw;
    crew.play('Idle', {at: 0.4});
    crew.root.traverse(function shade(object) {
      if (object.isMesh) object.castShadow = true;
    });
    dressing.add(crew.root);
    dressing.userData.crew = crew;
  }
  function clearDressing() {
    const crew = dressing.userData.crew;
    if (crew) {
      crew.root.removeFromParent();
      dressing.userData.crew = null;
    }
    disposeTree(dressing);
  }
  function dressJournal(world) {
    clearDressing();
    const ticket = ++crewTicket;
    if (!journal) return;
    const deck = (world.obstacles || []).find(function jetty(obstacle) {
      return obstacle.kind === 'deck';
    });
    if (deck?.center) {
      const spot = P(deck.center);
      spot.y += 0.02;
      placeCrew(spot, Math.PI * 0.7);
    }
    // Humanoid loads asynchronously; refresh dressing once when the library arrives.
    if (!crewLib && deck?.center) {
      loadCrewMember('fang_qing').catch(function fallback() {
        return Humanoid.load('models/worker.glb');
      }).then(function ready(lib) {
        if (disposed || ticket !== crewTicket || !lib) return;
        crewLib = lib;
        dressJournal(world);
        refreshDressing();
      }).catch(function ignored() {});
    }
  }
  // entry: a scene_previews.json entry; showcase: frame it as the title backdrop (SHOWCASE) instead.
  function setScene(entry, { showcase: hero = false, journal: chapter = '', workOrder = false } = {}) {
    if (!entry || disposed) return;
    // A work order shares the journal's uncluttered foreground. Never centre its hull on a kelp blade.
    // Changing between this view and the full site must also invalidate the cached environment.
    const clear = Boolean(chapter || workOrder);
    const reuse = state.sceneKey === entry.key && clear === clearForeground &&
      hero === showcase && !!chapter === !!journal;
    if (reuse && journal === chapter) return;
    clearForeground = clear;
    journal = chapter;
    still = false;
    keyLight.color.set(journal === 'prologue' ? 0xd8f9ff : journal === 'ch2' ? 0xb4cad4 : 0xffffff);
    showcase = hero;
    lamps.visible = hero || !!journal;
    setPose(poseName);
    const seas = {prologue: ['#105365', .75, 7.5], ch1: ['#284a4b', 4, 34], ch2: ['#15383f', 2, 22]};
    setSea(seas[journal] || (hero ? SHOWCASE.fog : SEA));
    const source = clear ? journalWorld(entry.world) : entry.world;
    if (reuse) {
      placeAnchor(source);
      placeSiteFocus(source);
      dressJournal(source);
      snapped = false;
      return;
    }
    state.sceneKey = entry.key;
    const ticket = ++sceneTicket;
    environment?.dispose();
    environment = null;
    disposeTree(structures);
    // In the title portrait, the site meshes were entirely behind the blue fog but still drew
    // and animated every frame. Do not construct them until we actually leave the showcase.
    if (hero) {
      placeAnchor(source);
      clearDressing();
      crewTicket++;
      snapped = false;
      state.sceneReady = true;
      return;
    }
    environment = new Environment(scene, source, { detail: backdropDetail() });
    // Journal shots use medium structures so piles read as round concrete with fouling, not flat green plates.
    const structureDetail = journal ? 'medium' : 'low';
    const built = buildStructures(source, { detail: structureDetail });
    built.group.traverse(function shade(object) {
      if (!object.isMesh) return;
      object.castShadow = true;
      object.receiveShadow = true;
    });
    structures.add(built.group);
    for (const obstacle of source.obstacles || []) {
      if (obstacle.type === 'model') {
        // Menu background loads one reduced authored LOD (scene_models.js placeSceneModelLow), never the full mesh.
        placeSceneModelLow(obstacle, structures, P, function current() {
          return ticket === sceneTicket && !disposed;
        }, refreshDressing);
      }
    }
    placeAnchor(source);
    placeSiteFocus(source);
    dressJournal(source);
    snapped = false;
    state.sceneReady = true;
    environment.fishSchools?.ready?.then(function settled() {
      if (ticket === sceneTicket && !disposed) refreshDressing();
    }).catch(function noModels() {});
  }
  // The low-quality journal takes one still with the loaded hull. Do not redraw it as
  // background schools or distant deck crew stream in. They appear at the next user action.
  function refreshDressing() {
    if (pose !== JOURNAL_MAIN || backdropDetail() !== 'low') still = false;
  }
  // Follow the dive on low-power hardware and cap site previews at medium detail.
  function backdropDetail() {
    if (qualityMode === 'performance' || qualityMode === 'low') return 'low';
    if (qualityMode === 'auto' && automaticSceneDetail(renderer) === 'low') return 'low';
    return 'medium';
  }
  function setPose(name) {
    still = false;
    poseName = name;
    if (journal && name === 'main') pose = JOURNAL_MAIN;
    else pose = (showcase && SHOWCASE.poses[name]) || POSES[name] || POSES.main;
    dressing.visible = Boolean(journal) && name === 'main';
  }
  // value: −1..1 from the stick or a pointer drag; turns the turntable with a little momentum.
  function rotate(value, dt) {
    if (value) still = false;
    spinVelocity = value * 2.4;
    spin += spinVelocity * dt;
  }
  function poseTargets() {
    const narrow = innerWidth < NARROW;
    const orbit = reduced ? 0 : elapsed * pose.orbit;
    const up = new THREE.Vector3(0, 1, 0);
    const offset = new THREE.Vector3(...pose.eye).applyAxisAngle(up, orbit);
    if (narrow) offset.multiplyScalar(1.3);
    const portrait = pose === JOURNAL_MAIN || pose === SHOWCASE.poses.title || pose === POSES.settings ||
      pose === POSES.training || pose === SHOWCASE.poses.main;
    // The forward arm sits lower than the buoyancy blocks and reaches towards the camera.
    const extended = portrait && model?.arm;
    const housing = portrait && model?.cameraGimbal;
    const framing = extended ? .92 : housing ? .83 : .77;
    const fit = portrait ? Math.max(1, modelScale * framing) :
      pose === POSES.hangar || pose === POSES.fitting ? modelScale : 1;
    offset.multiplyScalar(fit);
    const forward = offset.clone().negate().normalize();
    const right = new THREE.Vector3().crossVectors(forward, up).normalize();
    // Flexible horizontal coverage on ultrawide and 4:3 monitors. Keep the hull clear of the left text.
    const aspect = camera.aspect / (16 / 9);
    if (portrait && aspect < 1) offset.multiplyScalar(1 / aspect);
    const shift = narrow ? 0 : pose.shift * fit * (portrait ? Math.max(1, aspect) : 1);
    const lift = pose.lift + (narrow ? .45 : 0) - (extended ? .14 : housing ? .055 : 0);
    if (pose.site) {
      targetEye.copy(siteFocus).addScaledVector(offset, siteExtent);
      targetEye.y = Math.max(seabed + 1, Math.min(-1, targetEye.y));
      targetLook.copy(siteFocus).addScaledVector(up, pose.lift * siteExtent);
      return;
    }
    targetEye.copy(anchor).add(offset);
    targetLook.copy(anchor).addScaledVector(right, -shift).addScaledVector(up, lift);
  }
  const skipFrame = createFrameGate();
  let firstModelFrame = true;
  function frame(now) {
    if (disposed) return;
    raf = requestAnimationFrame(frame);
    const covered = document.getElementById('cinematicPlayer');
    if (covered) last = now;
    if (covered || still || skipFrame(now)) return;
    const seconds = (now - last) / 1000;
    const dt = Math.min(0.05, seconds);
    last = now;
    updateRenderQuality(renderer, seconds, { suspended: !state.modelReady || !state.sceneReady });
    if (!reduced) elapsed += dt;
    if (model) {
      model.root.position.copy(anchor);
      model.root.position.y += Math.sin(elapsed * 0.6) * 0.03;
      if (!reduced && Math.abs(spinVelocity) < 0.01 && pose === POSES.hangar) spin += dt * 0.12;
      spinVelocity *= Math.exp(-dt * 4);
      // The showcase vehicle faces the camera three-quarters on, lamps towards the viewer and the jacket.
      const portrait = pose === JOURNAL_MAIN || pose === SHOWCASE.poses.title;
      const facing = portrait ? foreground.yaw : pose === POSES.fitting ? .25 : showcase ? Math.PI * -0.1 : spin;
      model.root.rotation.z = portrait ? -.045 : 0;
      // The training grid covers the middle of the frame. A vehicle cut in half by a card is worse than none.
      model.root.visible = pose !== POSES.training;
      foreground.update(portrait, anchor, elapsed);
      model.root.rotation.y = facing + (pose === POSES.hangar ? 0 : Math.sin(elapsed * 0.18) * (portrait ? .085 : .18));
    }
    poseTargets();
    // Reduced motion and low quality only need another frame on a scene or input change.
    // Keep the live turntable, launch and site inspection responsive.
    const stationary = !pose.site && pose !== POSES.hangar && pose !== POSES.launch;
    const holdShot = stationary && (reduced || backdropDetail() === 'low');
    if (!snapped || reduced || holdShot) {
      eye.copy(targetEye);
      look.copy(targetLook);
      snapped = true;
    } else {
      // Real elapsed time, not the capped frame step, so a slow renderer still arrives at the pose.
      const blend = 1 - Math.exp(-Math.min(1, seconds) * 2.6);
      eye.lerp(targetEye, blend);
      look.lerp(targetLook, blend);
    }
    camera.position.copy(eye);
    camera.lookAt(look);
    if (model?.ensureCover) {
      const live = camera.position.distanceTo(model.root.position);
      const aimed = targetEye.distanceTo(model.root.position);
      model.ensureCover(Math.min(live, aimed));
    }
    // Site overview cards need a longer fog reach than the hangar turntable.
    if (pose.site) {
      scene.fog.near = Math.max(4, siteExtent * 0.35);
      scene.fog.far = Math.max(40, siteExtent * 3);
    } else {
      scene.fog.near = sea[1];
      scene.fog.far = sea[2];
    }
    environment?.update(dt, camera, new THREE.Vector3(0.1, 0, 0));
    dressing.userData.crew?.update?.(dt);
    if (state.modelReady && firstModelFrame) {
      firstModelFrame = false;
      const start = performance.now();
      renderer.render(scene, camera);
      performance.measure('rov-model-first-render', { start });
    } else {
      renderer.render(scene, camera);
    }
    still = holdShot && state.modelReady && state.sceneReady;
  }
  function dispose() {
    if (disposed) return;
    disposed = true;
    cancelAnimationFrame(raf);
    removeEventListener('resize', resize);
    environment?.dispose();
    environment = null;
    foreground?.dispose();
    model?.root.removeFromParent();
    model?.dispose();
    model = null;
    disposeTree(structures);
    clearDressing();
    // dispose() drops GPU objects but keeps the WebGL context. A second context on the dive page
    // then doubles software-GL frame time and the cold-open pilot flies into the jacket.
    renderer.forceContextLoss();
    renderer.dispose();
    renderer.domElement.remove();
  }
  resize();
  addEventListener('resize', resize);
  raf = requestAnimationFrame(frame);
  return {
    renderer,
    scene,
    camera,
    state,
    setModel,
    setScene,
    setSticker,
    setTools,
    setPose,
    rotate,
    dispose,
    configureQuality(mode) {
      still = false;
      qualityMode = mode;
      configureRenderQuality(renderer, mode);
    },
    get showcase() {
      return showcase;
    },
    get stickerMeshes() {
      return model?.stickerGroup?.children.length || 0;
    },
  };
}

// Keep the full menu navigable on systems where even a minimum WebGL context is unavailable.
export function staticStage() {
  const state = { modelReady: true, sceneReady: true, sceneKey: '' };
  return {
    state,
    showcase: false,
    setScene(entry, options = {}) {
      state.sceneKey = entry?.key;
      this.showcase = !!options.showcase;
    },
    async setModel() {},
    setSticker() {},
    setTools() {},
    setPose() {},
    rotate() {},
    configureQuality() {},
    dispose() {},
  };
}
