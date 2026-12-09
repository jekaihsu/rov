// Laser-scale readings come from the same per-pile growth layout the harbor scene draws: the chapter-1 measure
// points on the real harbor obstacles must give plausible, differing thicknesses.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { colonyLayout, growthAtDepth, growthAtPoint } from '../viewer/pile_growth.js';

const SIM = fileURLToPath(new URL('..', import.meta.url));
const DUMP = [
  'import json',
  'from qysim import scenarios',
  'sc = scenarios.harbor_inspection_turbid()',
  'print(json.dumps([o.as_dict() for o in sc.obstacles if hasattr(o, "as_dict")]))',
].join('\n');

function harborObstacles() {
  const python = process.env.PYTHON || 'python3';
  const result = spawnSync(python, ['-c', DUMP], { cwd: SIM, encoding: 'utf8', timeout: 60000 });
  assert.equal(result.status, 0, result.stderr || result.error?.message);
  return JSON.parse(result.stdout.trim().split('\n').pop());
}

function measurePoints(contractId) {
  const raw = JSON.parse(readFileSync(new URL('../viewer/career/contracts.json', import.meta.url), 'utf8'));
  const list = Array.isArray(raw) ? raw : raw.contracts;
  const contract = list.find(function match(entry) {
    return entry.id === contractId;
  });
  return contract.deliverables.filter(function measure(item) {
    return item.kind === 'measure';
  });
}

test('chapter-1 pier readings come from the scene growth and are not all equal', () => {
  const obstacles = harborObstacles();
  const items = measurePoints('c1_pier_level2');
  assert.equal(items.length, 6);
  const readings = items.map(function read(item) {
    const growth = growthAtPoint(obstacles, item.point);
    assert.ok(growth, `${item.id} is not at a pile`);
    assert.ok(growth.thickness_cm >= .5 && growth.thickness_cm <= 15, `${item.id}: ${growth.thickness_cm} cm`);
    return growth.thickness_cm;
  });
  assert.ok(new Set(readings).size > 1, `all readings equal: ${readings}`);
  assert.ok(new Set(readings).size >= 4, `too few distinct readings: ${readings}`);
});

test('growth follows the colony modules drawn on that pile and depth', () => {
  const pile = { type: 'cylinder', name: 'Harbor pile A3', p0: [31, -10, -1.45], p1: [31, -10, 14], radius: .6 };
  const modules = colonyLayout(pile);
  assert.ok(modules.length > 5);
  const shallow = growthAtDepth(pile, 1);
  assert.equal(shallow.growth, 'hard');
  const again = growthAtDepth(pile, 1);
  assert.deepEqual(again, shallow);
  const bare = growthAtDepth({ ...pile, name: 'x', p1: [31, -10, .5] }, 12);
  assert.equal(bare.modules, 0);
});

test('a point away from every pile has no growth reading', () => {
  const pile = { type: 'cylinder', name: 'Harbor pile A', p0: [21, -10, -1.45], p1: [21, -10, 14], radius: .6 };
  assert.equal(growthAtPoint([pile], [0, 0, 4]), null);
  assert.equal(growthAtPoint([pile], [21, -10, 4]).pile, 'Harbor pile A');
});
