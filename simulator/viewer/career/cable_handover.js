// Two visits to the crossing. The pre-repair lane and the west support share the same seabed reference.
// Bring only submitted observations forward. They help find the site, never complete a new inspection.
import { COPY } from './copy.js';

function lastReport(save, contract) {
  return save.logbook?.findLast(function submitted(line) {
    return line.contract === contract && line.site === 'cable_survey' &&
      (line.outcome === 'complete' || line.outcome === 'partial');
  });
}

function delivered(report, id) {
  return report?.deliverables?.find(item => item.id === id && item.done);
}

function bearing(reference, template) {
  const [depth, heading, pitch] = reference;
  return template.replace('{depth}', depth.toFixed(1))
    .replace('{heading}', String(Math.round(heading) % 360).padStart(3, '0'))
    .replace('{pitch}', String(Math.round(pitch)));
}

export function withCableHandover(contract, save) {
  if (!save || contract?.id !== 'c5_callback') return contract;
  const copy = COPY.cableHandover;
  const previous = lastReport(save, 'c5_suspend');
  const lane = delivered(previous, 'lane');
  const acknowledged = delivered(previous, 'stop');
  const rock = delivered(lastReport(save, 'c4_perimeter'), 'rock');
  const notes = [];
  let start = copy.reacquire;
  let reference = '';
  if (lane) {
    notes.push(acknowledged ? copy.readBack : copy.noReadBack);
    if (lane.capturePose) {
      reference = bearing(lane.capturePose, copy.lastPose);
      notes.push(reference);
      start = bearing(lane.capturePose, copy.resume);
    } else {
      notes.push(copy.unlogged);
    }
  } else {
    notes.push(copy.noLane);
  }
  if (rock) notes.push(copy.rock);
  return {
    ...contract,
    brief: [contract.brief, ...notes].join(' '),
    radio: { ...contract.radio, start },
    deliverables: contract.deliverables.map(function firstShot(item) {
      return item.id === 'west' && reference ? { ...item, handover: reference } : item;
    }),
  };
}
