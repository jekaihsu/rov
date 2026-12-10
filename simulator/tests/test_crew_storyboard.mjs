// Storyboard shots name a person, a deck position and an action, and the camera stays off the face.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {CREW_ACTIONS, actionPose} from '../viewer/crew/actions.js';
import {DECK_FOUR, ROSTER} from '../viewer/crew/roster.js';
import {avoidFaceCloseup, validateCrewStoryboard} from '../viewer/crew/storyboard.js';

const shots = validateCrewStoryboard(JSON.parse(readFileSync(
  new URL('../viewer/crew/shots.json', import.meta.url), 'utf8')), 'shots.json');

function byId(id) {
  return shots.find((shot) => shot.id === id);
}

test('the deck shots place the four crew and every person has a shot', function () {
  const launch = byId('deck-launch').cast.map((member) => member.id).sort();
  const held = byId('deck-hold').cast.map((member) => member.id).sort();
  assert.deepEqual(launch, [...DECK_FOUR].sort());
  assert.deepEqual(held, [...DECK_FOUR].sort());
  const seen = new Set(shots.flatMap((shot) => shot.cast.map((member) => member.id)));
  for (const person of ROSTER) assert.equal(seen.has(person.id), true, person.id);
});

test('every named action is used and produces a pose', function () {
  const used = new Set(shots.flatMap((shot) => shot.cast.map((member) => member.action)));
  for (const action of CREW_ACTIONS) {
    assert.equal(used.has(action), true, action);
    const posed = actionPose(action, 0.4);
    assert.equal(posed.clip, 'Idle');
    assert.equal(typeof posed.pose, 'object');
  }
  assert.throws(() => actionPose('sprint'), /unknown crew action/);
});

test('every crew member holds the radio beside the lower face, with an elbow below the hand', function () {
  for (const person of ROSTER) {
    const {pose} = actionPose('radio', 0.85, person.height);
    // The upright glove's finger target is beside the microphone, about 10–24 cm
    // below the crown. The former shared target put it above the shortest head.
    const belowCrown = person.height - pose.gripR.aim[1];
    assert.ok(belowCrown >= 0.10 && belowCrown <= 0.24, `${person.id}: radio is above/below the face`);
    assert.ok(pose.elbowR[1] < pose.handR[1] && pose.elbowR[1] > person.height * 0.5,
      `${person.id}: radio elbow must stay between waist and wrist`);
  }
});

test('radio height fitting does not move the fixed console contact targets', function () {
  const reference = actionPose('screen', 0.85).pose;
  for (const person of ROSTER) {
    const current = actionPose('screen', 0.85, person.height).pose;
    for (const key of ['handL', 'handR', 'gripL', 'gripR']) {
      assert.deepEqual(current[key], reference[key], `${person.id}: keyboard target ${key} moved`);
    }
  }
});

test('a face filling the centre of the frame pushes the camera back', function () {
  const position = [0, 1.6, 0];
  const look = [0, 1.6, 5];
  const close = avoidFaceCloseup(position, look, [[0, 1.6, 0.8]], 46);
  assert.equal(close.moved, true);
  assert.ok(close.position[2] < position[2]);
  const distance = Math.hypot(close.position[0], close.position[1] - 1.6, close.position[2] - 0.8);
  assert.ok(distance > 0.8);
  const aside = avoidFaceCloseup(position, look, [[4, 1.6, 0.3]], 46);
  assert.equal(aside.moved, false);
  assert.deepEqual(aside.position, position);
});

test('a shot with an unknown action is rejected', function () {
  assert.throws(() => validateCrewStoryboard({
    shots: [{id: 'bad', cast: [{id: 'lin_cen', at: [0, 0, 1], yaw: 0, action: 'sprint'}]}],
  }), /unknown action/);
});
