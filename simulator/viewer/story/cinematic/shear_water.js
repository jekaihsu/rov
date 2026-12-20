// Finite work light in blue-green water. Far-field light also supplies the environment reflected by
// the sheared metal. Flecks are advected from rest positions to keep scrubbing deterministic.
import * as THREE from 'three';
import {seeded} from './shear_surface.js';

function field() {
  const width = 256;
  const height = width / 2;
  const pixels = new Uint16Array(width * height * 4);
  for (let y = 0; y < height; y++) {
    const v = y / height;
    for (let x = 0; x < width; x++) {
      const u = x / width;
      const strip = Math.exp(-(((u - .83) / .11) ** 2 + ((v - .72) / .066) ** 2));
      const top = Math.exp(-(((u - .32) / .24) ** 2 + ((v - .86) / .13) ** 2));
      const i = 4 * (x + width * y);
      const half = THREE.DataUtils.toHalfFloat;
      pixels[i] = half(.022 + .16 * v + 3 * strip + .43 * top);
      pixels[i + 1] = half(.039 + .23 * v + 3 * strip + .78 * top);
      pixels[i + 2] = half(.052 + .32 * v + 2.68 * strip + 1.1 * top);
      pixels[i + 3] = half(1);
    }
  }
  const texture = new THREE.DataTexture(pixels, width, height, THREE.RGBAFormat, THREE.HalfFloatType);
  texture.mapping = THREE.EquirectangularReflectionMapping;
  texture.needsUpdate = true;
  return texture;
}

function haze(scene) {
  const material = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    vertexShader: `
      varying vec3 ray;
      void main() {
        ray = position - cameraPosition;
        gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec3 ray;
      void main() {
        vec3 d = normalize(ray);
        float lobe = max(0., dot(d, normalize(vec3(-.5,.37,-.65))));
        float beam = pow(lobe, 9.) * (.90 + .055 * sin(d.x*35.+d.y*13.) + .045*cos(d.z*64.+d.y*37.));
        float bed = smoothstep(.21,.5,-d.y);
        vec3 col = vec3(.004,.023,.037) + vec3(.021,.117,.156)*beam;
        col += vec3(.072,.10,.097)*bed*(.86+.09*sin(d.y*110.+6.*d.x));
        gl_FragColor = vec4(col,1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
  const globe = new THREE.Mesh(new THREE.SphereGeometry(73, 32, 24), material);
  scene.add(globe);
}

function sediment(scene, low) {
  const count = low ? 420 : 1050;
  const random = seeded(643);
  const rest = new Float32Array(count * 4);
  const geo = new THREE.BufferGeometry();
  const position = new THREE.BufferAttribute(new Float32Array(count * 3), 3);
  const size = new THREE.BufferAttribute(new Float32Array(count), 1);
  for (let i = 0; i < count; i++) {
    rest.set([(random() - .5) * 32, (random() - .5) * 17, -18 + random() * 23, random()], i * 4);
    size.setX(i, .55 + random() ** 4 * 2.8);
  }
  geo.setAttribute('position', position);
  geo.setAttribute('grain', size);
  const dust = new THREE.Points(geo, new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    vertexShader: `
      attribute float grain;
      varying float strength;
      void main() {
        vec4 p = modelViewMatrix * vec4(position, 1.);
        gl_Position = projectionMatrix * p;
        float blur = abs(p.z+9.);
        gl_PointSize = clamp((grain*19.+blur*3.) / max(.5, -p.z), 1., 24.);
        strength = .46 / (1. + .095*blur + .08*gl_PointSize);
      }`,
    fragmentShader: `
      varying float strength;
      void main() {
        float profile = 1. - smoothstep(.0,.5, distance(gl_PointCoord,vec2(.5)));
        gl_FragColor = vec4(.74,.94,.93,strength*profile);
      }`,
  }));
  dust.frustumCulled = false;
  scene.add(dust);
  return function drift({t, age}) {
    for (let k = 0; k < count; k++) {
      const i = k * 4;
      const phase = rest[i + 3];
      const wash = .42 * age * Math.exp(-1.4 * age);
      const dx = phase * (wash + .19 * t) + .067 * Math.sin(6 * phase + t * 2);
      position.setXYZ(k, rest[i] + dx, rest[i + 1] + .08 * Math.sin(t + i) - .11 * t * phase,
        rest[i + 2] + .05 * Math.cos(.52 * t + i));
    }
    position.needsUpdate = true;
  };
}

// A few dull scraps of bedding catch in the wake when the halves let go. Start on the
// jacket's exposed lip. Water damps the initial impulse and the particles settle in the current.
function loosenedFibres(scene) {
  const count = 42;
  const material = new THREE.MeshStandardMaterial({color: 0x655f50, roughness: .83});
  const flecks = new THREE.InstancedMesh(new THREE.OctahedronGeometry(), material, count);
  const random = seeded(418);
  const seeds = Array.from({length: count}, function chip() {
    return {angle: random() * 1.66 + .86, drift: .31 + random() * .47, spin: random() * 3 - 1.5,
      scale: .003 + random() ** 2 * .012, delay: random() * .094};
  });
  const flake = new THREE.Object3D();
  flecks.frustumCulled = false;
  scene.add(flecks);
  return function disturb({age}) {
    let active = 0;
    for (let k = 0; k < count; k++) {
      const {angle, drift, spin, scale, delay} = seeds[k];
      const dt = age - delay;
      if (dt <= 0) continue;
      const travel = -Math.expm1(-3.9 * dt);
      const swing = Math.sin(spin * dt * 3);
      const side = k % 2 ? -1 : 1;
      const x = side * (.19 + delay * 3.6 + travel * drift) + .085 * dt;
      const y = Math.cos(angle) * (.78 + .23 * travel) - .14 + .09 * swing - drift * dt;
      const z = Math.sin(angle) * 1.12 + travel * drift * 1.26 + .085 * swing;
      flake.position.set(x, y, z);
      flake.rotation.set(spin * dt, angle + swing, spin * travel * 2);
      flake.scale.set(scale, scale * .51, scale * (1.9 + spin));
      flake.updateMatrix();
      flecks.setMatrixAt(active++, flake.matrix);
    }
    flecks.count = active;
    flecks.instanceMatrix.needsUpdate = true;
  };
}

export function inspectionLight(scene, low) {
  scene.environment = field();
  scene.fog = new THREE.FogExp2(0x105269, .022);
  const warm = new THREE.DirectionalLight(0xfff2d9, 3.24);
  warm.position.set(4, 6.4, 5.2);
  warm.castShadow = !low;
  warm.shadow.mapSize.set(1024, 1024);
  warm.shadow.normalBias = .008;
  warm.shadow.bias = -.00017;
  Object.assign(warm.shadow.camera, {left: -6, right: 6, bottom: -6, top: 6, near: .2, far: 24});
  warm.shadow.camera.updateProjectionMatrix();
  const rim = new THREE.DirectionalLight(0x81dcff, 4.4);
  rim.position.set(-4, 4.3, -4);
  const fill = new THREE.PointLight(0xc3ebff, 62, 19);
  fill.position.set(2.1, 1.2, 5.6);
  scene.add(warm, rim, fill, new THREE.HemisphereLight(0x68bfeb, 0x244650, .66));
  haze(scene);
  const drift = sediment(scene, low);
  const dislodge = loosenedFibres(scene);
  return function move(pose) {
    drift(pose);
    dislodge(pose);
  };
}
