// Amber lamp tint (viewer/fx/amber_lamp.js): a training aid. The real preset keeps the vehicle's warm-white
// lamps; the assisted presentation turns the tint on. These defaults are locked.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {createFidelity, fidelityItems, fidelityText} from '../viewer/fidelity.js';
import {launchUrl} from '../viewer/menu/preferences.js';
import {
  AMBER_LAMP_COLOR,
  AMBER_LAMP_ITEM,
  VEHICLE_LAMP_COLOR,
  amberLampEnabled,
  installAmberLamp,
  vehicleLampHex,
} from '../viewer/fx/amber_lamp.js';

function memoryStorage() {
  const data = new Map();
  return {
    getItem(key) {
      return data.has(key) ? data.get(key) : null;
    },
    setItem(key, value) {
      data.set(key, String(value));
    },
  };
}

function color(hex) {
  return {
    hex,
    getHex() {
      return this.hex;
    },
    setHex(value) {
      this.hex = value;
      return this;
    },
  };
}

function lampRig(fidelity, lightHex = VEHICLE_LAMP_COLOR, glowHex = 0xfff4e6) {
  const light = {color: color(lightHex)};
  const beam = color(lightHex);
  const glow = color(glowHex);
  const installed = installAmberLamp({
    lights: [light],
    beams: [{glow: {material: {color: glow}}}],
    beamMaterial: {uniforms: {uColor: {value: beam}}},
    fidelity,
  });
  return {light, beam, glow, installed};
}

function hexes(rig) {
  return {
    light: rig.light.color.getHex(),
    beam: rig.beam.getHex(),
    glow: rig.glow.getHex(),
  };
}

test('amber lamp defaults stay off on the real vehicle and on in the assisted presentation', function () {
  const item = fidelityItems().find(function amber(entry) {
    return entry.id === AMBER_LAMP_ITEM;
  });
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(fidelityText('amberLamp'), '琥珀燈色');
  assert.equal(VEHICLE_LAMP_COLOR, 0xfff2dc);
  assert.equal(AMBER_LAMP_COLOR, 0xffb020);

  const real = createFidelity({storage: memoryStorage()});
  assert.equal(real.preset, 'real');
  assert.equal(real.get(AMBER_LAMP_ITEM), false);
  assert.equal(real.exceeds(AMBER_LAMP_ITEM), false);
  assert.equal(amberLampEnabled(real), false);
  assert.equal(vehicleLampHex(real), VEHICLE_LAMP_COLOR);

  const assisted = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted'});
  assert.equal(assisted.get(AMBER_LAMP_ITEM), true);
  assert.equal(assisted.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(amberLampEnabled(assisted), true);
  assert.equal(vehicleLampHex(assisted), AMBER_LAMP_COLOR);

  real.set(AMBER_LAMP_ITEM, true);
  assert.equal(real.preset, 'custom');
  assert.equal(real.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(vehicleLampHex(real), AMBER_LAMP_COLOR);
});

test('the tint follows the item and puts the built lamp colours back when it is off', function () {
  const fidelity = createFidelity({storage: memoryStorage()});
  const rig = lampRig(fidelity);
  assert.deepEqual(hexes(rig), {light: VEHICLE_LAMP_COLOR, beam: VEHICLE_LAMP_COLOR, glow: 0xfff4e6});
  fidelity.set(AMBER_LAMP_ITEM, true);
  assert.deepEqual(hexes(rig), {light: AMBER_LAMP_COLOR, beam: AMBER_LAMP_COLOR, glow: AMBER_LAMP_COLOR});
  fidelity.set(AMBER_LAMP_ITEM, false);
  assert.deepEqual(hexes(rig), {light: VEHICLE_LAMP_COLOR, beam: VEHICLE_LAMP_COLOR, glow: 0xfff4e6});
  rig.installed.dispose();
  fidelity.set(AMBER_LAMP_ITEM, true);
  assert.deepEqual(hexes(rig), {light: VEHICLE_LAMP_COLOR, beam: VEHICLE_LAMP_COLOR, glow: 0xfff4e6});
});

test('assisted presentation tints at hook-up and a url flag overrides that for one session', function () {
  const assisted = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted'});
  const rig = lampRig(assisted);
  assert.equal(rig.light.color.getHex(), AMBER_LAMP_COLOR);
  assert.equal(rig.glow.getHex(), AMBER_LAMP_COLOR);
  rig.installed.dispose();

  const forcedOff = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted&amberLamp=0'});
  const plain = lampRig(forcedOff);
  assert.equal(amberLampEnabled(forcedOff), false);
  assert.equal(plain.light.color.getHex(), VEHICLE_LAMP_COLOR);
  assert.equal(plain.glow.getHex(), 0xfff4e6);

  const forcedOn = createFidelity({storage: memoryStorage(), search: '?fidelity=real&amberLamp=1'});
  const tinted = lampRig(forcedOn);
  assert.equal(amberLampEnabled(forcedOn), true);
  assert.equal(forcedOn.fromUrl(AMBER_LAMP_ITEM), true);
  assert.equal(forcedOn.base, 'real');
  assert.equal(forcedOn.preset, 'custom');
  assert.equal(forcedOn.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(tinted.beam.getHex(), AMBER_LAMP_COLOR);
});

test('the simulator entry only hooks the tint and an exam launch drops the url override', async function () {
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(app, /import \{ installAmberLamp \} from '\.\/fx\/amber_lamp\.js';/);
  assert.match(app, /installAmberLamp\(\{lights: leds, beams, beamMaterial: beamMat, fidelity: getFidelity\(\)\}\);/);
  assert.match(app, /new THREE\.SpotLight\(0xfff2dc/);
  assert.match(app, /new THREE\.Color\(0xfff2dc\)/);
  assert.equal(app.includes('0xffb020'), false);
  const menu = await readFile(new URL('../viewer/menu/fidelity_items.js', import.meta.url), 'utf8');
  assert.match(menu, /import '\.\.\/fx\/amber_lamp\.js';/);
  const choice = {
    model: 'x1', server: 'ws://127.0.0.1:8765', room: 'training', name: 'pilot', scenario: 'open_water',
    control: 'ROV_USA', pad: 'auto', sticker: 'none', quality: 'auto', mission: 'free_explore', intro: false,
    contract: 'x', exam: true,
  };
  const exam = launchUrl('http://h/?amberLamp=1&fidelity=assisted', choice);
  assert.equal(exam.searchParams.get('fidelity'), 'real');
  assert.equal(exam.searchParams.has('amberLamp'), false);
});
