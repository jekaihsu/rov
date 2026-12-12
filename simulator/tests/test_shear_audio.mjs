// Shot-relative foley, exported PCM, and rendering through an already-unlocked engine without a browser.
import assert from 'node:assert/strict';
import test from 'node:test';
import {createShearTrack, shearAudio} from '../viewer/story/cinematic/shear_audio.js';
import {CONTACT, PARTING} from '../viewer/story/cinematic/shear_motion.js';

function rms(samples, rate, start, end) {
  let square = 0;
  const a = Math.round(start * rate);
  const b = Math.round(end * rate);
  for (let i = a; i < b; i++) square += samples[i] * samples[i];
  return Math.sqrt(square / (b - a));
}

test('the deterministic eight-second PCM follows contact, compression, parting, recoil and recovery', () => {
  const rate = 48000;
  const x = shearAudio(rate);
  assert.ok(x instanceof Float32Array);
  assert.equal(x.length, rate * 8);
  assert.deepEqual(x, shearAudio(rate));
  let peak = 0;
  let at = 0;
  for (let i = 0; i < x.length; i++) {
    assert.ok(Number.isFinite(x[i]));
    if (Math.abs(x[i]) > peak) {
      peak = Math.abs(x[i]);
      at = i / rate;
    }
  }
  assert.ok(peak > .1 && peak < .35 && at >= PARTING && at < PARTING + .05);
  const level = (a, b) => rms(x, rate, a, b);
  assert.equal(x[0], 0);
  assert.ok(level(CONTACT, CONTACT + .1) > 2 * level(.5, 1));
  assert.ok(level(3.2, 3.7) > level(1.4, 1.8));
  assert.ok(level(PARTING, PARTING + .12) > 2 * level(3.2, 3.7));
  assert.ok(level(3.95, 4.25) > level(6, 7));
  assert.ok(level(4.5, 5.5) > 3 * level(6, 7));
  assert.ok(level(7, 8) < .001);
  assert.equal(x.at(-1), 0);
});

function testEngine() {
  const sources = [];
  const settings = {vehicle: .7, environment: .5, master: .65, mute: false};
  const disabled = new Set();
  const ctx = {
    currentTime: 0,
    state: 'running',
    sampleRate: 12000,
    createBuffer(channels, length, rate) {
      assert.equal(channels, 1);
      assert.equal(length, rate * 8);
      const samples = new Float32Array(length);
      return {getChannelData: () => samples};
    },
    createGain() {
      return {
        gain: {setValueAtTime() {}, cancelScheduledValues() {}, linearRampToValueAtTime() {}},
        connect(bus) { this.bus = bus; },
        disconnect() { this.disconnected = true; },
      };
    },
    createBufferSource() {
      const source = {
        connect(level) {
          this.level = level;
          return level;
        },
        start(now, offset) { this.offset = offset; },
        stop() { this.onended(); },
        disconnect() { this.disconnected = true; },
      };
      sources.push(source);
      return source;
    },
  };
  return {ctx, sources, settings, disabled, buses: {vehicle: {}, environment: {}},
    underwaterOn: () => true, enabled: id => !disabled.has(id), isPaused: () => false};
}

test('the four playback stems sum to the export and resume at picture time without duplicate sources', () => {
  const engine = testEngine();
  const {sources, ctx, buses} = engine;
  const track = createShearTrack(engine);
  track.sync(.1);
  ctx.currentTime += .25;
  track.sync(.35);
  assert.equal(sources.length, 4);
  const mixed = new Float32Array(ctx.sampleRate * 8);
  for (const source of sources) {
    const pcm = source.buffer.getChannelData(0);
    for (let i = 0; i < mixed.length; i++) mixed[i] += pcm[i];
  }
  assert.deepEqual(mixed, shearAudio(ctx.sampleRate));
  assert.equal(sources.filter(s => s.level.bus === buses.vehicle).length, 3);
  assert.equal(sources.filter(s => s.level.bus === buses.environment).length, 1);
  track.stop();
  assert.ok(sources.every(s => s.disconnected && s.level.disconnected));
  ctx.currentTime += 3;
  track.sync(.35);
  assert.ok(sources.slice(4).every(s => s.offset === .35));
  ctx.currentTime += 2;
  track.sync(1);
  assert.equal(sources.length, 12);
  assert.ok(sources.slice(8).every(s => s.offset === 1));
  track.stop();
  track.stop();
  assert.ok(sources.every(s => s.disconnected));
});

test('real-mode disable, mute, gesture lock and individual underwater preferences gate the running shot', () => {
  const engine = testEngine();
  const {ctx, sources, settings} = engine;
  let wet = false;
  engine.underwaterOn = () => wet;
  const track = createShearTrack(engine);
  track.sync(0);
  wet = true;
  ctx.state = 'suspended';
  track.sync(.5);
  ctx.state = 'running';
  settings.mute = true;
  track.sync(1);
  settings.mute = false;
  engine.forcedMute = true;
  track.sync(1.1);
  assert.equal(sources.length, 0);
  engine.forcedMute = false;
  engine.disabled.add('contactSound');
  engine.disabled.add('strainSound');
  settings.environment = 0;
  track.sync(1.2);
  assert.equal(sources.length, 1);
  assert.equal(sources[0].offset, 1.2);
  assert.equal(sources[0].level.bus, engine.buses.vehicle);
  wet = false;
  track.sync(1.21);
  assert.ok(sources[0].disconnected);
  wet = true;
  track.sync(8);
  assert.equal(sources.length, 1);
});
