// A confirmed tether break is a maintenance record. No replacement price or repair outcome is known.
// Record the first fracture, not the tail tension after separation. Never infer damage from a warning.
import { COPY } from './copy.js';

export function normalizeIncident(value) {
  if (value?.type !== 'tether_break') return null;
  const where = ['gland', 'chafe', 'cable'].includes(value.where) ? value.where : 'unknown';
  const record = { type: 'tether_break', status: 'inspection_pending', where };
  for (const field of ['t', 'from_spool_m', 'tension_n']) {
    const measured = value[field];
    if (Number.isFinite(measured) && measured >= 0) record[field] = measured;
  }
  if (Number.isInteger(value.reputationDelta) && value.reputationDelta <= 0) {
    record.reputationDelta = value.reputationDelta;
  }
  return record;
}

export function tetherIncident(tether) {
  if (tether?.broken !== true) return null;
  const event = tether.fracture || tether.events?.findLast(entry => entry?.type === 'tether_break');
  return normalizeIncident({
    type: 'tether_break',
    where: event?.where || tether.break_reason,
    t: event?.t,
    from_spool_m: event?.from_spool_m,
    tension_n: event?.tension_n,
  });
}

// The active checkpoint is also consumed when a direct scenario link is reloaded without visiting the menu.
export function checkpoint(dive, snapshot) {
  const incident = snapshot.incident || tetherIncident({ broken: snapshot.tetherBroken });
  return { ...dive, deliverables: snapshot.items, ...(incident ? { incident } : {}) };
}

export function loggedBreak(save, id, contract) {
  if (!id) return null;
  return save.logbook?.findLast(line => line.id === id && line.contract === contract && line.incident) || null;
}

export function previousIncident(save, contract) {
  return save.logbook?.findLast(line => line.contract === contract)?.incident;
}

export function incidentText(incident) {
  const source = normalizeIncident(incident);
  if (!source) return '';
  const copy = COPY.tetherIncident;
  const parts = [copy[source.where]];
  if (source.from_spool_m != null) parts.push(copy.distance.replace('{m}', source.from_spool_m.toFixed(1)));
  if (source.tension_n != null) parts.push(copy.load.replace('{n}', source.tension_n.toFixed(1)));
  if (source.reputationDelta != null) parts.push(copy.reputation.replace('{delta}', String(source.reputationDelta)));
  parts.push(copy.pending);
  return parts.join(' · ');
}
