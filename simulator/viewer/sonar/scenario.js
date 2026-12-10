// Scenario rules for the acoustic search exercise: its target must be found by sonar, so neither the 3D objective
// marker nor the HUD map may reveal where it is. Its variants (sonar_search_echoes) share the rule.
const ACOUSTIC_SEARCH = 'sonar_search';

export function hidesTargets(world) {
  const key = String(world?.scenario?.key || '');
  return key.startsWith(ACOUSTIC_SEARCH) || ['cable_repair', 'cable_perimeter'].includes(key);
}
