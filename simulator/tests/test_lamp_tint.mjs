// Amber vehicle-lamp tint: the fidelity defaults stay locked, and only that option recolours the lamps.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import {test} from 'node:test';
register('../tools/three_resolve_hooks.mjs', import.meta.url);
import {createFidelity, fidelityItems} from '../viewer/fidelity.js';
import {
  AMBER_LAMP, LAMP_TINT_ITEM, STOCK_LAMP, installVehicleLampTint, writeLampColor,
} from '../viewer/fx/lamp_tint.js';

function fakeColor(hex) {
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

function rigOf(objects) {
  return {
    traverse(visit) {
      for (const object of objects) visit(object);
    },
  };
}

function lampItem() {
  return fidelityItems().find(function match(entry) {
    return entry.id === LAMP_TINT_ITEM;
  });
}

test('amber lamp defaults stay off for the real vehicle and on as an assisted training aid', function () {
  const item = lampItem();
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(item.exceeds(false), false);
  assert.equal(item.exceeds(true), true);
  const real = createFidelity();
  assert.equal(real.get(LAMP_TINT_ITEM), false);
  assert.equal(real.exceeds(LAMP_TINT_ITEM), false);
  assert.equal(real.preset, 'real');
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get(LAMP_TINT_ITEM), true);
  assert.equal(assisted.exceeds(LAMP_TINT_ITEM), true);
  assert.equal(createFidelity({edition: 'steam'}).get(LAMP_TINT_ITEM), true);
  assert.equal(createFidelity({edition: 'training'}).get(LAMP_TINT_ITEM), false);
  assert.equal(createFidelity({search: '?fidelity=real&lampAmber=1'}).get(LAMP_TINT_ITEM), true);
  assert.equal(createFidelity({search: '?fidelity=assisted&lampAmber=0'}).get(LAMP_TINT_ITEM), false);
  assert.equal(createFidelity({search: 'lampAmber=true'}).get(LAMP_TINT_ITEM), true);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  real.set(LAMP_TINT_ITEM, true);
  assert.equal(real.preset, 'custom');
  assert.equal(real.exceeds(LAMP_TINT_ITEM), true);
});

test('the tint recolours the vehicle lamps only while the option is on', function () {
  const light = fakeColor(STOCK_LAMP);
  const glow = fakeColor(0xfff4e6);
  const beam = fakeColor(STOCK_LAMP);
  const shared = {value: beam};
  const fidelity = createFidelity();
  const release = installVehicleLampTint(rigOf([
    {isSpotLight: true, color: light},
    {isSprite: true, material: {color: glow}},
    {material: {uniforms: {uColor: shared}}},
    {material: {uniforms: {uColor: shared}}},
  ]), fidelity);
  assert.equal(light.getHex(), STOCK_LAMP);
  assert.equal(glow.getHex(), 0xfff4e6);
  assert.equal(beam.getHex(), STOCK_LAMP);
  fidelity.set('gimbal', true);
  assert.equal(light.getHex(), STOCK_LAMP);
  assert.equal(glow.getHex(), 0xfff4e6);
  fidelity.set(LAMP_TINT_ITEM, true);
  assert.equal(light.getHex(), AMBER_LAMP);
  assert.equal(glow.getHex(), AMBER_LAMP);
  assert.equal(beam.getHex(), AMBER_LAMP);
  fidelity.setPreset('real');
  assert.equal(light.getHex(), STOCK_LAMP);
  assert.equal(glow.getHex(), 0xfff4e6);
  assert.equal(beam.getHex(), STOCK_LAMP);
  const scratch = fakeColor(0);
  writeLampColor(scratch, fidelity);
  assert.equal(scratch.getHex(), STOCK_LAMP);
  fidelity.set(LAMP_TINT_ITEM, true);
  writeLampColor(scratch, fidelity);
  assert.equal(scratch.getHex(), AMBER_LAMP);
  release();
  fidelity.set(LAMP_TINT_ITEM, false);
  assert.equal(light.getHex(), AMBER_LAMP);
});

test('a three.js lamp rig keeps its built colours until the option is on', async function () {
  const THREE = await import('three');
  const rig = new THREE.Group();
  const spot = new THREE.SpotLight(STOCK_LAMP, 0, 22, 0.5, 0.55, 1.3);
  const beam = new THREE.ShaderMaterial({
    uniforms: {uI: {value: 0}, uColor: {value: new THREE.Color(STOCK_LAMP)}},
  });
  const cone = new THREE.Mesh(new THREE.BufferGeometry(), beam);
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({color: 0xfff4e6}));
  rig.add(spot, spot.target, cone, glow);
  const fidelity = createFidelity();
  installVehicleLampTint(rig, fidelity);
  assert.equal(spot.color.getHex(), STOCK_LAMP);
  assert.equal(glow.material.color.getHex(), 0xfff4e6);
  assert.equal(beam.uniforms.uColor.value.getHex(), STOCK_LAMP);
  fidelity.set(LAMP_TINT_ITEM, true);
  assert.equal(spot.color.getHex(), AMBER_LAMP);
  assert.equal(glow.material.color.getHex(), AMBER_LAMP);
  assert.equal(beam.uniforms.uColor.value.getHex(), AMBER_LAMP);
  fidelity.setPreset('real');
  assert.equal(spot.color.getHex(), STOCK_LAMP);
  assert.equal(glow.material.color.getHex(), 0xfff4e6);
  assert.equal(beam.uniforms.uColor.value.getHex(), STOCK_LAMP);
});
