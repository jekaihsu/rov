// Original offline foley for the eight-second underwater cable cut. The pump, contact, strand motion
// and displaced water are separable so the same performance can feed both the film mix and a PCM export.
// Frequencies, damping and levels are artistic estimates, not a recording or a hydrophone simulation.
import {CONTACT, PARTING as RELEASE} from './shear_motion.js';

const SECONDS = 8;
const TAU = 2 * Math.PI;
const ROUTES = {motorSound: 'vehicle', contactSound: 'vehicle', strainSound: 'vehicle', waterSound: 'environment'};

function randomSource(seed) {
  return function next() {
    seed ^= seed << 13;
    seed ^= seed >>> 17;
    seed ^= seed << 5;
    return (seed >>> 0) / 4294967296;
  };
}

// Difference of two one-pole low passes. Normalise their shared noise so levels stay similar across sample rates.
function turbulence(rate, low, high, seed) {
  const random = randomSource(seed);
  const a = 1 - Math.exp(-TAU * low / rate);
  const b = 1 - Math.exp(-TAU * high / rate);
  const scale = Math.sqrt(12 / (a / (2 - a) + b / (2 - b) - 2 * a * b / (a + b - a * b)));
  let slow = 0;
  let fast = 0;
  return function sample() {
    const n = random() - .5;
    slow += a * (n - slow);
    fast += b * (n - fast);
    return (fast - slow) * scale;
  };
}

function rise(t, from, to) {
  if (t <= from) return 0;
  if (t >= to) return 1;
  const x = (t - from) / (to - from);
  return x * x * (3 - 2 * x);
}

// A short onset and two damped, slightly detuned structural modes, with a softer broad friction component.
function knock(samples, rate, start, level, hz, decay, grit) {
  const first = Math.round(rate * start);
  const last = Math.min(samples.length, first + Math.ceil(rate * decay * 7));
  for (let i = first; i < last; i++) {
    const t = (i - first) / rate;
    const phase = TAU * hz * t;
    const damping = Math.exp(-t / decay);
    const body = Math.sin(phase) + damping * (.44 * Math.sin(2.38 * phase) + .62 * grit());
    samples[i] += level * rise(t, 0, .004) * damping * body;
  }
}

function shearLayers(rate, allocate) {
  const motor = allocate('motorSound');
  const contact = allocate('contactSound');
  const strain = allocate('strainSound');
  const water = allocate('waterSound');
  const drift = turbulence(rate, .9, 3.7, 0xf33583);
  const surge = turbulence(rate, 46, 195, 0x285af);
  const valve = turbulence(rate, 125, 520, 0x4d735);
  const rub = turbulence(rate, 310, 1330, 0x5a678);
  const grit = turbulence(rate, 123, 670, 0x75479);
  const random = randomSource(0x9fa2c);
  let phase = 0;
  for (let i = 0; i < water.length; i++) {
    const t = i / rate;
    const approach = rise(t, .04, .36) - rise(t, CONTACT - .07, CONTACT + .14);
    const pressure = rise(t, CONTACT, 1.8) - rise(t, RELEASE, RELEASE + .18);
    const shear = rise(t, 1.8, RELEASE - .02);
    const recoil = rise(t, RELEASE, RELEASE + .09) - rise(t, RELEASE + .1, RELEASE + .67);
    const lift = rise(t, 4.25, 4.43) - rise(t, 4.86, 5.06);
    const withdraw = rise(t, 4.94, 5.14) - rise(t, 5.45, 5.72);
    const irregular = drift();
    const drive = .012 * approach + (.014 + .005 * shear) * pressure + .013 * lift + .009 * withdraw;
    // The hydraulic note sags under load and recovers as the ram opens. No reset at a change of direction.
    const pumpHz = 96 + 7 * approach - (9 + 8 * shear) * pressure + 19 * lift + 9 * withdraw + 2.7 * irregular;
    phase += TAU * pumpHz / rate;
    if (drive > 0) {
      const pump = .68 * Math.sin(phase) + .29 * Math.sin(phase * 2 + .4 * irregular);
      motor[i] = drive * (pump + .72 * valve()) * (1 + .08 * irregular);
    }
    const squeeze = rise(t, CONTACT, 1.8) - rise(t, RELEASE, RELEASE + .06);
    if (squeeze > 0) strain[i] = (.0035 + .009 * shear) * squeeze * rub() * (1 + .21 * irregular);
    if (recoil > 0) {
      const age = t - RELEASE;
      strain[i] += .023 * recoil * Math.sin(TAU * age * (151 - 80 * age)) * Math.exp(-4 * age);
    }
    const wash = .003 + .004 * approach + .012 * recoil + .004 * lift + .006 * withdraw;
    water[i] = surge() * wash * (rise(t, 0, .25) - rise(t, 5.67, 7.9));
  }
  knock(contact, rate, CONTACT, .073, 119, .061, grit);
  knock(contact, rate, CONTACT + .12, .018, 197, .037, grit);
  // Small bundles give way at uneven intervals, progressively closer together.
  for (let i = 0; i < 14; i++) {
    const progress = i / 14;
    const at = 1.8 + (RELEASE - 1.84) * (1.45 * progress - .45 * progress ** 2) + random() * .045;
    const size = (.013 + .022 * progress) * (.7 + random() * .55);
    knock(strain, rate, at, size, 165 + 170 * random(), .018 + .027 * random(), grit);
    knock(strain, rate, at + .014 + random() * .036, size * .45, 285 + 150 * random(), .019, grit);
  }
  knock(contact, rate, RELEASE, .135, 77, .093, grit);
  knock(contact, rate, RELEASE + .026, .062, 163, .046, grit);
  knock(strain, rate, RELEASE + .21, .028, 114, .071, grit);
  knock(contact, rate, 4.92, .024, 126, .05, grit);
  knock(contact, rate, 5.45, .029, 102, .065, grit);

  // Soften upper frequencies after summing each stem. Keep the last few frames quiet across the cut.
  const alpha = 1 - Math.exp(-TAU * 1750 / rate);
  for (const samples of [motor, contact, strain, water]) {
    let a = 0;
    let b = 0;
    for (let i = 0; i < samples.length; i++) {
      a += alpha * (samples[i] - a);
      b += alpha * (a - b);
      samples[i] = i >= rate * 7.95 ? 0 : b;
    }
  }
}

/** Mono floating-point PCM, starting at shot time zero, before preference gains. */
export function shearAudio(sampleRate = 48000) {
  const layers = [];
  shearLayers(sampleRate, function allocate() {
    const samples = new Float32Array(SECONDS * sampleRate);
    layers.push(samples);
    return samples;
  });
  const [mixed, ...rest] = layers;
  for (const layer of rest) {
    for (let i = 0; i < mixed.length; i++) mixed[i] += layer[i];
  }
  return mixed;
}

// Each start has a short gain ramp. Pausing or seeking stops only this shot's sources, never the shared context.
function playStem(ctx, buffer, bus, time) {
  const source = ctx.createBufferSource();
  const level = ctx.createGain();
  const now = ctx.currentTime;
  source.buffer = buffer;
  source.connect(level).connect(bus);
  level.gain.setValueAtTime(0, now);
  level.gain.linearRampToValueAtTime(1, now + .008);
  source.onended = function disconnect() {
    source.disconnect();
    level.disconnect();
  };
  source.start(now, time);
  return {
    anchor: now - time,
    stop() {
      const end = ctx.currentTime;
      level.gain.cancelScheduledValues(end);
      level.gain.setValueAtTime(level.gain.value, end);
      level.gain.linearRampToValueAtTime(0, end + .008);
      source.stop(end + .009);
    },
  };
}

/** Use only the engine's gesture-unlocked context, master and existing per-channel preferences. */
export function createShearTrack(engine) {
  const channels = Object.keys(ROUTES);
  const voices = new Map();
  const buffers = new Map();
  let unavailable = false;

  function allowed() {
    return !unavailable && engine.ctx?.state === 'running' && engine.buses && !globalThis.document?.hidden
      && !engine.forcedMute && !engine.settings.mute && engine.settings.master > 0 && !engine.isPaused()
      && engine.underwaterOn();
  }

  function prepare() {
    if (buffers.size) return;
    const rate = Math.min(48000, engine.ctx.sampleRate);
    shearLayers(rate, function allocate(id) {
      const buffer = engine.ctx.createBuffer(1, SECONDS * rate, rate);
      buffers.set(id, buffer);
      return buffer.getChannelData(0);
    });
  }

  function stop() {
    for (const voice of voices.values()) voice.stop();
    voices.clear();
  }

  function sync(time) {
    if (!(time >= 0 && time < SECONDS) || !allowed()) return stop();
    try {
      prepare();
      for (const id of channels) {
        const route = ROUTES[id];
        const enabled = engine.buses[route] && engine.settings[route] > 0 && engine.enabled(id);
        const active = voices.get(id);
        // A long render stall or a background tab can put the picture behind the audio clock.
        if (active && (!enabled || Math.abs(engine.ctx.currentTime - active.anchor - time) > .15)) {
          active.stop();
          voices.delete(id);
        }
        if (enabled && !voices.has(id)) {
          voices.set(id, playStem(engine.ctx, buffers.get(id), engine.buses[route], time));
        }
      }
    } catch {
      // Optional audio must not interrupt the storyboard when audio resources become unavailable.
      unavailable = true;
      stop();
    }
  }

  // Render once while the player is loading, or defer until audio is unlocked.
  if (allowed()) {
    try {
      prepare();
    } catch {
      unavailable = true;
    }
  }
  return {sync, stop};
}
