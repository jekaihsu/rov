// Amber lamp tint: a training aid. Real stays the stock warm white; assisted turns the tint on.
// These assertions lock that split and the stock hexes the flight lamps are built with.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {createFidelity, fidelityItems, fidelityText} from '../viewer/fidelity.js';
import {EXAM_CLEARED_PARAMS} from '../viewer/menu/preferences.js';
import {
  LAMP_AMBER, LAMP_AMBER_ITEM, LAMP_GLOW_STOCK, LAMP_STOCK,
  applyLampTint, installLampTint, lampAmberEnabled, presentedLampHex,
} from '../viewer/fx/lamp_tint.js';

function color(hex) {
  return {
    hex,
    setHex(value) {
      this.hex = value;
      return this;
    },
  };
}

function rig() {
  return {
    lights: [{color: color(0)}],
    beamMaterial: {uniforms: {uColor: {value: color(0)}}},
    beams: [{glow: {material: {color: color(0)}}}],
  };
}

function painted(target) {
  return {
    light: target.lights[0].color.hex,
    beam: target.beamMaterial.uniforms.uColor.value.hex,
    glow: target.beams[0].glow.material.color.hex,
  };
}

test('lamp amber defaults stay off on the real vehicle and on as an assisted training aid', () => {
  const item = fidelityItems().find(function match(entry) {
    return entry.id === LAMP_AMBER_ITEM;
  });
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(LAMP_STOCK, 0xfff2dc);
  assert.equal(LAMP_GLOW_STOCK, 0xfff4e6);
  assert.equal(LAMP_AMBER, 0xffb020);
  assert.match(fidelityText('lampAmberHelp'), /真機/);
  const real = createFidelity({search: '?fidelity=real'});
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(real.get(LAMP_AMBER_ITEM), false);
  assert.equal(real.exceeds(LAMP_AMBER_ITEM), false);
  assert.equal(lampAmberEnabled(real), false);
  assert.equal(assisted.get(LAMP_AMBER_ITEM), true);
  assert.equal(assisted.exceeds(LAMP_AMBER_ITEM), true);
  assert.equal(lampAmberEnabled(assisted), true);
  assert.equal(presentedLampHex(LAMP_STOCK, real), LAMP_STOCK);
  assert.equal(presentedLampHex(0xfff4dc, real), 0xfff4dc);
  assert.equal(presentedLampHex(LAMP_STOCK, assisted), LAMP_AMBER);
  real.set(LAMP_AMBER_ITEM, true);
  assert.equal(real.preset, 'custom');
  assert.equal(real.exceeds(LAMP_AMBER_ITEM), true);
  const fromUrl = createFidelity({search: '?fidelity=real&lampAmber=1'});
  assert.equal(fromUrl.get(LAMP_AMBER_ITEM), true);
  assert.equal(createFidelity({search: '?fidelity=assisted&lampAmber=0'}).get(LAMP_AMBER_ITEM), false);
  assert.ok(EXAM_CLEARED_PARAMS.includes('lampAmber'));
});

test('the tint paints the lamp amber and restores the stock colour when it is off', () => {
  const real = createFidelity({search: '?fidelity=real'});
  const assisted = createFidelity({search: '?fidelity=assisted'});
  const flight = rig();
  applyLampTint(flight, real);
  assert.deepEqual(painted(flight), {light: LAMP_STOCK, beam: LAMP_STOCK, glow: LAMP_GLOW_STOCK});
  applyLampTint(flight, assisted);
  assert.deepEqual(painted(flight), {light: LAMP_AMBER, beam: LAMP_AMBER, glow: LAMP_AMBER});
  const live = rig();
  installLampTint(live, real);
  assert.equal(painted(live).light, LAMP_STOCK);
  real.set(LAMP_AMBER_ITEM, true);
  assert.equal(painted(live).beam, LAMP_AMBER);
  assert.equal(painted(live).glow, LAMP_AMBER);
  real.set(LAMP_AMBER_ITEM, false);
  assert.deepEqual(painted(live), {light: LAMP_STOCK, beam: LAMP_STOCK, glow: LAMP_GLOW_STOCK});
  real.set('gimbal', true);
  assert.deepEqual(painted(live), {light: LAMP_STOCK, beam: LAMP_STOCK, glow: LAMP_GLOW_STOCK});
});

test('the simulator entry only hooks the tint up and keeps the real lamp colour', async () => {
  const source = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(source, /import \{installLampTint\} from '\.\/fx\/lamp_tint\.js';/);
  assert.match(source, /installLampTint\(\{lights: leds, beamMaterial: beamMat, beams\}\);/);
  assert.equal(source.split('installLampTint').length - 1, 2);
  assert.match(source, /0xfff2dc/);
  assert.match(source, /0xfff4e6/);
  assert.doesNotMatch(source, /0xffb020/);
  assert.doesNotMatch(source, /lampAmber/);
});
