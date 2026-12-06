// Amber lamp tint: the real vehicle stays warm white, the assisted presentation uses amber, and a
// change in flight follows the fidelity item.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {createFidelity, fidelityItems} from '../viewer/fidelity.js';
import {
  AMBER_LAMP_COLOR,
  AMBER_LAMP_ITEM,
  REAL_GLOW_COLOR,
  REAL_LAMP_COLOR,
  installLampTint,
  lampColors,
} from '../viewer/fx/lamp_tint.js';

function color() {
  return {
    hex: 0,
    set(value) {
      this.hex = value;
    },
  };
}

function lamps() {
  const beam = color();
  const glow = color();
  const light = {color: color()};
  return {
    lights: [light],
    beamMaterial: {uniforms: {uColor: {value: beam}}},
    beams: [{glow: {material: {color: glow}}}],
    light,
    beam,
    glow,
  };
}

test('amber lamp defaults stay off for the real vehicle and on in the assisted presentation', function () {
  const item = fidelityItems().find(function match(entry) {
    return entry.id === AMBER_LAMP_ITEM;
  });
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(REAL_LAMP_COLOR, 0xfff2dc);
  assert.equal(REAL_GLOW_COLOR, 0xfff4e6);
  assert.equal(AMBER_LAMP_COLOR, 0xffb000);
  assert.deepEqual(lampColors(false), {lamp: REAL_LAMP_COLOR, glow: REAL_GLOW_COLOR});
  assert.deepEqual(lampColors(true), {lamp: AMBER_LAMP_COLOR, glow: AMBER_LAMP_COLOR});
  const real = createFidelity();
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(real.get(AMBER_LAMP_ITEM), false);
  assert.equal(real.exceeds(AMBER_LAMP_ITEM), false);
  assert.equal(assisted.get(AMBER_LAMP_ITEM), true);
  assert.equal(assisted.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({edition: 'steam'}).get(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({edition: 'training'}).get(AMBER_LAMP_ITEM), false);
  assert.equal(createFidelity({search: '?fidelity=real&amberLamp=1'}).get(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({search: '?fidelity=assisted&amberLamp=0'}).get(AMBER_LAMP_ITEM), false);
  real.set(AMBER_LAMP_ITEM, true);
  assert.equal(real.preset, 'custom');
});

test('the tint recolours the vehicle lamps and restores the real colours when it turns off', function () {
  const fidelity = createFidelity({search: '?fidelity=real'});
  const rig = lamps();
  installLampTint({...rig, fidelity});
  assert.equal(rig.light.color.hex, REAL_LAMP_COLOR);
  assert.equal(rig.beam.hex, REAL_LAMP_COLOR);
  assert.equal(rig.glow.hex, REAL_GLOW_COLOR);
  fidelity.set(AMBER_LAMP_ITEM, true);
  assert.equal(rig.light.color.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.beam.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.glow.hex, AMBER_LAMP_COLOR);
  fidelity.setPreset('real');
  assert.equal(rig.light.color.hex, REAL_LAMP_COLOR);
  assert.equal(rig.beam.hex, REAL_LAMP_COLOR);
  assert.equal(rig.glow.hex, REAL_GLOW_COLOR);
  fidelity.setPreset('assisted');
  assert.equal(rig.light.color.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.glow.hex, AMBER_LAMP_COLOR);
});

test('the simulator entry only hooks the lamp tint up', async function () {
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(app, /installLampTint\(\{lights: leds, beamMaterial: beamMat, beams\}\)/);
  assert.match(app, /new THREE\.Color\(REAL_LAMP_COLOR\)/);
  assert.match(app, /new THREE\.SpotLight\(REAL_LAMP_COLOR,/);
  assert.match(app, /color: REAL_GLOW_COLOR/);
  assert.equal(app.includes('0xffb000'), false);
  assert.equal(app.includes(AMBER_LAMP_ITEM), false);
});
