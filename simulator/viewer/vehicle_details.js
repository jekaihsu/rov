// Visual corrections for the packed training hull and the eight-thruster frame.
// Coordinates below are estimates in vehicle metres. No changes to the simulation datums.
import * as THREE from 'three';

export function restoreOpticalWindows(scene) {
  scene.traverse(function clearCover(mesh) {
    const cover = mesh.material;
    // Recess the two spherical lenses behind their protective plates.
    if (cover?.name === '09 | Multicoated lens') mesh.position.z -= .0015;
    if (cover?.name !== '08 | Optical glass') return;
    // The packed windows have glTF's opaque white metal defaults. Draw just the outer face
    // over the existing reflectors and lenses, with no transmission pass or extra draw.
    cover.side = THREE.FrontSide;
    cover.transparent = true;
    cover.depthWrite = false;
    cover.color.setHex(0x7594a8);
    cover.opacity = .17;
    cover.metalness = 0;
    cover.roughness = .07;
  });
}

// Shrouds centred at |z| = 180 mm cut right through the old straight posts. Wrap around
// the inboard side of each shroud. Keep both rail ends, bolt centres and the lower tool seats.
function sidePlate(end) {
  const outer = [
    [.2088, .1535], [.2088, .067], [.204, .0525], [.164, .0525],
    [.138, .047], [.12, .032], [.111, .014],
  ];
  const inner = [[.086, .024], [.112, .065], [.1868, .091], [.1868, .1535]];
  const path = [
    ...outer, ...outer.slice().reverse().map(reflect),
    ...inner.slice().reverse().map(reflect), ...inner,
  ];
  const profile = new THREE.Shape(path.map(function section([z, y]) {
    return new THREE.Vector2(z - .1978, y);
  }));
  const geometry = new THREE.ExtrudeGeometry(profile, {
    depth: .022, bevelSize: .0015, bevelThickness: .0015, bevelSegments: 1,
  });
  return geometry.translate(0, 0, -.011).rotateY(-end * Math.PI / 2);

  function reflect([z, y]) {
    return [z, -y];
  }
}

// A swept blade in the glTF rotor's XZ plane. Sections twist from the 12.2 mm hub
// to the 41 mm bore. The two sides meet at a rounded nose and a thin trailing edge.
function propellerBlade() {
  const positions = [];
  const indices = [];
  const slices = 8;
  const points = 10;
  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1);
    const radius = .011 + .0283 * t;
    const sweep = .34 * t * t;
    const chord = .013 + .012 * Math.sin(t * Math.PI * .8) - .008 * t ** 6;
    const pitch = Math.atan(.017 / radius);
    for (let j = 0; j < points; j++) {
      const angle = 2 * Math.PI * j / points;
      const u = Math.cos(angle);
      const along = chord * u / 2;
      const thickness = (.0017 - .0008 * t) * Math.sin(angle) * (1 - .55 * u);
      const camber = .0012 * (1 - u * u) + thickness;
      const height = along * Math.sin(pitch) + camber * Math.cos(pitch);
      const offset = along * Math.cos(pitch) - camber * Math.sin(pitch);
      const bearing = sweep + offset / radius;
      positions.push(radius * Math.cos(bearing), height, -radius * Math.sin(bearing));
      if (!i) continue;
      const a = i * points + j;
      const b = i * points + (j + 1) % points;
      indices.push(a - points, b - points, b, a - points, b, a);
    }
  }
  const last = (slices - 1) * points;
  for (let j = 1; j < points - 1; j++) {
    indices.push(0, j + 1, j, last, last + j, last + j + 1);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

// Decimation reduced the far bore to only 34.4 mm in places. Use concentric walls
// with at least 40.2 mm clearance radius even when a near rotor is kept on a distant hull.
function annularDuct(source) {
  const triangles = source.index.count / 3;
  const segments = triangles >= 320 ? 32 : triangles >= 128 ? 24 : 16;
  const profile = [[.052, -.05], [.052, .05], [.041, .05], [.041, -.05], [.052, -.05]];
  return new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), segments);
}

export function fitCompactThrusters(scene) {
  const plates = new Map();
  let blade;
  let duct;
  scene.traverse(function fit(mesh) {
    if (!mesh.isMesh) return;
    if (mesh.name.startsWith('Frame_upright')) {
      const end = Math.sign(mesh.position.z);
      if (!plates.has(end)) plates.set(end, sidePlate(end));
      mesh.geometry.dispose();
      mesh.geometry = plates.get(end);
      mesh.scale.setScalar(1);
    } else if (mesh.name.endsWith('_open_duct')) {
      const index = Number(mesh.name.slice(1, mesh.name.indexOf('_'))) - 1;
      const pivot = scene.getObjectByName('Rotor_' + index);
      if (!pivot) return;
      duct ??= annularDuct(mesh.geometry);
      mesh.geometry.dispose();
      mesh.geometry = duct;
      mesh.position.copy(pivot.position);
      mesh.quaternion.copy(pivot.quaternion);
      mesh.scale.setScalar(1);
    } else if (mesh.parent.userData.role === 'rotor' && mesh.material.name === 'Propeller polymer') {
      // Keep the original blade phases around the animated joint. All 24 share one mesh per level.
      const phase = Math.atan2(-mesh.position.z, mesh.position.x);
      blade ??= propellerBlade();
      mesh.geometry.dispose();
      mesh.geometry = blade;
      mesh.position.setScalar(0);
      mesh.scale.setScalar(1);
      mesh.rotation.set(0, phase, 0);
    }
  });
}
