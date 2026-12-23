// Where a vehicle holds the end of its cable, judged by the height of the gland the host names. Every hull that has it
// on its back brings its own clamp or sleeve in its model (tether/outlet.js).

export const DECK_CLAMP_HEIGHT = 0.18;      // a gland this far above the hull's centre sits on its back

export function onItsBack(gland) {
  return gland.y >= DECK_CLAMP_HEIGHT;
}
