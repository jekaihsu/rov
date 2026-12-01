// When a filed report should play its fragment: after the results screen's next job,
// or on the way into the next contract if that fragment was never seen.
import { markSeen, pendingBefore, shouldPlayAfter } from './between_model.js';
import { playBetween } from './between_player.js';

function playOnce(beat, proceed) {
  playBetween(beat, {
    onEnd() {
      markSeen(beat.id);
      proceed();
    },
  });
}

export function playAfterReport(contractId, outcome, proceed, storage) {
  const beat = shouldPlayAfter(contractId, outcome, storage);
  if (!beat) {
    proceed();
    return;
  }
  playOnce(beat, proceed);
}

export function playBeforeContract(contractId, save, proceed, storage) {
  const beat = pendingBefore(contractId, save, storage);
  if (!beat) {
    proceed();
    return;
  }
  playOnce(beat, proceed);
}
