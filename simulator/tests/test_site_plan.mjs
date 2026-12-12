// Field projections are shared across the pilot, instructor and mission editor. Disclosure is pilot-only.
import assert from 'node:assert/strict';
import test from 'node:test';
import {planLines} from '../viewer/site_plan.js';
import {chartObjectives, currentObjective, pilotLayer, siteChart} from '../viewer/hud/chart.js';

function round(points) {
  return points.map(p => p.map(v => Math.round(v * 100) / 100 + 0));
}

test('boxes and walls project into NED and the waterline tapers to both ends', () => {
  const box = {type: 'box', center: [1, 5, 10], half: [3, 1, 2], yaw_deg: 90};
  assert.deepEqual(round(planLines(box)[0]), [[2, 2], [0, 2], [0, 8], [2, 8], [2, 2]]);
  const wall = {type: 'wall', point: [8, -4, 0], normal_deg: 90, width: 12};
  assert.deepEqual(round(planLines(wall)[0]), [[14, -4], [2, -4]]);
  const hull = {type: 'ship_hull', center: [10, 40, 0], length: 80, beam: 18, draft: 8, yaw_deg: 90};
  const [line] = planLines(hull);
  assert.deepEqual(line.at(-1), line[0]);
  const points = round(line);
  assert.deepEqual(points.filter(([n, e]) => e === 40).map(p => p[0]), [1, 19]);
  assert.ok(points.some(([n, e]) => n === 10 && e === 80));
  assert.ok(points.every(([n, e]) => e < 75 || Math.abs(n - 10) < 4));
});

test('field meshes use port-positive Y and the large wreck retains its four sections', () => {
  const model = {type: 'model', origin: [4, 2, 12], bounds_local: [[0, 1, 0], [6, 5, 2]], heading_deg: 90};
  assert.deepEqual(round(planLines(model)[0]), [[5, 2], [9, 2], [9, 8], [5, 8], [5, 2]]);
  for (const [name, count] of [['korean_castle', 4], ['wreck_chenjiao', 1]]) {
    const paths = planLines({...model, model: `models/${name}.glb`});
    assert.equal(paths.length, count);
    for (const path of paths) {
      assert.ok(path.length > 10 && path.flat().every(Number.isFinite));
      assert.deepEqual(path.at(-1), path[0]);
    }
  }
});

test('an empty mission target list does not mask scored waypoints or reveal inactive ones', () => {
  const objectives = [{point: [3, 4, 5], done: true}, {point: [4, 8, 1]}];
  const s = {mission: {mode: 'scenario_training', targets: []}, score: {objectives, current_index: 1}};
  assert.equal(chartObjectives(s, {}), objectives);
  assert.equal(currentObjective(s, objectives), 1);
  assert.equal(chartObjectives({}, {objectives}), objectives);
  s.mission.mode = 'free_explore';
  assert.deepEqual(chartObjectives(s, {objectives}), []);
  s.mission.mode = 'expedition';
  s.expedition = {active: {steps: [{point: [8, 4, 0], completed: true}, objectives[1]]},
    markers: [{pos: [4, 7, 3]}]};
  assert.deepEqual(chartObjectives(s, {}).map(t => t.point), [[4, 8, 1], [4, 7, 3]]);
});

test('co-op highlights the nearest incomplete station including depth', () => {
  const targets = [{point: [0, 0, 0], completed: true}, {point: [0, 0, 10]}, {point: [1, 1, 2]}];
  const s = {pos: [0, 0, 0], mission: {mode: 'inspection_coop', targets}};
  assert.equal(currentObjective(s, chartObjectives(s, {})), 2);
});

test('sonar search boxes, decoys and objectives cannot affect even the overview scale', () => {
  for (const key of ['sonar_search', 'sonar_search_echoes']) {
    const target = {point: [150, 20, 10]};
    const w = {scenario: {key}, objectives: [target],
      obstacles: [{type: 'box', kind: 'hull', center: target.point, half: [2, 2, 2]}]};
    assert.deepEqual(chartObjectives({mission: {targets: [target]}}, w), []);
    const chart = siteChart(w);
    assert.equal(chart.paths.size, 0);
    assert.equal(chart.radius, siteChart({}).radius);
    assert.equal(siteChart(w), chart);
    assert.equal(planLines(w.obstacles[0]).length, 1);
  }
  assert.equal(pilotLayer({type: 'box'}, false, false), 'structure');
  assert.equal(pilotLayer({kind: 'pen_net'}, false, true), null);
  assert.equal(pilotLayer({kind: 'pen_frame'}, false, true), 'edge');
  assert.equal(pilotLayer({kind: 'pen_rope'}, false, true), 'lines');
});
