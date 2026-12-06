// Locks the amber lamp presentation option: off for the real vehicle, on in the assisted presentation,
// and a colour change that puts each lamp back to the colour it had before the aid.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {createFidelity, fidelityItems} from '../viewer/fidelity.js';
import {
  LAMP_AMBER, LAMP_AMBER_ITEM, installLampAmber, lampAmberOn, tintLamp,
} from '../viewer/fx/lamp_amber.js';

function colour(hex) {
  return {
    hex,
    getHex() {
      return this.hex;
    },
    setHex(value) {
      this.hex = value;
    },
  };
}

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

test('amber lamp defaults stay off on the real vehicle and on in the assisted presentation', function () {
  const item = fidelityItems().find(function same(entry) {
    return entry.id === LAMP_AMBER_ITEM;
  });
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(item.exceeds(item.defaults.real), false);
  assert.equal(item.exceeds(item.defaults.assisted), true);
  const real = createFidelity({storage: memoryStorage()});
  const assisted = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted'});
  assert.equal(real.get(LAMP_AMBER_ITEM), false);
  assert.equal(real.exceeds(LAMP_AMBER_ITEM), false);
  assert.equal(lampAmberOn(real), false);
  assert.equal(assisted.get(LAMP_AMBER_ITEM), true);
  assert.equal(assisted.exceeds(LAMP_AMBER_ITEM), true);
  assert.equal(lampAmberOn(assisted), true);
  assert.equal(createFidelity({storage: memoryStorage(), edition: 'training'}).get(LAMP_AMBER_ITEM), false);
  assert.equal(createFidelity({storage: memoryStorage(), edition: 'steam'}).get(LAMP_AMBER_ITEM), true);
  const forcedOff = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted&lampAmber=0'});
  assert.equal(forcedOff.get(LAMP_AMBER_ITEM), false);
  assert.equal(createFidelity({storage: memoryStorage(), search: '?lampAmber=1'}).get(LAMP_AMBER_ITEM), true);
});

test('the tint uses one amber and restores each lamp to its own stock colour', function () {
  const fidelity = createFidelity({storage: memoryStorage()});
  const lamp = colour(0xfff2dc);
  const glow = colour(0xfff4e6);
  tintLamp(lamp, fidelity);
  tintLamp(glow, fidelity);
  assert.equal(lamp.hex, 0xfff2dc);
  assert.equal(glow.hex, 0xfff4e6);
  fidelity.set(LAMP_AMBER_ITEM, true);
  tintLamp(lamp, fidelity);
  tintLamp(glow, fidelity);
  assert.equal(lamp.hex, LAMP_AMBER);
  assert.equal(glow.hex, LAMP_AMBER);
  assert.equal(LAMP_AMBER, 0xffb020);
  fidelity.set(LAMP_AMBER_ITEM, false);
  tintLamp(lamp, fidelity);
  tintLamp(glow, fidelity);
  assert.equal(lamp.hex, 0xfff2dc);
  assert.equal(glow.hex, 0xfff4e6);
  tintLamp(null, fidelity);
});

test('the flight rig follows the option and the simulator entry only hooks it up', async function () {
  const fidelity = createFidelity({storage: memoryStorage(), search: '?fidelity=assisted'});
  const rig = {
    beam: {uniforms: {uColor: {value: colour(0xfff2dc)}}},
    beams: [{l: {color: colour(0xfff2dc)}, glow: {material: {color: colour(0xfff4e6)}}}],
  };
  installLampAmber(rig, fidelity);
  assert.equal(rig.beams[0].l.color.hex, LAMP_AMBER);
  assert.equal(rig.beams[0].glow.material.color.hex, LAMP_AMBER);
  assert.equal(rig.beam.uniforms.uColor.value.hex, LAMP_AMBER);
  fidelity.set(LAMP_AMBER_ITEM, false);
  assert.equal(rig.beams[0].l.color.hex, 0xfff2dc);
  assert.equal(rig.beams[0].glow.material.color.hex, 0xfff4e6);
  assert.equal(rig.beam.uniforms.uColor.value.hex, 0xfff2dc);
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(app, /import \{installLampAmber\} from '\.\/fx\/lamp_amber\.js';/);
  assert.match(app, /installLampAmber\(\{beam: beamMat, beams\}\);/);
  assert.equal(app.includes('0xffb020'), false);
  assert.equal(app.includes('lampAmber'), false);
});
