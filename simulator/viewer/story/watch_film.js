// Storyboard beats inside the season-end watches: plays the beat's film with the log-book variant this run earned
// (a beat with `outcome: "aborted"` earlier in the run shows the unchecked field), then lets the host advance as
// soon as the film ends or is skipped. The player owns picture, sound and controls while it runs. No DOM: `play` is
// cinematic/player.js playBoard, passed in by the watch.

export function createWatchFilm(play) {
  let playback = null;
  let ended = false;
  let outcome = null;
  function stop() {
    playback?.abort();
    playback = null;
    ended = false;
  }
  return {
    /** Call on every beat entry; starts the film for a storyboard beat and remembers the run's outcome. */
    enter(beat) {
      stop();
      if (beat.outcome) outcome = beat.outcome;
      if (!beat.storyboard) return;
      playback = new AbortController();
      const variant = outcome === 'aborted' ? 'unchecked' : 'photo';
      play(beat.storyboard, {signal: playback.signal, variant, onEnd() { ended = true; }});
    },
    /** True while a storyboard beat's film still holds the watch. */
    holding(beat) {
      return !!beat?.storyboard && !ended;
    },
    /** The next node once the film has finished, else null. */
    next(beat) {
      return beat?.storyboard && ended ? beat.next : null;
    },
    clear() {
      stop();
      outcome = null;
    },
  };
}
