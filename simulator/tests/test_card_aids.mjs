// brand/card_aids.js: aids hidden while a title card is up, restored as they were when it goes.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installCardAids} from '../viewer/brand/card_aids.js';

function fakeDocument() {
  const doc = {card: false};
  doc.querySelector = function querySelector(selector) {
    return doc.card && selector === '.brand-card-overlay' ? {} : null;
  };
  return doc;
}

test('aids are hidden under a title card and restored afterwards', function hidesAndRestores() {
  const doc = fakeDocument();
  globalThis.document = doc;
  const markers = {visible: true};
  const rings = {visible: false};
  const frame = installCardAids([markers, rings, null]);
  frame();
  assert.equal(markers.visible, true);
  doc.card = true;
  frame();
  assert.equal(markers.visible, false);
  assert.equal(rings.visible, false);
  markers.visible = true;
  frame();
  assert.equal(markers.visible, false, 'another module turning an aid on is overridden while the card shows');
  doc.card = false;
  frame();
  assert.equal(markers.visible, true);
  assert.equal(rings.visible, false);
  delete globalThis.document;
});
