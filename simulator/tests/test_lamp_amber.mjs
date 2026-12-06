// Amber lamp tint: a training aid, off for the real vehicle and on in the assisted preset.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {createFidelity, fidelityItems, fidelityText} from '../viewer/fidelity.js';
import {
  AMBER_LAMP_COLOR,
  LAMP_AMBER_ITEM,
  REAL_LAMP_COLOR,
  installVehicleLampTint,
  vehicleLampColor,
} from '../viewer/fx/lamp_amber.js';

function fakeColor(hex) {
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

test('lamp amber defaults stay off on the real vehicle and on when assisted', function () {
  const item = fidelityItems().find(function match(entry) {
    return entry.id === LAMP_AMBER_ITEM;
  });
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(REAL_LAMP_COLOR, 0xfff2dc);
  assert.equal(AMBER_LAMP_COLOR, 0xffb020);
  assert.equal(fidelityText(LAMP_AMBER_ITEM), '燈光琥珀染色');
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get(LAMP_AMBER_ITEM), false);
  assert.equal(real.exceeds(LAMP_AMBER_ITEM), false);
  assert.equal(vehicleLampColor(real), REAL_LAMP_COLOR);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get(LAMP_AMBER_ITEM), true);
  assert.equal(assisted.exceeds(LAMP_AMBER_ITEM), true);
  assert.equal(vehicleLampColor(assisted), AMBER_LAMP_COLOR);
  assert.equal(real.set(LAMP_AMBER_ITEM, true), true);
  assert.equal(real.preset, 'custom');
  assert.equal(real.exceeds(LAMP_AMBER_ITEM), true);
  assert.equal(vehicleLampColor(real), AMBER_LAMP_COLOR);
});

test('the tint replaces lamp colours only while the aid is on, then restores them', function () {
  const fidelity = createFidelity();
  const light = fakeColor(REAL_LAMP_COLOR);
  const beam = fakeColor(REAL_LAMP_COLOR);
  const glow = fakeColor(0xfff4e6);
  const tint = installVehicleLampTint({
    lights: [{color: light}],
    beamColor: beam,
    glows: [{material: {color: glow}}, {glow: {material: {color: fakeColor(0xfff4e6)}}}],
    fidelity,
  });
  assert.equal(tint.update(), false);
  assert.equal(light.hex, REAL_LAMP_COLOR);
  assert.equal(beam.hex, REAL_LAMP_COLOR);
  assert.equal(glow.hex, 0xfff4e6);
  fidelity.set(LAMP_AMBER_ITEM, true);
  assert.equal(tint.update(), true);
  assert.equal(light.hex, AMBER_LAMP_COLOR);
  assert.equal(beam.hex, AMBER_LAMP_COLOR);
  assert.equal(glow.hex, AMBER_LAMP_COLOR);
  tint.update();
  assert.equal(light.hex, AMBER_LAMP_COLOR);
  fidelity.set(LAMP_AMBER_ITEM, false);
  tint.update();
  assert.equal(light.hex, REAL_LAMP_COLOR);
  assert.equal(beam.hex, REAL_LAMP_COLOR);
  assert.equal(glow.hex, 0xfff4e6);
});

test('the flight view only hooks the tint up, and the menu lists the same item', async function () {
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(app, /import \{\s*installVehicleLampTint\s*\} from '\.\/fx\/lamp_amber\.js';/);
  assert.match(app, /installVehicleLampTint\(\{/);
  assert.match(app, /lampTint\.update\(\);/);
  assert.equal(app.includes('0xffb020'), false);
  assert.equal(app.includes('lampAmber'), false);
  const menu = await readFile(new URL('../viewer/menu/fidelity_items.js', import.meta.url), 'utf8');
  assert.match(menu, /import '\.\.\/fx\/lamp_amber\.js';/);
  const silt = await readFile(new URL('../viewer/fx/silt.js', import.meta.url), 'utf8');
  assert.match(silt, /vehicleLampColor\(\)/);
});
