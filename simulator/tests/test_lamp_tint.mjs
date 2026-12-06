// Amber lamp tint: a training aid. Real keeps the stock lamp; assisted turns the tint on. The colours and
// those two defaults are locked here.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {createFidelity, fidelityItems, fidelityText} from '../viewer/fidelity.js';
import {EXAM_CLEARED_PARAMS} from '../viewer/menu/preferences.js';
import {
  AMBER_LAMP_COLOR, AMBER_LAMP_ITEM, STOCK_GLOW_COLOR, STOCK_LAMP_COLOR, installLampTint
} from '../viewer/fx/lamp_tint.js';

function color(hex) {
  return {
    hex,
    setHex(next) {
      this.hex = next;
    }
  };
}

function fakeRig() {
  const lamp = {isSpotLight: true, color: color(0)};
  const beam = {material: {uniforms: {uColor: {value: color(0)}}}};
  const glow = {isSprite: true, material: {color: color(0)}};
  const mesh = {isMesh: true, material: {color: color(0x112233)}};
  const objects = [lamp, beam, glow, mesh];
  return {
    lamp,
    beam,
    glow,
    mesh,
    traverse(visit) {
      for (const object of objects) visit(object);
    }
  };
}

test('amber lamp defaults stay off on the real vehicle', function locksDefaults() {
  const item = fidelityItems().find(function amber(entry) {
    return entry.id === AMBER_LAMP_ITEM;
  });
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(STOCK_LAMP_COLOR, 0xfff2dc);
  assert.equal(STOCK_GLOW_COLOR, 0xfff4e6);
  assert.equal(AMBER_LAMP_COLOR, 0xffb020);
  assert.equal(fidelityText('amberLamp'), '機載燈琥珀色');
  assert.equal(fidelityText('amberLampHelp'), '訓練輔助：把載具燈光染成琥珀色，方便辨認自己的燈。真機燈光不是這個顏色。');
  const real = createFidelity({search: '?fidelity=real'});
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(real.get(AMBER_LAMP_ITEM), false);
  assert.equal(real.exceeds(AMBER_LAMP_ITEM), false);
  assert.equal(assisted.get(AMBER_LAMP_ITEM), true);
  assert.equal(assisted.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({search: 'fidelity=real&amberLamp=1'}).get(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({search: 'fidelity=assisted&amberLamp=0'}).get(AMBER_LAMP_ITEM), false);
  assert.equal(createFidelity({search: 'amberLamp=1'}).fromUrl(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({search: 'fidelity=real'}).fromUrl(AMBER_LAMP_ITEM), false);
  assert.ok(EXAM_CLEARED_PARAMS.includes('amberLamp'));
});

test('the rig keeps the stock lamp unless the aid is on', function paintsFromFidelity() {
  const rig = fakeRig();
  const real = createFidelity({search: '?fidelity=real'});
  installLampTint(rig, real);
  assert.equal(rig.lamp.color.hex, STOCK_LAMP_COLOR);
  assert.equal(rig.beam.material.uniforms.uColor.value.hex, STOCK_LAMP_COLOR);
  assert.equal(rig.glow.material.color.hex, STOCK_GLOW_COLOR);
  assert.equal(rig.mesh.material.color.hex, 0x112233);
  real.set(AMBER_LAMP_ITEM, true);
  assert.equal(real.preset, 'custom');
  assert.equal(rig.lamp.color.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.beam.material.uniforms.uColor.value.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.glow.material.color.hex, AMBER_LAMP_COLOR);
  assert.equal(rig.mesh.material.color.hex, 0x112233);
  real.set('gimbal', true);
  assert.equal(rig.lamp.color.hex, AMBER_LAMP_COLOR);
  real.set(AMBER_LAMP_ITEM, false);
  assert.equal(rig.lamp.color.hex, STOCK_LAMP_COLOR);
  assert.equal(rig.glow.material.color.hex, STOCK_GLOW_COLOR);
  const assisted = fakeRig();
  installLampTint(assisted, createFidelity({search: '?fidelity=assisted'}));
  assert.equal(assisted.lamp.color.hex, AMBER_LAMP_COLOR);
  assert.equal(assisted.glow.material.color.hex, AMBER_LAMP_COLOR);
});

test('the simulator entry only hooks the lamp tint up', async function hooksUp() {
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  assert.match(app, /import \{installLampTint\} from '\.\/fx\/lamp_tint\.js';/);
  assert.match(app, /installLampTint\(lightRig\);/);
  assert.equal(app.includes('amberLamp'), false);
  assert.equal(app.includes('0xffb020'), false);
  const menu = await readFile(new URL('../viewer/menu/fidelity_items.js', import.meta.url), 'utf8');
  assert.match(menu, /import '\.\.\/fx\/lamp_tint\.js';/);
});
