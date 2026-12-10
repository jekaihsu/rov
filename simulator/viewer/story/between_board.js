// Turns a between-job fragment (between_model.js) into a K2 storyboard (story/cinematic/): one 3D set per
// fragment, the work boat at the site the crew just worked with the Y7 crew standing on deck, the U5 chapter
// weather for that site, mid-shot cameras that drift slowly, and the 2D layers only where the story shows a
// document: a phone message, a work-log or watch sheet, or a news bulletin. Pure data in, data out (no DOM,
// no three.js), so node --test can check every board, every camera and every text key.
import { STRINGS } from './between_model.js';

const PREFIX = 'b.';
const BARS = 96;
const AMBIENT = 520;
const DEG = Math.PI / 180;

/** Key under which a between_model string travels in board.copy. */
export function copyKey(key) {
  return key ? PREFIX + key : '';
}

// Boat-local [x, y, z] to world: rotate by the boat heading about +y, then move to the boat position.
export function boatToWorld(boat, local) {
  const angle = (boat.heading || 0) * DEG;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const [x, y, z] = local;
  const at = boat.position;
  return [at[0] + x * cos + z * sin, at[1] + y, at[2] - x * sin + z * cos];
}

function roundAll(values) {
  return values.map(function round(value) {
    return Math.round(value * 1000) / 1000;
  });
}

function addVector(a, b) {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

/** The keyed camera of a shot: from -> from + drift over the shot, aimed at the same point. */
export function shotCamera(scene, name, seconds) {
  const camera = scene.cameras[name];
  if (!camera) throw new Error('Unknown between camera: ' + name);
  const drift = camera.drift || [0, 0, 0];
  const start = boatToWorld(scene.boat, camera.from);
  const end = boatToWorld(scene.boat, addVector(camera.from, drift));
  const target = roundAll(boatToWorld(scene.boat, camera.to));
  return {
    fov: camera.fov,
    path: [
      { t: 0, position: roundAll(start), target, fov: camera.fov },
      { t: seconds, position: roundAll(end), target, fov: camera.fov },
    ],
  };
}

/** World positions of every cast member's head (for the no-close-up check). */
export function castHeads(scene, heights) {
  return scene.cast.map(function head(member) {
    const height = heights[member.id] || 1.75;
    return boatToWorld(scene.boat, [member.x, scene.deckY + height - 0.1, scene.sternZ + member.z]);
  });
}

function setFor(scene) {
  const actors = [{
    kind: 'workBoat',
    position: scene.boat.position,
    heading: scene.boat.heading,
    swell: Math.max(0.35, (scene.weather.sea_state || 0) / 3),
    crew: scene.cast.map(function member(entry, index) {
      return { ...entry, at: index * 0.7 };
    }),
  }];
  if (scene.vessel) {
    actors.push({ kind: 'cableShip', position: scene.vessel.position, heading: scene.vessel.heading, lights: 0 });
  }
  return { world: scene.world, weather: scene.weather, actors };
}

function subtitle(entry, seconds) {
  if (!entry.lineKey || !entry.speakerKey) return null;
  return {
    speaker: copyKey(entry.speakerKey),
    line: copyKey(entry.lineKey),
    start: 0.5,
    end: seconds - 0.4,
  };
}

function phone(entry) {
  return {
    from: copyKey(entry.speakerKey),
    text: copyKey(entry.lineKey),
    note: copyKey(entry.noteKey),
    clock: entry.clock || '',
    start: 0.4,
  };
}

function sheet(entry) {
  const rows = entry.scene === 'ais'
    ? [[copyKey('aisSeen'), ''], [copyKey('aisLabel'), copyKey('aisBlank')]]
    : [];
  return {
    title: copyKey(entry.scene === 'ais' ? 'placeAis' : 'placeLog'),
    note: copyKey(entry.noteKey),
    rows,
    start: 0.4,
  };
}

function news(entry) {
  const headline = entry.lineKey && entry.speakerKey === 'speakerBulletin' ? entry.lineKey : 'noteOutage';
  const ticker = entry.speakerKey === 'speakerBulletin'
    ? ['ticker1', 'ticker2', 'ticker3', 'ticker4']
    : [copyKey('noteOutage'), 'ticker4'];
  return {
    station: copyKey('station'),
    programme: 'programme',
    tag: copyKey('newsKicker'),
    headline: copyKey(headline),
    tickerLabel: 'tickerLabel',
    ticker,
    start: 0.5,
  };
}

function overlays(shot, entry, beat, index) {
  const seconds = entry.seconds;
  if (entry.scene === 'phone') shot.phone = phone(entry);
  if (entry.scene === 'log' || entry.scene === 'ais') shot.sheet = sheet(entry);
  if (entry.scene === 'news') shot.news = news(entry);
  const spoken = entry.scene === 'phone' || (entry.scene === 'news' && entry.speakerKey === 'speakerBulletin');
  if (!spoken && entry.scene !== 'card') {
    const line = subtitle(entry, seconds);
    if (line && shot.news) line.lift = 250;
    if (line) shot.subtitle = line;
  }
  if (entry.scene === 'card') {
    shot.card = { location: copyKey(entry.lineKey), start: 0.6, large: true };
  } else if (index === 0) {
    shot.card = { location: copyKey('placeDeck'), date: copyKey(beat.titleKey), start: 0.5, end: 3.6 };
  }
}

/** The K2 board for `beat`. `scenes` is between_scenes.json; deck geometry is the boat's (stage measures it). */
export function betweenBoard(beat, scenes, { deckY = 0.62, sternZ = -4.6 } = {}) {
  const source = scenes.beats[beat.id];
  if (!source) throw new Error('No deck set for between beat: ' + beat.id);
  const scene = { ...source, deckY, sternZ };
  const last = beat.shots.length - 1;
  const shots = beat.shots.map(function compose(entry, index) {
    const shot = {
      set: 'deck',
      duration: entry.seconds,
      bars: BARS,
      fade: index === 0 || index === last ? 0.8 : 0,
      ambient: AMBIENT,
      camera: shotCamera(scene, entry.camera, entry.seconds),
      voice: entry.voiceId || '',
      filter: entry.filter,
    };
    if (entry.scene === 'card' && index === last) shot.cue = 'flashback';
    overlays(shot, entry, beat, index);
    return shot;
  });
  return {
    id: 'between-' + beat.id,
    sets: { deck: setFor(scene) },
    shots,
    keyframes: keyframes(beat),
    copy: boardCopy(),
  };
}

// Two review frames per fragment: the line of the first spoken shot and the line or document of the last one.
export function keyframes(beat) {
  const frames = [];
  let start = 0;
  const spoken = [];
  for (const entry of beat.shots) {
    if (entry.lineKey) spoken.push(start + Math.min(entry.seconds - 0.6, Math.max(2.4, entry.seconds * 0.55)));
    start += entry.seconds;
  }
  const first = spoken[0] ?? 2.4;
  const last = spoken.length > 1 ? spoken[spoken.length - 1] : Math.min(start - 0.6, first + 3.2);
  frames.push({ name: 'a', t: Math.round(first * 10) / 10 }, { name: 'b', t: Math.round(last * 10) / 10 });
  return frames;
}

/** Every between_model string under its board key. */
export function boardCopy() {
  const copy = {};
  for (const [key, value] of Object.entries(STRINGS)) copy[copyKey(key)] = value;
  return copy;
}

/** Text keys a board shows, for the locale check. */
export function boardTextKeys(board) {
  const keys = [];
  for (const shot of board.shots) {
    keys.push(shot.card?.location, shot.card?.date, shot.subtitle?.speaker, shot.subtitle?.line);
    keys.push(shot.phone?.from, shot.phone?.text, shot.phone?.note, shot.sheet?.title, shot.sheet?.note);
    for (const row of shot.sheet?.rows || []) keys.push(row[0], row[1]);
    if (shot.news) {
      keys.push(shot.news.station, shot.news.programme, shot.news.tag, shot.news.headline, shot.news.tickerLabel);
      keys.push(...shot.news.ticker);
    }
  }
  return keys.filter(Boolean);
}
