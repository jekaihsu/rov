// Oil supply and return lines bend between the fixed manifold and the moving cylinder.
// Keep both ferrules pinned while redistributing the small movement over the free loop.
import * as THREE from 'three';

export const socketRise = -.245;
export const socketFore = .537;
export const socketOffset = .245;

export function hydraulicLine(kit, side, axis) {
  const end = new THREE.Vector3(side * socketOffset, socketRise, socketFore);
  const inverse = axis.clone().invert();
  const first = end.clone().applyQuaternion(inverse);
  const inlet = side > 0 ? .87 : .674;
  const curve = new THREE.CatmullRomCurve3([
    first, first.clone().add(new THREE.Vector3(0, .121, 0).applyQuaternion(inverse)),
    new THREE.Vector3(.273 * side, -.15, .411), new THREE.Vector3(.25 * side, .145, .365),
    new THREE.Vector3(.216 * side, .39, .198), new THREE.Vector3(.192 * side, inlet - .108, .09),
    new THREE.Vector3(.192 * side, inlet, .09),
  ]);
  const tube = new THREE.TubeGeometry(curve, 24, .019, 8);
  tube.morphTargetsRelative = true;
  const weights = Array.from(tube.attributes.uv.array.filter((v, i) => i % 2 === 0),
    u => 1 - THREE.MathUtils.smoothstep(u, 0, .72));
  tube.morphAttributes.position = [0, 1, 2].map(axis => {
    const offset = new THREE.BufferAttribute(new Float32Array(weights.length * 3), 3);
    for (let i = 0; i < weights.length; i++) offset.array[3 * i + axis] = weights[i];
    return offset;
  });
  const hose = kit.put('rubber', tube, 0, 0, 0);
  hose.name = side > 0 ? 'rod-hose' : 'blind-hose';
  hose.userData.hoseWeights = weights;
  hose.userData.function = side > 0 ? 'Flexible rod end supply' : 'Flexible cap end supply';
  const delta = new THREE.Vector3();
  return function bend(q) {
    delta.copy(end).applyQuaternion(inverse.copy(q).invert()).sub(first);
    delta.toArray(hose.morphTargetInfluences);
  };
}
