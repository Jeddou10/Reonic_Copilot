// Checks the visit list in visits.js against Reonic's checklist template:
//   1. every field names a real checklist item, and every choice is one of its options,
//   2. each visit lands in the stage the board should show,
//   3. no visit has a signature filled in,
//   4. the board actions: "marked ready" override, delete and undo in the tab store.
// Run: node test-visits.mjs

import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { visits } from './visits.js';
import { buildModel, checklistStats, visitStage } from './checklist-model.js';
import { boardSummary } from './board-data.js';

const template = JSON.parse(readFileSync(new URL('../data/raw/checklist/checklist.example.en.json', import.meta.url), 'utf8'));
const items = new Map();
for (const item of template.blocks.flatMap((block) => block.segments).flatMap((segment) => segment.items)) items.set(item.id.slice(0, 8), item);

let passed = 0;
const check = (name, test) => {
  test();
  passed += 1;
  console.log(`ok  ${name}`);
};

check('ids are unique and every visit has its list details', () => {
  assert.equal(new Set(visits.map((visit) => visit.id)).size, visits.length);
  for (const visit of visits) {
    for (const key of ['id', 'name', 'address', 'date', 'installer', 'cover', 'systems']) assert.ok(visit[key], `${visit.id} has no ${key}`);
  }
});

check('fields name real items, and choices are real options', () => {
  for (const visit of visits) {
    for (const [id8, state] of Object.entries(visit.fields ?? {})) {
      const item = items.get(id8);
      assert.ok(item, `${visit.id}: unknown item ${id8}`);
      assert.notEqual(item.type, 'Signature', `${visit.id}: signature ${id8} is filled`);
      if (item.type === 'Image') {
        assert.ok(Array.isArray(state.slots) && state.slots.length <= item.parts.length, `${visit.id}: ${id8} needs slots`);
        continue;
      }
      if (state.status || !['Radio', 'Checkbox'].includes(item.type)) continue;
      const options = item.parts.map((part) => part.text);
      for (const value of [].concat(state.value)) assert.ok(options.includes(value), `${visit.id}: "${value}" is not an option of ${id8}`);
    }
  }
});

check('Fischer and Hoffmann are processing: the pipeline has not run on them yet', () => {
  for (const id of ['fischer', 'hoffmann']) {
    const visit = visits.find((candidate) => candidate.id === id);
    const model = buildModel(template, visit.fields ?? {}, { finalized: false, warn: () => {} });
    assert.equal(visitStage(visit, model), 'processing', id);
    assert.equal(checklistStats(model).issues.length, 0, id);
  }
});

check('Becker matches the visit page: 29 of 46 answered, 13 issues, needs review', () => {
  const becker = visits.find((visit) => visit.id === 'becker');
  const model = buildModel(template, becker.fields, { warn: () => {} });
  const stats = checklistStats(model);
  assert.deepEqual([stats.filled, stats.total, stats.issues.length], [29, 46, 13]);
  assert.equal(visitStage(becker, model), 'review');
});

check('the KPIs add up', () => {
  const summary = boardSummary(template, visits, { now: new Date('2026-12-12T12:00') });
  assert.equal(summary.kpis.openIssues, summary.cards.reduce((sum, card) => sum + card.issues, 0));
  assert.equal(summary.kpis.thisWeek, visits.filter((visit) => visit.date >= '2026-12-07').length);
  assert.equal(summary.kpis.copilotShare, 1);
  assert.equal(Math.round(summary.kpis.avgMinutes), 9);
});

check('marked ready on the board: Ready with its open issues counted, back to review without the mark', () => {
  const becker = visits.find((visit) => visit.id === 'becker');
  const model = buildModel(template, becker.fields, { warn: () => {} });
  assert.equal(visitStage({ ...becker, readyAt: '2026-12-12T10:00:00Z' }, model), 'ready');
  assert.equal(visitStage({ ...becker, readyAt: '2026-12-12T10:00:00Z', sentAt: '2026-12-12T11:00:00Z' }, model), 'sent');
  assert.equal(visitStage({ ...becker, readyAt: null, sentAt: '2026-12-12T11:00:00Z' }, model), 'review');
  const [card] = boardSummary(template, [{ ...becker, readyAt: '2026-12-12T10:00:00Z' }]).cards;
  assert.deepEqual([card.stage, card.issues, card.markedReady], ['ready', 13, true]);
  assert.equal(boardSummary(template, [becker]).cards[0].markedReady, false);
});

// visit-store.js keeps the tab's state in sessionStorage: a Map stands in for it here.
const memory = new Map();
globalThis.sessionStorage = {
  getItem: (key) => memory.get(key) ?? null,
  setItem: (key, value) => memory.set(key, String(value)),
  removeItem: (key) => memory.delete(key),
};
const store = await import('./visit-store.js');

check('board actions in the tab store: ready override, back to review, delete and undo', () => {
  store.resetChanges();
  store.setReady('becker', '2026-12-12T10:00:00Z');
  store.setSent('becker', '2026-12-12T11:00:00Z');
  assert.deepEqual([store.findVisit('becker').readyAt, store.findVisit('becker').sentAt], ['2026-12-12T10:00:00Z', '2026-12-12T11:00:00Z']);
  store.backToReview('becker');
  assert.deepEqual([store.findVisit('becker').readyAt, store.findVisit('becker').sentAt], [null, null]);
  // A sample is hidden in this tab only, and comes back with its changes.
  store.setReady('fischer', 'x');
  store.removeVisit('fischer');
  assert.equal(store.findVisit('fischer'), undefined);
  assert.ok(store.isDeleted('fischer'));
  assert.equal(store.allVisits().length, visits.length - 1);
  store.restoreVisit('fischer');
  assert.equal(store.findVisit('fischer').readyAt, 'x');
  assert.ok(!store.isDeleted('fischer'));
  // A visit created in this tab (or through the API) is dropped with its changes.
  store.addVisit({ ...visits[0], id: 'brandl-abc', apiId: 'brandl-abc' });
  store.setReady('brandl-abc', 'y');
  store.removeVisit('brandl-abc');
  assert.equal(store.findVisit('brandl-abc'), undefined);
  assert.ok(store.isDeleted('brandl-abc') && !store.isSample('brandl-abc') && store.isSample('becker'));
  assert.equal(store.allVisits().length, visits.length);
  store.resetChanges();
});

console.log(`\n${passed} checks passed`);
