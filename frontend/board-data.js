// What the visits board shows, worked out from each visit's checklist state with the same
// functions the visit page uses. No DOM code, so the tests can check it too.

import { buildModel, checklistStats, visitStage } from './checklist-model.js';

const DAY = 24 * 60 * 60 * 1000;

// Monday 00:00 of the week `now` falls in.
function weekStart(now) {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  return start;
}

export function visitCard(template, visit) {
  const model = buildModel(template, visit.fields ?? {}, { finalized: visit.pipeline === 'done', warn: () => {} });
  const stats = checklistStats(model);
  return {
    visit,
    stage: visitStage(visit, model),
    filled: stats.filled,
    total: stats.total,
    byCopilot: stats.byCopilot,
    issues: stats.issues.length,
    conflicts: stats.issues.filter(({ field }) => field.status === 'Conflicting').length,
    // Ready or sent by the installer's override although issues are still open.
    markedReady: Boolean(visit.readyAt) && visit.pipeline === 'done' && stats.issues.length > 0,
  };
}

export function boardSummary(template, visits, { now = new Date() } = {}) {
  const cards = visits.map((visit) => visitCard(template, visit));
  const from = weekStart(now);
  const to = new Date(from.getTime() + 7 * DAY);
  const drafted = cards.filter((card) => card.visit.pipeline === 'done');
  const filled = drafted.reduce((sum, card) => sum + card.filled, 0);
  const byCopilot = drafted.reduce((sum, card) => sum + card.byCopilot, 0);
  const timed = drafted.filter(({ visit }) => visit.visitEnd && visit.draftedAt);
  const minutes = timed.map(({ visit }) => (new Date(visit.draftedAt) - new Date(visit.visitEnd)) / 60000);
  return {
    cards,
    kpis: {
      thisWeek: visits.filter((visit) => {
        const date = new Date(`${visit.date}T12:00`);
        return date >= from && date < to;
      }).length,
      // Of the answers in drafted checklists, the share the copilot filled and the installer
      // did not have to change.
      copilotShare: filled ? byCopilot / filled : 0,
      filled,
      byCopilot,
      openIssues: cards.reduce((sum, card) => sum + card.issues, 0),
      needsReview: cards.filter((card) => card.stage === 'review').length,
      avgMinutes: minutes.length ? minutes.reduce((sum, value) => sum + value, 0) / minutes.length : null,
      timedVisits: minutes.length,
    },
  };
}
