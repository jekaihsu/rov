// The people who can stand on deck or in a storyboard shot. Bodies are one GLB each, built from the
// CC0 worker rig by cad/build_crew_characters.py. Clothing colors are baked into the file; height is
// applied here so the skeleton (and the shared clips) stay identical.
//
// Lin Cen supervises, Zhou Kai tends the tether, Fang Qing runs the deck, Ma Li pilots. Yeh Li and
// Weng Ci are the clients who come aboard in the script. No manufacturer marks.

// suit / vest / helmet are linear RGB, the same values baked by cad/build_crew_characters.py.
// They document the authored palette; distance LODs retain the same colors as vertex attributes.
export const ROSTER = Object.freeze([
  Object.freeze({id: 'lin_cen', file: 'crew/lin_cen.glb', height: 1.78, role: 'supervisor',
    suit: [0.10, 0.15, 0.22], vest: [0.92, 0.36, 0.05], helmet: [0.93, 0.93, 0.90]}),
  Object.freeze({id: 'zhou_kai', file: 'crew/zhou_kai.glb', height: 1.76, role: 'tender',
    suit: [0.28, 0.31, 0.34], vest: [0.86, 0.68, 0.08], helmet: [0.90, 0.90, 0.86]}),
  Object.freeze({id: 'fang_qing', file: 'crew/fang_qing.glb', height: 1.65, role: 'deck',
    suit: [0.12, 0.18, 0.28], vest: [0.95, 0.42, 0.08], helmet: [0.90, 0.74, 0.08]}),
  Object.freeze({id: 'ma_li', file: 'crew/ma_li.glb', height: 1.80, role: 'senior',
    suit: [0.08, 0.14, 0.26], vest: [0.55, 0.16, 0.10], helmet: [0.18, 0.22, 0.28]}),
  Object.freeze({id: 'yeh_li', file: 'crew/yeh_li.glb', height: 1.66, role: 'harbor',
    suit: [0.32, 0.36, 0.40], vest: [0.95, 0.45, 0.10], helmet: [0.94, 0.94, 0.92]}),
  Object.freeze({id: 'weng_ci', file: 'crew/weng_ci.glb', height: 1.62, role: 'farm',
    suit: [0.16, 0.26, 0.24], vest: [0.78, 0.62, 0.10], helmet: [0.62, 0.58, 0.42]}),
]);

export const DECK_FOUR = Object.freeze(['lin_cen', 'zhou_kai', 'fang_qing', 'ma_li']);

export function crewById(id) {
  return ROSTER.find((person) => person.id === id) || null;
}
