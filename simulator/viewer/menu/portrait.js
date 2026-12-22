// Foreground light and umbilical for the launch screens, in vehicle-local metres.
// In a dive the tether comes from the simulator. This short segment is only a menu prop.
import * as THREE from 'three';
import {onItsBack} from '../tether/deck_clamp.js';
import {leaveDirection} from '../tether/outlet.js';

const AFT = new THREE.Vector3(0, 0, -1);
const FROM_SPRING = [[.018, .34, -.19], [.068, .72, -.33], [.11, 1.5, -.54], [.13, 3.5, -.79]];
const FROM_BACK = [[.03, .27, -.2], [.09, .52, -.45], [.14, .9, -.8], [.12, 1.8, -1.5], [.04, 3.5, -2.1]];
const FROM_STERN = [[.055, .10, -.34], [.14, .34, -.58], [.16, .7, -.88], [.12, 1.7, -1.6], [.04, 3.5, -2.1]];

function tether(vehicle) {
  // The work vehicle has an inclined strain spring above its physics anchor.
  // Continue out of the top of the actual spring rather than through its side.
  const spring = vehicle.model.getObjectByName('Tether_spring_core') ||
    vehicle.model.getObjectByName('Tether spring core');
  const start = vehicle.tetherAnchor.clone();
  const forward = new THREE.Vector3(0, .10, -1).normalize();
  if (spring) {
    spring.getWorldPosition(start);
    forward.set(0, 1, 0).transformDirection(spring.matrixWorld);
    start.addScaledVector(forward, .078);
  }
  const clamped = !spring && onItsBack(start);
  if (clamped) leaveDirection(start, AFT, forward);
  const offsets = spring ? FROM_SPRING : clamped ? FROM_BACK : FROM_STERN;
  const path = [start, start.clone().addScaledVector(forward, .13)];
  for (const [x, y, z] of offsets) path.push(start.clone().add(new THREE.Vector3(x, y, z)));
  const curve = new THREE.CatmullRomCurve3(path);
  const geometry = new THREE.TubeGeometry(curve, 58, .008, 8, false);
  const material = new THREE.MeshStandardMaterial({color: 0xe5a739, roughness: .62});
  return new THREE.Mesh(geometry, material);
}

// A faint cone of scattered light in the water. The two spotlights themselves illuminate solids.
function scatter() {
  const geometry = new THREE.CylinderGeometry(.245, .028, .93, 32, 1, true);
  geometry.translate(0, .465, 0);
  geometry.rotateX(Math.PI / 2);
  const material = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexShader: `
      varying float along;
      varying float incidence;
      void main() {
        vec4 eye = modelViewMatrix * vec4(position, 1.);
        along = uv.y;
        incidence = max(0., dot(normalize(-eye.xyz), normalMatrix * normal));
        gl_Position = projectionMatrix * eye;
      }`,
    fragmentShader: `
      varying float along;
      varying float incidence;
      void main() {
        float falloff = (1. - smoothstep(0., 1., along)) / (1. + 6. * along);
        gl_FragColor = vec4(.70, .94, 1., .57 * incidence * falloff);
      }`,
  });
  return new THREE.Mesh(geometry, material);
}

// A few flecks of backscatter in one draw. Seeded for a stable shot after resizing/reloading.
function suspendedParticles() {
  let seed = 12654;
  function sample() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const xyz = [];
  for (let i = 0; i < 760; i++) xyz.push((sample() - .5) * 4, (sample() - .5) * 2, (sample() - .5) * 3);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(xyz, 3));
  const material = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexShader: `
      varying float intensity;
      void main() {
        vec4 eye = modelViewMatrix * vec4(position, 1.);
        float noise = fract(position.y * 132.);
        intensity = (.06 + .29 * noise) * smoothstep(.35, .9, -eye.z);
        gl_Position = projectionMatrix * eye;
        gl_PointSize = clamp((2. + noise * 4.) / -eye.z, 1., 8.);
      }`,
    fragmentShader: `
      varying float intensity;
      void main() {
        float r = length(gl_PointCoord - .5);
        gl_FragColor = vec4(.62, .94, 1., intensity * (1. - smoothstep(0., .5, r)));
      }`,
  });
  return new THREE.Points(geometry, material);
}

export function createPortrait(vehicle, scene) {
  const rig = new THREE.Group();
  const motes = suspendedParticles();
  scene.add(motes);
  rig.add(tether(vehicle));
  // On split flotation blocks, a side view hides the feedthrough between the two floats.
  const split = vehicle.model.getObjectByName('Umbilical_feedthrough') ||
    vehicle.model.getObjectByName('Umbilical feedthrough');
  const optics = vehicle.lampAnchors;
  for (const optical of optics) {
    const beam = scatter();
    beam.position.copy(optical.position).addScaledVector(optical.direction, .014);
    beam.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), optical.direction);
    rig.add(beam);
  }
  vehicle.root.add(rig);
  return {
    yaw: split ? .32 : .055,
    update(visible, anchor, time) {
      rig.visible = motes.visible = visible;
      if (!visible) return;
      motes.position.copy(anchor);
      motes.position.y += .14 * Math.sin(time * .14);
      motes.rotation.y = time * .014;
    },
    dispose() {
      motes.removeFromParent();
      motes.geometry.dispose();
      motes.material.dispose();
      rig.removeFromParent();
      for (const part of rig.children) {
        part.geometry.dispose();
        part.material.dispose();
      }
    },
  };
}
