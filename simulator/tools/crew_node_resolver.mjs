// Resolve the viewer's browser import-map aliases for the offline crew rig audit.
const vendor = new URL('../viewer/vendor/three/', import.meta.url);

export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'three') {
    return {url: new URL('build/three.module.js', vendor).href, shortCircuit: true};
  }
  if (specifier.startsWith('three/addons/')) {
    return {url: new URL(`examples/jsm/${specifier.slice(13)}`, vendor).href, shortCircuit: true};
  }
  return nextResolve(specifier, context);
}
