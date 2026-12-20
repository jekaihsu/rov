// Original coastal schools: site choice, geometry across the three LODs, and clearance after avoidance.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {COASTAL, coastalGeometry, coastalSpecies} = await import('../viewer/coastal_fish.js');
const {createSharedSchools} = await import('../viewer/fish_schools.js');
const {terrainHeight} = await import('../viewer/bed_contacts.js');

test('coastal mesh, card and swim coordinates agree, with finite normals and separate fin UVs', () => {
  for (const [id, fish] of Object.entries(COASTAL)) {
    const card = coastalGeometry(id, 'card');
    assert.equal(card.index.count / 3, 16);
    assert.deepEqual(new Set(card.attributes.aCard.array), new Set([0, 1]));
    for (const [level, limit, bodyCount] of [['full', 2000, 970], ['distance', 540, 242]]) {
      const g = coastalGeometry(id, level);
      assert.ok(g.index.count / 3 <= limit);
      assert.deepEqual(g.userData.fishSwim, card.userData.fishSwim);
      g.computeBoundingBox();
      assert.ok(Math.abs(g.boundingBox.max.z / fish.length - .47) < 1e-6);
      assert.ok(Math.abs(g.boundingBox.min.z / fish.length + .53) < 1e-6);
      const {position, normal, uv, aSheen} = g.attributes;
      const n = new THREE.Vector3();
      for (let i = 0; i < position.count; i++) {
        assert.ok(Math.abs(n.fromBufferAttribute(normal, i).length() - 1) < 1e-5);
        assert.ok(Math.abs(uv.getX(i) - (.53 + position.getZ(i) / fish.length)) < 1e-6);
        assert.ok(uv.getY(i) > 0 && uv.getY(i) < 1);
        assert.equal(uv.getY(i) > 320 / 512, i >= bodyCount);
        if (i >= bodyCount) assert.equal(aSheen.getX(i), 0);
      }
      // The forked tail's projected triangles must cover exactly the polygon, with no overlapping fan.
      let area = 0;
      const triangle = new THREE.Triangle();
      for (let i = 0; i < g.index.count; i += 3) {
        const a = g.index.getX(i);
        const b = g.index.getX(i + 1);
        const c = g.index.getX(i + 2);
        if (a < bodyCount || a >= bodyCount + fish.caudal.length) continue;
        triangle.setFromAttributeAndIndices(position, a, b, c);
        area += triangle.getArea();
      }
      const polygon = fish.caudal.map(([x, y]) => new THREE.Vector2(x, y));
      const expected = Math.abs(THREE.ShapeUtils.area(polygon)) * fish.length ** 2;
      assert.ok(Math.abs(area - expected) < 1e-8, id);
    }
  }
});

test('authored and generated schools use one existing group, including routes with only three groups', () => {
  const scenes = JSON.parse(readFileSync(new URL('../viewer/scene_previews.json', import.meta.url)));
  for (const [key, expected, slot] of [
    ['coral_reef', 'bannerfish', 3], ['open_water', 'barracuda', 3], ['monopile_current', 'barracuda', 2],
    ['seagrass_meadow', 'mullet', 3], ['harbor_shallows', 'mullet', 2], ['harbor_inspection', 'mullet', 3],
    ['cable_survey', 'barracuda', 3], ['cable_recheck', 'barracuda', 3],
    ['wreck_survey', null], ['tutorial_pool', null], ['aquaculture_pen', null],
  ]) {
    const {world} = scenes.find(scene => scene.key === key);
    const draw = createSharedSchools(new THREE.Group(), world, 'medium', world.world_seed);
    const locals = draw.schools.filter(s => COASTAL[s.species]);
    assert.deepEqual(locals.map(s => s.species), expected ? [expected] : [], key);
    assert.equal(draw.schools.length, world.habitat.fish_schools.length);
    if (!expected) continue;
    assert.equal(locals[0].id, 'school-' + slot);
    assert.equal(locals[0].fish.length, world.habitat.fish_schools[slot].count);
  }
});

test('depth and explicit stock take precedence over a cosmetic species', () => {
  const school = {id: 'school-3', pos: [0, 0, 4]};
  for (const site of ['offshore', 'reef', 'harbour', 'seagrass']) {
    for (const tag of [{wild: true}, {pen: true}, {species: 'aji'}, {pos: [0, 0, 60]}, {pos: [0, 0, 0]}]) {
      assert.equal(coastalSpecies(site, {...school, ...tag}), null);
    }
  }
  assert.equal(coastalSpecies('offshore', {...school, pos: [0, 0, 25]}), null);
});

test('live avoidance leaves surface and sloping bed clearance without moving the authoritative centre', () => {
  const school = {id: 'school-3', pos: [0, 0, .2], count: 32, variant: 0};
  const world = {biome: 'temperate', habitat: {fish_schools: [school]}, seabed_depth: 4,
    terrain: {size: [2, 2], origin: [-5, -5], spacing: 10, depths: [[2, 4], [3, 5]]}};
  const draw = createSharedSchools(new THREE.Group(), world, 'medium', 42);
  const group = draw.schools[0];
  const camera = {position: new THREE.Vector3(0, -1, 0)};
  for (const depth of [.2, 3.4]) {
    const live = {...school, pos: [0, 0, depth], vel: [.2, .3, .02]};
    const state = {environment: {fish_schools: [live]}, pos: [0, 0, depth], rc: {right_switch: 1}};
    for (let i = 0; i < 12; i++) draw.update(1 / 15, i / 15, camera, state);
    assert.equal(group.pos.y, -depth);
    assert.ok(group.motion.fish.some(f => f.avoid.length() > 0));
    for (const [index, fish] of group.motion.fish.entries()) {
      const {x, y, z} = fish.position;
      const radius = COASTAL.barracuda.length * fish.item.scale * .65;
      assert.ok(y < -radius && y > terrainHeight(world, z, -x) + radius);
      assert.ok(Math.abs(group.stage.matrices[index * 16 + 13] - y) < 1e-6);
    }
  }
});

test('paired strokes hinge at the gill, share the body pass and leave non-fin vertices unmarked', async () => {
  const {kitMaterial} = await import('../viewer/fish_kit.js');
  for (const [id, fish] of Object.entries(COASTAL)) {
    const map = new THREE.Texture();
    const asset = {map, cardMap: map};
    for (const level of ['full', 'distance', 'card']) {
      const g = coastalGeometry(id, level);
      asset[level] = g;
      const material = kitMaterial(asset, level, 0xffffff);
      const shader = {...THREE.ShaderLib.standard, uniforms: {}};
      material.onBeforeCompile(shader);
      const enabled = Object.hasOwn(material.defines, 'FISH_PECTORAL');
      assert.equal(enabled, level !== 'card');
      if (!enabled) {
        assert.equal(shader.uniforms.uPectoralAxis, undefined);
        continue;
      }
      assert.equal(g.groups.length, 0);
      const {position, aSheen} = g.attributes;
      const {root, axis} = g.userData.pectoral;
      assert.equal(shader.uniforms.uPectoralRoot.value, root);
      assert.equal(shader.uniforms.uPectoralAxis.value, axis);
      assert.ok(Math.abs(axis.length() - 1) < 1e-6);
      assert.equal(aSheen.array.byteLength, 2 * position.count);
      const count = fish.pectoral.length;
      const start = position.count - 2 * count;
      for (let i = 0; i < position.count; i++) assert.equal(aSheen.getY(i), i >= start ? 1 : 0);
      for (const side of [-1, 1]) {
        const first = start + (side > 0 ? count : 0);
        const mirror = new THREE.Vector3(side, 1, 1);
        const pivot = root.clone().multiply(mirror);
        const hinge = axis.clone().multiply(mirror);
        const tip = new THREE.Vector3().fromBufferAttribute(position, first + 1);
        function rotate(point, angle) {
          return point.clone().sub(pivot).applyAxisAngle(hinge, angle * side).add(pivot);
        }
        for (const angle of [-.1, .6]) {
          for (const index of [0, count - 1]) {
            const anchor = new THREE.Vector3().fromBufferAttribute(position, first + index);
            assert.ok(rotate(anchor, angle).distanceTo(anchor) < 1e-7, 'both roots stay planted');
          }
          assert.ok(rotate(tip, angle).x * side > pivot.x, 'tip stays outside the hinge');
        }
        // Normal swimming from full recovery to full extension, no turn or startle.
        const travel = rotate(tip, -.07).distanceTo(rotate(tip, .47));
        assert.ok(travel > .05 * fish.length && travel < .12 * fish.length, id);
      }
    }
    assert.deepEqual(asset.full.userData.pectoral, asset.distance.userData.pectoral);
  }
});

test('coastal fish start on both stroke halves and beat faster as their school accelerates', () => {
  const school = {id: 'school-3', pos: [0, 0, 4], count: 32, variant: 0};
  const world = {biome: 'reef', habitat: {fish_schools: [school]}, seabed_depth: 12};
  const draw = createSharedSchools(new THREE.Group(), world, 'medium', 42);
  const group = draw.schools[0];
  const camera = {position: new THREE.Vector3(0, -4, 1)};
  function advance(speed) {
    const live = {...school, vel: [speed, 0, 0]};
    draw.update(1 / 30, 0, camera, {environment: {fish_schools: [live]}});
    return group.motion.fish.map((_, i) => group.stage.swim[3 * i] * .5);
  }
  const initial = group.motion.fish.map(f => f.tail * .5);
  const quadrants = new Set(initial.map(phase => Math.floor(phase * 2 / Math.PI)));
  assert.equal(quadrants.size, 4);
  const slow = advance(.15);
  const fast = advance(.65);
  for (let i = 0; i < initial.length; i++) {
    assert.ok(slow[i] > initial[i]);
    assert.ok(fast[i] - slow[i] > slow[i] - initial[i]);
  }
});
