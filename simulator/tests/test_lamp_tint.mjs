// Amber lamp tint: a training aid. Real stays the vehicle's white lamps; assisted tints them amber.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createFidelity, fidelityItems, fidelityText } from '../viewer/fidelity.js';
import {
  AMBER_LAMP_ITEM, GLOW_AMBER, GLOW_WHITE, LAMP_AMBER, LAMP_WHITE, installLampTint,
} from '../viewer/fx/lamp_tint.js';

function colour(hex) {
  return {
    hex,
    setHex(value) {
      this.hex = value;
    },
  };
}

function rig() {
  return {
    beamColor: colour(LAMP_WHITE),
    beams: [0, 1].map(function makeBeam() {
      return { l: { color: colour(LAMP_WHITE) }, glow: { material: { color: colour(GLOW_WHITE) } } };
    }),
  };
}

function hexes(parts) {
  return {
    beam: parts.beamColor.hex,
    lamps: parts.beams.map(function lampHex(beam) {
      return beam.l.color.hex;
    }),
    glows: parts.beams.map(function glowHex(beam) {
      return beam.glow.material.color.hex;
    }),
  };
}

test('amber lamp defaults stay off for the real vehicle and on as a training aid', function locksDefaults() {
  const item = fidelityItems().find(function match(entry) {
    return entry.id === AMBER_LAMP_ITEM;
  });
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, { real: false, assisted: true });
  assert.equal(LAMP_WHITE, 0xfff2dc);
  assert.equal(GLOW_WHITE, 0xfff4e6);
  assert.equal(fidelityText('amberLamp'), '琥珀燈色');
  assert.equal(fidelityText('amberLampHelp'), '訓練輔助：把載具的燈染成琥珀色。真機的燈是白光。');
  const real = createFidelity();
  const assisted = createFidelity({ search: '?fidelity=assisted' });
  assert.equal(real.get(AMBER_LAMP_ITEM), false);
  assert.equal(real.exceeds(AMBER_LAMP_ITEM), false);
  assert.equal(assisted.get(AMBER_LAMP_ITEM), true);
  assert.equal(assisted.exceeds(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({ edition: 'steam' }).get(AMBER_LAMP_ITEM), true);
  assert.equal(createFidelity({ edition: 'training' }).get(AMBER_LAMP_ITEM), false);
  assert.equal(createFidelity({ edition: 'steam', search: '?fidelity=real' }).get(AMBER_LAMP_ITEM), false);
  real.dispose();
  assisted.dispose();
});

test('the rig keeps white until the option is on, then both lamps and the beam go amber', function paints() {
  const real = createFidelity();
  const white = rig();
  const installed = installLampTint({ ...white, fidelity: real });
  assert.deepEqual(hexes(white), {
    beam: LAMP_WHITE,
    lamps: [LAMP_WHITE, LAMP_WHITE],
    glows: [GLOW_WHITE, GLOW_WHITE],
  });
  real.set(AMBER_LAMP_ITEM, true);
  assert.deepEqual(hexes(white), {
    beam: LAMP_AMBER,
    lamps: [LAMP_AMBER, LAMP_AMBER],
    glows: [GLOW_AMBER, GLOW_AMBER],
  });
  real.set(AMBER_LAMP_ITEM, false);
  assert.equal(white.beamColor.hex, LAMP_WHITE);
  assert.equal(white.beams[0].glow.material.color.hex, GLOW_WHITE);
  installed.unsubscribe();
  const assisted = createFidelity({ search: '?fidelity=assisted' });
  const tinted = rig();
  installLampTint({ ...tinted, fidelity: assisted });
  assert.equal(tinted.beamColor.hex, LAMP_AMBER);
  assert.equal(tinted.beams[1].l.color.hex, LAMP_AMBER);
  const overridden = rig();
  const fromUrl = createFidelity({ search: '?fidelity=real&amberLamp=1' });
  installLampTint({ ...overridden, fidelity: fromUrl });
  assert.equal(overridden.beamColor.hex, LAMP_AMBER);
  assert.equal(fromUrl.preset, 'custom');
  real.dispose();
  assisted.dispose();
  fromUrl.dispose();
});
