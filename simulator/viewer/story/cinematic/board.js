// Storyboard loading and validation, shared by the player and the review capture tool (no DOM, no audio).
export async function loadBoard(id, signal) {
  if (!/^[a-z][a-z0-9_-]*$/.test(id)) throw new Error('Invalid storyboard ID');
  const response = await fetch(new URL(id + '.json', import.meta.url), {signal});
  if (!response.ok) throw new Error('Missing storyboard: ' + id);
  const board = await response.json();
  const valid = Array.isArray(board.shots) && board.shots.length && board.shots.every(function shotValid(shot) {
    return Number.isFinite(shot.duration) && shot.duration > 0 && shot.camera?.path?.length
      && (!shot.set || Object.hasOwn(board.sets || {}, shot.set));
  });
  if (!valid) throw new Error('Invalid shots: ' + id);
  return board;
}
