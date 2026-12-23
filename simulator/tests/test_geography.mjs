// Clearance and continuity across the illustrated strait, the catalogue and the procedural horizon.
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
import assert from 'node:assert/strict';
import test from 'node:test';
import {SHORELINES, PLACES, bezierPoint, farmSites} from '../viewer/story/cinematic/chart.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {surfacePlan, buildSurfaceSet, launchesFromBoat} = await import('../viewer/surface_set.js');
const {seeded} = await import('../viewer/pile_growth.js');

function data(file) {
  return JSON.parse(readFileSync(new URL('../viewer/' + file, import.meta.url)));
}

// Signed distance in illustration pixels. A dot with a centre just outside land can still overlap it.
function clearance([x, y]) {
  let distance = Infinity;
  for (const points of SHORELINES) {
    let inside = false;
    let [ax, ay] = points.at(-1);
    for (const [bx, by] of points) {
      const dx = bx - ax;
      const dy = by - ay;
      const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
      distance = Math.min(distance, (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2);
      if ((ay > y) !== (by > y) && x < ax + (y - ay) * dx / dy) inside = !inside;
      ax = bx;
      ay = by;
    }
    if (inside) return -Math.sqrt(distance);
  }
  return Math.sqrt(distance);
}

test('the complete wind array and the repair ship clear every island on the story chart', () => {
  const sites = farmSites();
  assert.equal(sites.length, 35);
  for (const point of sites) assert.ok(clearance(point) > 12, 'turbine at ' + point);
  const {map} = data('story/cinematic/harbor.json').shots.find(shot => shot.map);
  assert.deepEqual(map.cable[0], PLACES.harbour);
  assert.deepEqual(map.track.curve.at(-1), PLACES.strait);
  assert.deepEqual(map.markers[0].at, PLACES.strait);
  assert.ok(Math.abs(clearance(map.cable[0])) < 2 && Math.abs(clearance(map.cable.at(-1))) < 2);
  let closest = Infinity;
  for (let step = 0; step <= 800; step++) {
    const cable = bezierPoint(map.cable, step / 800);
    const ship = bezierPoint(map.track.curve, step / 800);
    assert.ok(clearance(cable) >= 0, 'cable on land at ' + cable);
    assert.ok(clearance(ship) > 11, 'bow overlaps land at ' + ship);
    closest = Math.min(closest, Math.hypot(cable[0] - PLACES.strait[0], cable[1] - PLACES.strait[1]));
  }
  assert.ok(closest < .5, 'reported break must lie on the cable');
});

const worlds = new Map(data('scene_previews.json').map(row => [row.key, row.world]));
const jackets = ['wind_set', 'wind_shadow', 'wind_return', 'cold_open_jacket', 'jacket_inspection', 'incident_jacket'];
const berths = ['hull_inspection_berth', 'hull_quarter', 'hull_sides', 'sonar_search_echoes'];

function surface(key, detail = 'low', world = worlds.get(key)) {
  const [north, east] = world.start_pos;
  return buildSurfaceSet(world, new THREE.Vector3(-east, 0, north), seeded(key + detail), {detail});
}

test('catalogue foundations, water depths, harbour visits and strait jobs select compatible horizons', () => {
  assert.ok(worlds.size >= 40);
  for (const [key, world] of worlds) {
    const plan = surfacePlan(world);
    const terrain = world.terrain;
    const depths = terrain.depths.flat();
    assert.ok(Math.min(...depths) > 0 && Math.max(...depths) <= world.seabed_depth + .01, key);
    if (jackets.includes(key) || key === 'monopile_current') {
      assert.equal(plan.farm.mode, 'inside', key);
      assert.equal(plan.farm.type, jackets.includes(key) ? 'jacket' : 'large', key);
      const row = (plan.farm.anchor.z - terrain.origin[0]) / terrain.spacing;
      const col = (-plan.farm.anchor.x - terrain.origin[1]) / terrain.spacing;
      assert.equal(terrain.depths[row][col], world.seabed_depth, key);
    } else if (key === 'open_water') {
      assert.equal(plan.farm.mode, 'distant');
    } else {
      assert.equal(plan.farm, null, key);
    }
    if (plan.farm) assert.equal(plan.coast, null, key);
    if (berths.includes(key) || key.startsWith('harbor_')) assert.equal(plan.kind, 'harbour', key);
    if (key.startsWith('aquaculture_pen')) assert.equal(plan.kind, 'fish-farm', key);
    if (key.startsWith('cable_')) {
      assert.equal(plan.kind, 'strait');
      assert.equal(plan.vessels.filter(v => v === 'repair').length, 1);
      assert.equal(plan.coast.pieces, 3);
    }
  }
  const water = worlds.get('open_water');
  for (const seabed_depth of [0, 8, 138]) assert.equal(surfacePlan({...water, seabed_depth}).farm, null);
  const dry = {depths: [[10, 8], [8, -1]]};
  assert.equal(surfacePlan({...water, terrain: dry}).farm, null);
});

test('traffic and marks stay on the wet side including on rotated procedural quays', () => {
  const worldsToCheck = [...worlds.values()].filter(world => surfacePlan(world).coast?.toward != null);
  for (const normal_deg of [0, 60, 90, 175, 270]) {
    const obstacle = {type: 'wall', kind: 'quay', point: [20, -5, 0], normal_deg};
    worldsToCheck.push({...worlds.get('random'), obstacles: [obstacle]});
  }
  for (const world of worldsToCheck) {
    const key = world.scenario.key;
    const {plan, buoys, vessels} = surface(key, 'low', world);
    const toward = plan.coast.toward;
    const land = new THREE.Vector3(Math.cos(toward), 0, Math.sin(toward));
    for (const {v, speed} of vessels) {
      const bounds = new THREE.Box3().setFromObject(v);
      const corner = new THREE.Vector3(land.x > 0 ? bounds.max.x : bounds.min.x, 0,
        land.z > 0 ? bounds.max.z : bounds.min.z);
      assert.ok(land.dot(corner) < -90, key);
      const course = new THREE.Vector3(0, 0, 1).applyQuaternion(v.quaternion);
      assert.ok(land.dot(course) * speed <= 0, key);
    }
    if (plan.kind !== 'harbour') continue;
    for (const {b} of buoys) assert.ok(land.dot(b.position) < -30, key);
  }
});

test('the pool is launched from its edge even when the opening film is enabled', () => {
  assert.equal(launchesFromBoat(undefined), false);
  // The reel of the pen's inner site stands on the walkway (world.fixed_spool), so no boat is drawn there either.
  const fixedReels = [...worlds].filter(([, site]) => site.fixed_spool).map(([key]) => key);
  assert.deepEqual(fixedReels, ['aquaculture_pen_inside']);
  for (const [key, site] of worlds) {
    const world = {...site, spool: [0, 0, 0]};
    const fromBoat = !key.includes('pool') && site.scenario.biome !== 'pool' && !site.fixed_spool;
    assert.equal(launchesFromBoat(world), fromBoat, key);
  }
  assert.equal(launchesFromBoat({scenario: {key: 'training', biome: 'pool'}, spool: [0, 0, 0]}), false);
});

test('revisits preserve the coast and farm grid when the launch point, random draws or detail change', () => {
  for (const keys of [['harbor_quay', 'harbor_signoff'], ['hull_quarter', 'hull_sides'],
    ['aquaculture_pen_net', 'aquaculture_pen_mooring'], ['cable_survey', 'cable_recheck']]) {
    const sets = keys.map(key => surface(key));
    const coasts = sets.map(set => set.group.getObjectByName('surface-coast'));
    assert.deepEqual(coasts[0].position, coasts[1].position);
    assert.deepEqual(coasts[0].geometry.attributes.position.array, coasts[1].geometry.attributes.position.array);
    const marks = sets.map(set => set.buoys.map(buoy => buoy.b.position));
    assert.deepEqual(marks[0], marks[1]);
  }
  const initial = surface('wind_set').farm;
  const revisit = surface('wind_return', 'medium').farm;
  assert.equal(initial.turbines.length, revisit.turbines.length);
  for (const [index, turbine] of initial.turbines.entries()) {
    const other = revisit.turbines[index];
    assert.ok(Math.hypot(turbine.x - other.x, turbine.z - other.z) < 1e-6);
  }
});

test('outbound lanes clear the turbines and substation for the full length of a voyage', () => {
  for (const key of ['wind_shadow', 'monopile_current', 'open_water']) {
    const {farm, vessels} = surface(key);
    for (const {v} of vessels) {
      if (v.getObjectByName('vessel-ctv')) continue;
      const forward = new THREE.Vector3(0, 0, 1).applyQuaternion(v.quaternion);
      for (const fixed of [...farm.turbines, farm.substation.position]) {
        const dx = fixed.x - v.position.x;
        const dz = fixed.z - v.position.z;
        const closest = Math.max(0, forward.x * dx + forward.z * dz);
        const distance = Math.hypot(dx - closest * forward.x, dz - closest * forward.z);
        assert.ok(distance > 100, key + ' traffic passes a structure at ' + distance);
      }
    }
  }
});

test('the three strait film sets borrow the seabed without placing training gear inside the ship', async () => {
  const {filmWorld} = await import('../viewer/story/cinematic/sets.js');
  const {sets} = data('story/cinematic/harbor.json');
  for (const key of ['strait', 'recovery', 'drag']) {
    const board = sets[key];
    const source = worlds.get(board.world);
    const site = filmWorld(source, board);
    assert.notEqual(source.scenario.key, site.scenario.key);
    assert.ok(source.obstacles.some(ob => ob.kind === 'marker_buoy'));
    assert.ok(site.obstacles.length && site.obstacles.every(ob => ob.kind === 'habitat'));
    assert.equal(site.seabed_depth, worlds.get('cable_survey').seabed_depth);
    const plan = surfacePlan(site);
    assert.equal(plan.kind, 'strait');
    assert.ok(!plan.farm && !plan.buoys && !plan.vessels.includes('repair'));
  }
});

test('the retrieval floor sits on the inside net rather than the deeper sea floor', async () => {
  const {insidePenFloor} = await import('../viewer/aquaculture.js');
  const sites = data('scene_previews.json');
  const inside = sites.find(s => s.key === 'aquaculture_pen_inside').world;
  const outside = sites.find(s => s.key === 'aquaculture_pen').world;
  assert.equal(insidePenFloor(outside), null);
  const net = insidePenFloor(inside);
  const info = inside.scenario.aquaculture;
  const [n, e] = info.center;
  const p = net.geometry.attributes.position;
  assert.equal(net.material.userData.structureKind, 'pen_net');
  assert.ok(info.net_depth < outside.seabed_depth);
  for (let i = 0; i < p.count; i++) {
    const distance = Math.hypot(p.getZ(i) - n, p.getX(i) + e);
    assert.ok(distance <= info.radius + 1e-5);
    assert.ok(Math.abs(p.getY(i) + info.net_depth) <= .03);
  }
  assert.equal(insidePenFloor({...inside, seabed_depth: outside.seabed_depth}), null);
});

test('the transfer boat presses its deck-mounted bow pad against both tubes through its full heave', () => {
  const {group} = surface('monopile_current', 'medium');
  const boat = group.getObjectByName('vessel-ctv');
  const towers = group.getObjectByName('wind-farm-near');
  const landing = new THREE.Matrix4();
  let nearest = Infinity;
  for (let i = 0; i < towers.count; i++) {
    const pose = new THREE.Matrix4();
    towers.getMatrixAt(i, pose);
    const distance = new THREE.Vector3().setFromMatrixPosition(pose).distanceTo(boat.parent.position);
    if (distance >= nearest) continue;
    landing.copy(pose);
    nearest = distance;
  }
  assert.ok(nearest < 30);
  assert.equal(boat.geometry.attributes.position.count / 3, 90);
  // Cast along the actual rotated landing. Test both faces of the bow pad and the supporting deck.
  boat.material.side = THREE.DoubleSide;
  const out = new THREE.Vector3(0, 0, 1).transformDirection(landing);
  for (const heave of [-.3, 0, .3]) {
    boat.parent.position.y = heave;
    group.updateMatrixWorld(true);
    for (const x of [-1.1, 1.1]) {
      const start = new THREE.Vector3(x, 2.4 + heave, 0).applyMatrix4(landing);
      const outside = start.clone().addScaledVector(out, 7);
      const [tube] = new THREE.Raycaster(outside, out.clone().negate(), 0, 3).intersectObject(towers);
      const [face, back, deck] = new THREE.Raycaster(start, out, 0, 10).intersectObject(boat);
      assert.ok(tube && face && back && deck);
      assert.ok(face.point.distanceTo(tube.point) < .001, 'the pad must contact each landing tube');
      assert.ok(deck.point.distanceTo(back.point) < .001, 'the pad must remain fixed to the foredeck');
    }
  }
});
