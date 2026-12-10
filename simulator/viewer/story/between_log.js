// The story menu's 日誌 tab: fragments the player has already seen, each one replayable.
import { element } from './beat_stage.js';
import { BEATS, STRINGS, loadSeen } from './between_model.js';
import { playBeatId } from './between_player.js';

export function mountBetweenLog(pane) {
  const root = element('div', 'between-log');
  root.id = 'betweenLog';
  pane.append(root);
  function refresh() {
    const seen = new Set(loadSeen());
    const rows = BEATS.filter(function known(beat) {
      return seen.has(beat.id);
    });
    root.replaceChildren();
    if (!rows.length) {
      root.append(element('p', 'between-log-empty', STRINGS.logEmpty));
      return;
    }
    for (const beat of rows) {
      const row = element('div', 'between-log-row');
      const copy = element('div');
      const spoken = beat.shots.find(function withLine(shot) {
        return shot.lineKey;
      });
      copy.append(element('strong', '', STRINGS[beat.titleKey]));
      if (spoken) copy.append(element('p', '', STRINGS[spoken.lineKey]));
      const button = element('button', 'bp-link', STRINGS.replay);
      button.type = 'button';
      button.dataset.betweenReplay = beat.id;
      button.addEventListener('click', function replay() {
        playBeatId(beat.id);
      });
      row.append(copy, button);
      root.append(row);
    }
  }
  refresh();
  return { refresh };
}
