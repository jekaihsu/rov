// Horizontal chart geometry in world [north, east] metres. Each outline closes on its first point.
import {halfBreadth, shipHullParams} from './structure_sdf.js';
import {WRECK_PLANS} from './wreck_plans.js';

function rectangle([x0, y0], [x1, y1]) {
  return [[x0, y0], [x0, y1], [x1, y1], [x1, y0]];
}

function waterline(ob) {
  const hull = shipHullParams(ob);
  const sides = [[], []];
  for (let i = 0; i <= 32; i++) {
    const x = (i / 32 - .5) * hull.length;
    const {hb} = halfBreadth(x, 0, hull);
    sides[0].push([x, hb]);
    sides[1].push([x, -hb]);
  }
  return sides[0].concat(sides[1].reverse());
}

export function planLines(ob) {
  if (ob.p0 && ob.p1) return [[ob.p0, ob.p1]];
  const model = ob.type === 'model';
  let paths;
  if (model && ob.bounds_local) {
    paths = WRECK_PLANS[ob.model] || [rectangle(...ob.bounds_local)];
  } else if (ob.type === 'ship_hull') {
    paths = [waterline(ob)];
  } else if (ob.type === 'wall') {
    paths = [[[0, -ob.width / 2], [0, ob.width / 2]]];
  } else if (ob.half && ob.center) {
    paths = [rectangle([-ob.half[0], -ob.half[1]], ob.half)];
  } else {
    return [];
  }
  const [north, east] = ob.origin || ob.center || ob.point;
  const angle = (ob.heading_deg ?? ob.yaw_deg ?? ob.normal_deg ?? 0) * Math.PI / 180;
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  return paths.map(function transform(path) {
    const line = path.map(function project([x, y]) {
      // Field meshes use +Y port, whereas the primitives use +Y starboard.
      const across = model ? -y : y;
      return [north + x * c - across * s, east + x * s + across * c];
    });
    if (line.length > 2) line.push(line[0]);
    return line;
  });
}
