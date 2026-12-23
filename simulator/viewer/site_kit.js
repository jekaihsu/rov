// Shared loader for the untextured CAD kits of fixed structures (cad/detailed_site.py): every part has two detail
// levels, "<part>_0" and "<part>_1", with the paint colour and baked daylight in the vertex colours.
import {loadGLTF} from './glb.js';

export const SITE_KITS = Object.freeze({
  pen: './models/aquaculture/pen_fittings.glb',
  jacket: './models/offshore/jacket_topside.glb'
});

/** True where a kit can be read: in the browser, or in a tool that passes its own loader. */
export function canLoadKit(loader) {
  return Boolean(loader) || typeof document !== 'undefined';
}

/** Part name -> geometry, near level or (low detail) the light one. */
export async function loadSiteKit(name, {detail = 'medium', loader = null} = {}) {
  const url = new URL(SITE_KITS[name], import.meta.url);
  const {scene} = await (loader || loadGLTF)(url.href);
  const level = detail === 'low' ? '_1' : '_0';
  const parts = new Map();
  scene.traverse(function sortPart(mesh) {
    if (!mesh.isMesh) return;
    if (mesh.name.endsWith(level)) parts.set(mesh.name.slice(0, -2), mesh.geometry);
    else mesh.geometry.dispose();
  });
  return parts;
}
