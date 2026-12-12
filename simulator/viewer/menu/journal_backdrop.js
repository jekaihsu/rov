// Pure mapping from career progress to the live main-menu backdrop (scene key + place line).
// Kept free of DOM / three.js so node tests can load it.

const CHAPTER_SCENES = {
  prologue: 'tutorial_pool',
  ch1: 'harbor_inspection',
  ch2: 'aquaculture_pen',
  ch3: 'wind_set',
  ch4: 'cable_survey',
  ch5: 'cable_recheck',
};

export function backdropChapter(career, next) {
  const order = Object.keys(CHAPTER_SCENES);
  let reached = Math.max(0, order.indexOf(next?.chapter));
  for (const contract of career.data.contracts) {
    if (career.save.contracts[contract.id]?.completed) {
      reached = Math.max(reached, order.indexOf(contract.chapter));
    }
  }
  return order[reached];
}

/** Scene key for the live menu shot: matches the continue assignment, else the reached chapter. */
export function backdropScene(career, next) {
  if (next?.scenario) return next.scenario;
  return CHAPTER_SCENES[backdropChapter(career, next)] || 'harbor_inspection';
}

export function backdropLocation(locations, career, next) {
  const scene = backdropScene(career, next);
  const chapter = backdropChapter(career, next);
  if (scene === 'aquaculture_pen_slack') return locations.aquaculture_pen;
  return locations[scene] || locations[next?.chapter] || locations[chapter] || locations.prologue || '';
}

const SYMBOLS = {
  prologue: 'pool', ch1: 'harbor', ch2: 'pen', ch3: 'offshore', ch4: 'incident', ch5: 'incident',
};
const PREVIEW_SITES = new Set(['aquaculture_pen', 'sonar_search', 'cable_survey', 'cable_recheck']);

/** Locked cards show a drawing. Show the blocking requirement without needing a pointer tooltip. */
export function journalCard(contract, status, medal, fallback) {
  const site = contract.scenario === 'aquaculture_pen_slack' ? 'aquaculture_pen' : contract.scenario;
  const scenario = status.available ? site : '';
  const image = PREVIEW_SITES.has(scenario) ? new URL(`./previews/${scenario}.jpg`, import.meta.url).href : '';
  return {
    symbol: SYMBOLS[contract.chapter] || 'generic',
    scenario,
    image,
    sub: status.available ? medal : status.reasons[0]?.text || fallback,
  };
}
