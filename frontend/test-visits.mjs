// Checks the visit list in visits.js against Reonic's checklist template:
//   1. every field names a real checklist item, and every choice is one of its options,
//   2. each visit lands in the stage the board should show,
//   3. no visit has a signature filled in.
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

console.log(`\n${passed} checks passed`);
