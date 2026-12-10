// Stage the training watch against the host's active beat and live vehicle telemetry.
import {showCableHandover} from './cable_handover.js';
import * as THREE from 'three';
import {playBoard} from './cinematic/player.js';
import {buildCableShip} from './cinematic/cable_ship.js';
import {beatDecision, idleReminder} from './beat_director.js';
import {createBeatStage, establishingShot, presentStage} from './beat_stage.js';
import {createCinematicLook} from './cutscene_look.js';
import {STRINGS as POOL} from './prologue_copy.js';
import {STRINGS as CABLE} from './cable_copy.js';
import {actionCaps, axisCaps} from '../play/onboarding.js';
import {deviceFamily} from '../input/glyphs.js';
import {installVoice} from '../audio/voice.js';
import {getLanguage} from '../i18n/index.js';
import {getFidelity} from '../fidelity.js';
import {licenceSerial, showLicenceAward} from '../brand/licence_award.js';
import {showTitleCard} from '../brand/chapter_card.js';
import {chapterCardData} from '../brand/chapters.js';

// Pile 2 (NED metres) carries the number plate the first photo station frames. The crab pot and the shackle are
// photographed as they are: they need no label.
const PILE_PLATE = Object.freeze({north: 6.0, east: 0.0, radius: .65, depth: 2.8, label: '2'});
// Long-lens shot from the work-boat deck out past the breakwater head (three.js metres, see harbor_shallows_scene).
const AIS_SHOT = Object.freeze({eye: [.6, 2.3, -6.2], from: [22, 4.5, -130], to: [40, 6, -172], fov: [28, 20]});
// The ship of the AIS line: K2's cable-ship hull (no name, no livery) under way out of the harbour mouth. It comes
// out past the breakwater head, bow first, during the long-lens shot. Three.js metres; heading turns its bow to +x.
const AIS_SHIP = Object.freeze({from: [28, 0, -186], to: [48, 0, -186], heading: Math.PI / 2});
// The establishing shot cuts below the surface for its last part: low and behind the vehicle hanging under the
// boat, the tether rising to it and the mud bed below (the beautified look of the cutscene exception). Offsets from
// the vehicle (three.js metres).
const UNDER_SHOT = Object.freeze({
  cut: .55,
  eye: [[1.4, -.5, -2.6], [1.0, -.6, -2.1]],
  look: [[-.2, -.5, 3.5], [-.2, -.6, 4]],
  fov: [62, 56],
});
// How far the page clock may run ahead of the host's beat time (state messages arrive at about 20 Hz).
const SHOT_LEAD_S = .25;

function plateTexture(label) {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 192;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#d6d2c0';
  ctx.fillRect(0, 0, 256, 192);
  ctx.strokeStyle = '#1d2326';
  ctx.lineWidth = 10;
  ctx.strokeRect(12, 12, 232, 168);
  ctx.fillStyle = '#1d2326';
  ctx.font = 'bold 132px sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(label, 128, 146);
  // Slime and early growth creep in from the edges of a plate that has been in the water a season.
  ctx.fillStyle = 'rgba(72, 92, 58, .35)';
  for (let i = 0; i < 26; i++) {
    const edge = i % 4;
    const x = edge === 1 ? 236 + (i % 3) * 6 : edge === 3 ? 6 + (i % 3) * 5 : 10 + (i * 37) % 236;
    const y = edge === 0 ? 8 + (i % 3) * 5 : edge === 2 ? 178 - (i % 3) * 5 : 10 + (i * 53) % 172;
    ctx.beginPath();
    ctx.arc(x, y, 5 + (i * 7) % 11, 0, Math.PI * 2);
    ctx.fill();
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return map;
}

/** Enamel number plate wrapped on the face of pile 2 that looks back toward the launch lane. */
function pilePlate() {
  const {north, east, radius, depth, label} = PILE_PLATE;
  const arc = .62 / radius;
  const shell = new THREE.CylinderGeometry(radius + .014, radius + .014, .46, 12, 1, true, Math.PI - arc / 2, arc);
  const material = new THREE.MeshStandardMaterial({map: plateTexture(label), roughness: .85, metalness: 0});
  const plate = new THREE.Mesh(shell, material);
  plate.position.set(-east, -depth, north);
  return plate;
}

function aisShot(camera, progress) {
  const k = Math.min(1, Math.max(0, progress));
  camera.position.set(...AIS_SHOT.eye);
  const look = new THREE.Vector3(...AIS_SHOT.from).lerp(new THREE.Vector3(...AIS_SHOT.to), k);
  camera.up.set(0, 1, 0);
  camera.lookAt(look);
  camera.fov = AIS_SHOT.fov[0] + (AIS_SHOT.fov[1] - AIS_SHOT.fov[0]) * k;
  camera.updateProjectionMatrix();
}

/** Below the surface behind the vehicle: the tether and the bed fading into the water ahead. */
function underShot(camera, rovG, progress) {
  const k = Math.min(1, Math.max(0, progress));
  const lerp = ([a, b]) => new THREE.Vector3(...a).lerp(new THREE.Vector3(...b), k);
  camera.position.copy(rovG.position).add(lerp(UNDER_SHOT.eye));
  camera.up.set(0, 1, 0);
  camera.lookAt(rovG.position.clone().add(lerp(UNDER_SHOT.look)));
  camera.fov = UNDER_SHOT.fov[0] + (UNDER_SHOT.fov[1] - UNDER_SHOT.fov[0]) * k;
  camera.updateProjectionMatrix();
}

/** Boat-stern establishing shot: from the work-boat transom above the water, then a cut below it. */
function sternLaunchShot(camera, rovG, spool, progress) {
  if (progress >= UNDER_SHOT.cut) return underShot(camera, rovG, (progress - UNDER_SHOT.cut) / (1 - UNDER_SHOT.cut));
  const k = Math.min(1, Math.max(0, progress / UNDER_SHOT.cut));
  // Three.js: (-east, -depth, north). Eye on the work-boat deck aft of the spool. It opens on the harbour skyline
  // (cranes, sheds, town, hills) over the jetty, then tilts down to the tether entering the water.
  const spoolN = spool?.[0] || -5;
  const eye = new THREE.Vector3(
    0.35 + 0.4 * k,
    2.2 - 0.4 * k,
    spoolN - 1.4 + 0.9 * k,
  );
  camera.position.copy(eye);
  const look = rovG.position.clone();
  look.y = 8.5 - 5.5 * k;
  look.z += 44 - 14 * k;
  camera.up.set(0, 1, 0);
  camera.lookAt(look);
  camera.fov = 54 - 6 * k;
  camera.updateProjectionMatrix();
}

export function activeStoryboard(state) {
  const campaign = state?.campaign;
  return campaign?.directed && campaign.status === 'active' && campaign.node?.storyboard;
}

export function prologueControlsBlocked(state) {
  const campaign = state?.campaign;
  return campaign?.directed && campaign.status === 'active'
    && (campaign.node?.cinematic || campaign.node?.card || campaign.node?.storyboard);
}

export function installPrologue({input, send, camera, scene, rovG, setCam, music, hidden = [], plain = () => {}}) {
  const look = createCinematicLook();
  const voice = installVoice();
  let playback;
  let filmEnded;
  let stage;
  let chapter;
  let removeInsert;
  let STRINGS = POOL;
  let beat;
  let entered;
  let reminded;
  let lastInput;
  let card;
  let lastPlate;
  let lastCount = 0;
  let stampedUntil = 0;
  let shotStart = 0;
  let hostAge = 0;
  let retryAt = 0;
  let nextLineAt = null;
  let family = 'keyboard';
  let plates = [];
  let radioUntil = 0;
  let spool = [-6, 0, 0];
  let ship = null;
  // Built the first time its shot comes up, and shown only in that shot: nothing else in the watch can see it.
  function stageShip() {
    if (!ship) {
      ship = buildCableShip();
      ship.group.rotation.y = AIS_SHIP.heading;
      ship.setSpeed(2.5);
      scene.add(ship.group);
    }
    ship.group.visible = true;
    return ship;
  }
  function dropShip() {
    if (!ship) return;
    scene.remove(ship.group);
    ship.group.traverse(function free(object) {
      object.geometry?.dispose();
      for (const material of [object.material].flat()) {
        material?.map?.dispose();
        material?.alphaMap?.dispose();
        material?.dispose();
      }
    });
    ship = null;
  }
  document.addEventListener('rov-input-device', function device(event) {
    family = deviceFamily(event.detail === 'touch' ? '' : event.detail);
  });

  function say(key, now, count = 0) {
    const text = STRINGS[key];
    if (!text) return;
    const words = text.replace('{n}', count);
    const speaker = STRINGS[beat.speaker];
    stage.words.textContent = words;
    stage.speaker.textContent = speaker;
    stage.radio.classList.add('speaking');
    const scale = getFidelity().get('radioDuration');
    radioUntil = now + 6 * scale;
    Promise.resolve(voice.playLine({speaker, text: words, language: getLanguage()})).then(function synced(result) {
      if (stage?.words?.textContent !== words || !result?.duration) return;
      radioUntil = Math.max(radioUntil, now + result.duration * scale);
    }).catch(function quiet() {});
  }

  function enter(node, s) {
    playback?.abort();
    playback = null;
    filmEnded = false;
    removeInsert?.();
    removeInsert = s.repair_report && node.cinematic ? showCableHandover(stage, s) : null;
    beat = node;
    entered = s.campaign.beat_since;
    lastInput = s.t;
    shotStart = performance.now() / 1000;
    hostAge = 0;
    reminded = false;
    retryAt = 0;

    if (lastPlate && s.campaign.accepted > lastCount) {
      stage.stamp.textContent = STRINGS.stampDone.replace('{id}', lastPlate);
      stampedUntil = s.t + 2.6;
    }
    lastCount = s.campaign.accepted;
    lastPlate = beat.target ? beat.id : null;
    stage.root.dataset.beat = beat.id;
    presentStage(stage, {
      black: beat.black || beat.card ? 1 : 0,
      letterbox: !!beat.cinematic,
      cinematic: !!beat.cinematic || !!beat.card,
      location: !!beat.location,
      reveal: beat.hud,
    });
    if (look.active !== !!beat.cinematic) setCam(beat.cinematic ? 'cine' : 'onboard');
    look.set(!!beat.cinematic);
    music.cue(beat.cue || null);
    nextLineAt = null;
    if (beat.storyboard) {
      voice.stop();
      playback = new AbortController();
      const variant = s.campaign.results?.at(-1)?.outcome === 'aborted' ? 'unchecked' : 'photo';
      playBoard(beat.storyboard, {signal: playback.signal, variant, onEnd() { filmEnded = true; }});
      return;
    }
    if (beat.id === 'receipt' && s.repair_report) {
      const records = s.repair_report.observations;
      const complete = chapter === 'c4_frame' ? records.housing : records.shore_end && records.sea_end;
      say(complete ? beat.radio : 'partial', s.t);
    } else if (s.campaign.missed && !beat.card) {
      say('miss', s.t);
      nextLineAt = s.t + 2.6;
    } else if (!beat.card) say(beat.radio, s.t, s.campaign.accepted);
    if (beat.card === 'licence') {
      const holder = s.room.players.find(player => player.vehicle_id === s.vehicle_id)?.name
        || STRINGS.callsign;
      card = showLicenceAward({
        grade: 'trainee',
        holderName: holder,
        issuedOn: new Date().toISOString(),
        serial: licenceSerial({createdAt: holder}),
      });
    }
    if (beat.card === 'harbor') card = showTitleCard(chapterCardData({id: 'harbor', title: STRINGS.harbor}));
  }

  function clear() {
    playback?.abort();
    playback = null;
    if (!stage) return;
    removeInsert?.();
    removeInsert = null;
    if (look.active) setCam('onboard');
    look.release();
    music.cue(null);
    voice.stop();
    card?.dismiss();
    card = null;
    for (const plate of plates) {
      scene.remove(plate);
      plate.geometry.dispose();
      plate.material.map.dispose();
      plate.material.dispose();
    }
    plates = [];
    dropShip();
    stage.body.classList.remove('cold-open', 'cold-open-cinematic');
    delete stage.body.dataset.coldReveal;
    delete stage.body.dataset.coldHint;
    stage.root.remove();
    stage.style.remove();
    stage = null;
    beat = null;
    lastPlate = null;
    stampedUntil = 0;
  }

  function update(s) {
    const c = s.campaign;
    if (!c?.directed || c.status !== 'active') return clear();
    if (Array.isArray(s.spool)) spool = s.spool;
    if (chapter !== c.chapter) clear();
    if (!stage) {
      chapter = c.chapter;
      const cable = chapter === 'c4_sheets' || chapter === 'c4_frame';
      STRINGS = cable ? {...POOL, ...CABLE} : POOL;
      const index = chapter === 'c4_sheets' ? '1' : '2';
      const location = cable ? [CABLE['site' + index], CABLE['sub' + index]] : [POOL.site, POOL.sub];
      stage = createBeatStage(cable ? chapter : 'prologue', location, '');
      plates = c.plates.some(plate => plate.id === 'A') ? [pilePlate()] : [];
      if (plates.length) scene.add(...plates);
    }
    if (beat?.id !== c.node.id || s.t < entered) enter(c.node, s);
    if (beat.storyboard && !filmEnded) return;
    const presented = performance.now() / 1000 - shotStart;
    hostAge = s.t - entered;
    const age = beat.cinematic || beat.card ? Math.min(presented, hostAge) : hostAge;
    if (nextLineAt !== null && s.t >= nextLineAt) {
      say(beat.radio, s.t, c.accepted);
      nextLineAt = null;
    }
    const host = s.room.players.find(player => player.id === s.room.host_id)?.vehicle_id === s.vehicle_id;
    const flying = !!beat.hint;
    let hint = beat.hint;
    let control = hint;
    if (beat.target) {
      const [n, e, d] = beat.target.map((coord, i) => coord - s.pos[i]);
      const bearing = Math.atan2(e, n) * 180 / Math.PI;
      const angle = Math.abs((bearing - s.euler[2] + 540) % 360 - 180);
      const horizontal = Math.hypot(n, e);
      const [north, east] = beat.target;
      const standOff = (n * north + e * east) / Math.hypot(north, east);
      if (angle >= 20) hint = control = 'yaw';
      else if (standOff < 2) {
        hint = 'back';
        control = 'surge';
      } else if (Math.abs(d) >= horizontal * .3) {
        hint = 'level';
        control = 'heave';
      } else if (Math.hypot(n, e, d) >= 8) {
        hint = 'range';
        control = 'surge';
      }
    }
    if (flying && s.locked) hint = control = 'lock';
    stage.body.dataset.coldHint = hint || '';
    stage.hint.classList.toggle('visible', !!hint);
    if (hint) {
      const hud = input.hudState();
      const controls = {bindings: hud.bindings, rows: hud.keyRows, operationMode: s.operation_mode};
      const caps = ['surge', 'heave', 'yaw'].includes(control) ? axisCaps(control, family, controls)
        : hint === 'neutral' ? '' : actionCaps(control, family, controls);
      const html = caps + ' ' + STRINGS[hint];
      if (stage.hint.innerHTML !== html) stage.hint.innerHTML = html;
    }
    if (Object.values(input.out).some(value => Math.abs(value) > 0.15)) lastInput = s.t;
    if (idleReminder(beat.reminder, beat.idle, s.t - lastInput, reminded)) {
      reminded = true;
      say(beat.reminder, s.t);
    }
    stage.stamp.classList.toggle('visible', s.t < stampedUntil);
    stage.radio.classList.toggle('speaking', s.t < radioUntil && !beat.card);
    const next = beat.storyboard ? beat.next
      : beatDecision(beat, age, {...s, drift: c.drift, framedPhoto: c.framedPhoto, surveyPhotos: c.surveyPhotos});
    if (next && host && s.t >= retryAt) {
      retryAt = s.t + 0.4;
      send({type: 'operation', action: 'campaign_advance', beat: beat.id, next});
    }
  }

  function frame() {
    if (!stage) return;
    // The crew's radio and the plates say where to look. Objective spheres and the guide line stay off.
    for (const object of hidden) object.visible = false;
    plain();
    if (ship) ship.group.visible = beat?.shot === 'ais';
    if (!beat?.location && !beat?.shot) return;
    // The shot runs on the page clock between state messages, but never ahead of the host's: a paused or stalled
    // host holds the camera where the beat is.
    const presented = Math.min(performance.now() / 1000 - shotStart, hostAge + SHOT_LEAD_S);
    const progress = Math.min(1, presented / beat.limit);
    if (beat.shot === 'ais') {
      aisShot(camera, progress);
      stageShip().group.position.fromArray(AIS_SHIP.from).lerp(new THREE.Vector3(...AIS_SHIP.to), progress);
    } else if (beat.id === 'establish') sternLaunchShot(camera, rovG, spool, progress);
    else establishingShot(camera, rovG, progress);
  }
  return {update, frame};
}
