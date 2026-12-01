// Which presenter plays a between-job fragment. The default is the beat-stage stills in
// between_player.js. When the K2 storyboard player is on the branch, register it as "k2";
// a beat with boardId then uses that player, and every other beat stays on the stage.
let selected = 'stage';
const engines = new Map();

export function registerBetweenEngine(name, play) {
  if (typeof name !== 'string' || !name || typeof play !== 'function') return false;
  engines.set(name, play);
  return true;
}

export function useBetweenEngine(name) {
  if (name !== 'stage' && !engines.has(name)) return false;
  selected = name;
  return true;
}

export function currentBetweenEngine() {
  return selected;
}

// Test hook. Production code does not need to clear engines.
export function resetBetweenEngines() {
  engines.clear();
  selected = 'stage';
}

export function engineFor(beat) {
  if (!beat || selected === 'stage') return 'stage';
  if (!engines.has(selected)) return 'stage';
  if (selected === 'k2' && !beat.boardId) return 'stage';
  return selected;
}

// Returns false when the stage should play the beat itself.
export function runEngine(beat, options = {}) {
  const name = options.engine || engineFor(beat);
  if (name === 'stage') return false;
  const play = engines.get(name);
  if (!play) return false;
  return play(beat, options);
}
