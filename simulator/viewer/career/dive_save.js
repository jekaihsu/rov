// A direct launch or retry skips menu boot. File a checkpointed break before the next dive can overwrite it,
// while keeping the exam's fidelity stash intact until the player actually returns to the menu.
import { closeAbandonedDive } from './rules.js';
import { loadCareer, storeCareer } from './save.js';

export function loadDiveSave(options = {}) {
  const save = loadCareer(options);
  if (save.activeDive?.incident && closeAbandonedDive(save)) storeCareer(save, options);
  return save;
}
