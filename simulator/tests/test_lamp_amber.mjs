// Amber lamp tint: a training aid. Real stays the vehicle's own lamp colour; assisted turns the tint on.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {createFidelity, fidelityItems} from '../viewer/fidelity.js';
import {
  AMBER_LAMP_COLOUR,
  LAMP_AMBER_ID,
  UNTINTED_LAMP_COLOUR,
  installLampTint,
  presentedLampColour,
} from '../viewer/fx/lamp_amber.js';

function colour(hex) {
  const state = {hex};
  return {
    getHex() {
      return state.hex;
    },
    setHex(value) {
      state.hex = value;
    },
  };
}

function rigFrom(spotHex, glowHex, beamHex) {
  const spot = colour(spotHex);
  const glow = colour(glowHex);
  const beam = colour(beamHex);
  return {
    spot,
    glow,
    beam,
    rig: {
      lights: [{color: spot}],
      beams: [{glow: {material: {color: glow}}}],
      beamMaterial: {uniforms: {uColor: {value: beam}}},
    },
  };
}

test('amber lamp tint defaults to off for the real vehicle and on as an assisted training aid', function () {
  const item = fidelityItems().find(function match(entry) {
    return entry.id === LAMP_AMBER_ID;
  });
  assert.ok(item);
  assert.equal(item.type, 'toggle');
  assert.equal(item.exceedsReal, true);
  assert.equal(item.presetNeutral, false);
  assert.deepEqual(item.defaults, {real: false, assisted: true});
  assert.equal(UNTINTED_LAMP_COLOUR, 0xfff2dc);
  assert.equal(AMBER_LAMP_COLOUR, 0xffb020);

  const real = createFidelity();
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(real.preset, 'real');
  assert.equal(assisted.preset, 'assisted');
  assert.equal(real.get(LAMP_AMBER_ID), false);
  assert.equal(assisted.get(LAMP_AMBER_ID), true);
  assert.equal(real.exceeds(LAMP_AMBER_ID), false);
  assert.equal(assisted.exceeds(LAMP_AMBER_ID), true);
  assert.equal(presentedLampColour(real), 0xfff2dc);
  assert.equal(presentedLampColour(assisted), 0xffb020);

  real.set(LAMP_AMBER_ID, true);
  assert.equal(real.preset, 'custom');
  assert.equal(presentedLampColour(real), 0xffb020);
  real.set(LAMP_AMBER_ID, false);
  assert.equal(real.preset, 'real');
  assert.equal(presentedLampColour(real), 0xfff2dc);

  assert.equal(createFidelity({search: '?fidelity=real&lampAmber=1'}).get(LAMP_AMBER_ID), true);
  assert.equal(createFidelity({search: '?lampAmber=0'}).get(LAMP_AMBER_ID), false);
});

test('the tint recolours the lamps it is given and restores the built colour when off', function () {
  const fidelity = createFidelity();
  const flight = rigFrom(0xfff2dc, 0xfff4e6, 0xfff2dc);
  installLampTint(flight.rig, fidelity);
  assert.equal(flight.spot.getHex(), 0xfff2dc);
  assert.equal(flight.glow.getHex(), 0xfff4e6);
  assert.equal(flight.beam.getHex(), 0xfff2dc);

  fidelity.set(LAMP_AMBER_ID, true);
  assert.equal(flight.spot.getHex(), 0xffb020);
  assert.equal(flight.glow.getHex(), 0xffb020);
  assert.equal(flight.beam.getHex(), 0xffb020);

  fidelity.setPreset('real');
  assert.equal(flight.spot.getHex(), 0xfff2dc);
  assert.equal(flight.glow.getHex(), 0xfff4e6);
  assert.equal(flight.beam.getHex(), 0xfff2dc);

  const deckSpot = colour(0xfff4e0);
  const deckHalo = colour(0xfff6e6);
  const deck = {
    root: {
      traverse(visit) {
        visit({isLight: true, color: deckSpot});
        visit({material: {color: deckHalo}});
      },
    },
  };
  installLampTint(deck, createFidelity({search: '?fidelity=assisted'}));
  assert.equal(deckSpot.getHex(), 0xffb020);
  assert.equal(deckHalo.getHex(), 0xffb020);
});

test('the simulator entry only hooks the lamp tint up', async function () {
  const app = await readFile(new URL('../viewer/app.js', import.meta.url), 'utf8');
  const menu = await readFile(new URL('../viewer/menu/fidelity_items.js', import.meta.url), 'utf8');
  assert.match(app, /import \{ installLampTint \} from '\.\/fx\/lamp_amber\.js';/);
  assert.match(app, /installLampTint\(\{lights: leds, beams, beamMaterial: beamMat\}\);/);
  assert.equal(app.includes('0xffb020'), false);
  assert.equal(app.includes('lampAmber'), false);
  assert.match(menu, /import '\.\.\/fx\/lamp_amber\.js';/);
});
