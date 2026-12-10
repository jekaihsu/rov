// Keeps the survey aids (objective markers, guide line, current arrow, tether wrap rings, contact dots) out of the
// picture while a chapter or continue title card (brand/chapter_card.js) is on screen, the way the cold open does,
// and puts each one back as it was when the card goes.

const CARD_SELECTOR = '.brand-card-overlay';

/**
 * hidden: the aid objects (app.js surveyView.hidden). Returns a function to call once per frame, after every other
 * module has set the aids' visibility for that frame.
 */
export function installCardAids(hidden) {
  let kept = null;
  return function hideAidsUnderCard() {
    const card = globalThis.document?.querySelector(CARD_SELECTOR);
    if (card) {
      if (!kept) kept = hidden.map(function wasVisible(object) {
        return !!object?.visible;
      });
      for (const object of hidden) {
        if (object) object.visible = false;
      }
      return;
    }
    if (!kept) return;
    hidden.forEach(function restore(object, index) {
      if (object) object.visible = kept[index];
    });
    kept = null;
  };
}
