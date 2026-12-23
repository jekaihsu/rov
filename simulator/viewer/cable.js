// A cable drawn as a tube whose geometry is allocated once and updated in place every frame
// (rebuilding a TubeGeometry per frame churns memory and stutters on slower laptops).
//
//   const cable = new Cable(material, { segments: 240, radial: 8, colors: true });    // the tether's own radius
//   scene.add(cable.mesh);
//   each frame: cable.update(points /* Vector3[] */, (s, colour, position) => { … })   // position is read-only
//   or, for the live tether: cable.follow(path /* tether/drawn_path.js */, (s, colour, position) => { … })
//
// fadeNearCamera dissolves the tube where it passes through the lens. The radius stays the real few
// millimetres; a segment that crosses the near plane would otherwise fill the frame as a cone.
import * as THREE from 'three';
import {CABLE_RADIUS_M} from './tether/jacket.js';

function fadeCableNearCamera(material) {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = function compileCableFade(shader, renderer) {
    previous.call(this, shader, renderer);
    shader.vertexShader = 'varying vec3 vCableWorld;\n' + shader.vertexShader.replace(
      '#include <project_vertex>',
      '#include <project_vertex>\nvCableWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;'
    );
    shader.fragmentShader = 'varying vec3 vCableWorld;\n' + shader.fragmentShader.replace(
      '#include <dithering_fragment>',
      `float cableNear = distance(vCableWorld, cameraPosition);
       float cableKeep = smoothstep(0.18, 0.62, cableNear);
       if (cableKeep < 0.995) {
         float cableHash = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
         if (cableHash > cableKeep) discard;
       }
       #include <dithering_fragment>`
    );
  };
  material.customProgramCacheKey = function cableFadeKey() {
    return previousKey.call(this) + '|cable-near-fade';
  };
  material.needsUpdate = true;
}

export class Cable {
  constructor(material, options = {}) {
    this.material = material;
    if (options.fadeNearCamera) fadeCableNearCamera(material);
    this.mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
    this.mesh.frustumCulled = false;
    this.mesh.visible = false;
    this.curve = new THREE.CatmullRomCurve3([], false, 'centripetal');
    this._t = new THREE.Vector3();
    this._n = new THREE.Vector3();
    this._b = new THREE.Vector3();
    this._d = new THREE.Vector3();
    this._c = new THREE.Color();
    this.setOptions(options);
  }

  // Rebuild tube buffers when the quality tier changes mid-dive (segments / radial / colours).
  setOptions({radius = CABLE_RADIUS_M, segments = 240, radial = 8, colors = false} = {}) {
    if (this.radius === radius && this.S === segments && this.R === radial && !!this.col === !!colors
      && this.geometry) {
      return;
    }
    this.radius = radius;
    this.S = segments;
    this.R = radial;
    const nv = (segments + 1) * (radial + 1);
    const previous = this.geometry;
    const g = (this.geometry = new THREE.BufferGeometry());
    this.pos = new Float32Array(nv * 3);
    this.nrm = new Float32Array(nv * 3);
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    if (colors) {
      this.col = new Float32Array(nv * 3);
      g.setAttribute('color', new THREE.BufferAttribute(this.col, 3).setUsage(THREE.DynamicDrawUsage));
    } else {
      this.col = null;
    }
    const idx = [];
    for (let i = 0; i < segments; i++) {
      for (let j = 0; j < radial; j++) {
        const a = i * (radial + 1) + j;
        const b = a + radial + 1;
        // The ring advances along T × N. Winding must face the outward normals.
        idx.push(a, a + 1, b, b, a + 1, b + 1);
      }
    }
    g.setIndex(idx);
    this.mesh.geometry = g;
    this._p = Array.from({length: segments + 1}, () => new THREE.Vector3());
    this._along = new Array(segments + 1).fill(0);
    previous?.dispose();
  }

  update(points, colorAt = null) {
    if (!points || points.length < 2) { this.mesh.visible = false; return; }
    this.curve.points = points;
    for (let i = 0; i <= this.S; i++) {
      this.curve.getPoint(i / this.S, this._p[i]);
      this._along[i] = i / this.S;
    }
    this._skin(colorAt);
  }

  /** Draws the tube along a DrawnPath, which decides where the rings go. */
  follow(path, colorAt = null) {
    if (path.count < 2) {
      this.mesh.visible = false;
      return;
    }
    path.place(this._p, this._along);
    this._skin(colorAt);
  }

  _skin(colorAt) {
    this.mesh.visible = true;
    const { S, R, radius, _p: P, _t: T, _n: N, _b: B } = this;
    // parallel-transport frames so the tube does not twist
    let k = 0;
    for (let i = 0; i <= S; i++) {
      this._heading(i, T);
      if (i === 0) {
        N.set(0, 1, 0); if (Math.abs(T.y) > 0.9) N.set(1, 0, 0);
      }
      N.addScaledVector(T, -N.dot(T));
      if (N.lengthSq() < 1e-12) N.set(T.z, 0, -T.x);
      N.normalize();
      B.crossVectors(T, N);
      if (colorAt && this.col) colorAt(this._along[i], this._c, P[i]);
      for (let j = 0; j <= R; j++, k++) {
        const a = (j / R) * Math.PI * 2, c = Math.cos(a), s = Math.sin(a);
        const nx = N.x * c + B.x * s, ny = N.y * c + B.y * s, nz = N.z * c + B.z * s;
        this.nrm[k * 3] = nx; this.nrm[k * 3 + 1] = ny; this.nrm[k * 3 + 2] = nz;
        this.pos[k * 3] = P[i].x + nx * radius; this.pos[k * 3 + 1] = P[i].y + ny * radius; this.pos[k * 3 + 2] = P[i].z + nz * radius;
        if (colorAt && this.col) { this.col[k * 3] = this._c.r; this.col[k * 3 + 1] = this._c.g; this.col[k * 3 + 2] = this._c.b; }
      }
    }
    const at = this.geometry.attributes;
    at.position.needsUpdate = true; at.normal.needsUpdate = true;
    if (at.color) at.color.needsUpdate = true;
    // frustumCulled is false; a full computeBoundingSphere walk every frame is wasted CPU on long cables.
    this._refreshBounds(P);
  }

  // Direction of the line at ring i. Rings stand at uneven distances, and the nearer neighbour counts more.
  _heading(i, out) {
    const {S, _p: P, _d: step} = this;
    out.set(0, 0, 0);
    if (i > 0) out.addScaledVector(step.subVectors(P[i], P[i - 1]), 1 / Math.max(step.lengthSq(), 1e-12));
    if (i < S) out.addScaledVector(step.subVectors(P[i + 1], P[i]), 1 / Math.max(step.lengthSq(), 1e-12));
    return out.lengthSq() > 1e-12 ? out.normalize() : out.set(0, 1, 0);
  }

  // On frames between full tube updates, move just the first ring with the
  // stern. Recompute it from normals to avoid accumulating float32 drift.
  pinStart(point) {
    if (!this.mesh.visible || this._p[0].equals(point)) return;
    this._p[0].copy(point);
    this._moveRing(0);
    this.geometry.attributes.position.needsUpdate = true;
  }

  // The same for the vehicle's end: it moves every frame, so the last stretch of the tube goes along with it.
  pinEnd(point, reach = 0.6) {
    if (!this.mesh.visible || this._p[this.S].equals(point)) return;
    const P = this._p;
    const shift = this._t.subVectors(point, P[this.S]);
    let back = 0;
    for (let i = this.S; i > 0 && back < reach; i--) {
      const next = P[i].distanceTo(P[i - 1]);
      const f = 1 - back / reach;
      P[i].addScaledVector(shift, f * f * (3 - 2 * f));
      this._moveRing(i);
      back += next;
    }
    this.geometry.attributes.position.needsUpdate = true;
  }

  _moveRing(i) {
    const p = this._p[i];
    for (let j = 0; j <= this.R; j++) {
      const k = 3 * (i * (this.R + 1) + j);
      this.pos[k] = p.x + this.radius * this.nrm[k];
      this.pos[k + 1] = p.y + this.radius * this.nrm[k + 1];
      this.pos[k + 2] = p.z + this.radius * this.nrm[k + 2];
    }
  }

  _refreshBounds(points) {
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    for (let i = 0; i < points.length; i++) {
      const p = points[i];
      if (p.x < minX) minX = p.x; if (p.x > maxX) maxX = p.x;
      if (p.y < minY) minY = p.y; if (p.y > maxY) maxY = p.y;
      if (p.z < minZ) minZ = p.z; if (p.z > maxZ) maxZ = p.z;
    }
    const sphere = this.geometry.boundingSphere || (this.geometry.boundingSphere = new THREE.Sphere());
    sphere.center.set((minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5);
    const dx = maxX - minX, dy = maxY - minY, dz = maxZ - minZ;
    sphere.radius = 0.5 * Math.sqrt(dx * dx + dy * dy + dz * dz) + this.radius;
  }

  hide() { this.mesh.visible = false; }
  dispose() { this.geometry.dispose(); }
}
