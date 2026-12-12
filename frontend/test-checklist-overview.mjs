import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildModel, checklistStats } from './checklist-model.js';
import { checklistOverview } from './checklist-overview.js';
import { recordedFields } from './visit-data.js';

const template = JSON.parse(readFileSync(new URL('../data/raw/checklist/checklist.example.en.json', import.meta.url), 'utf8'));
const model = buildModel(template, recordedFields, { warn: () => {} });
const overview = checklistOverview(model);
const stats = checklistStats(model);

// The totals are the page's own counts (header, checklist section).
assert.equal(overview.filled, stats.filled);
assert.equal(overview.total, stats.total);
assert.equal(overview.open, stats.issues.length);
assert.equal(overview.percent, Math.round((stats.filled / stats.total) * 100));

// One row per component with something to count, in the page's order, each clickable by its slug.
const shown = model.components.filter((c) => (c.isSignatures ? c.signatures.length : c.entries.some(({ field }) => field.status !== 'Not applicable')));
assert.deepEqual(overview.rows.map((row) => row.slug), shown.map((c) => c.slug));

// Rows add up to the totals: answered, open, conflicts and missing photos.
const sum = (key) => overview.rows.reduce((n, row) => n + row[key], 0);
assert.equal(sum('answered'), overview.filled);
assert.equal(sum('open'), overview.open);
assert.equal(sum('conflicts'), overview.conflicts);
assert.equal(sum('photos'), overview.missingPhotos);
for (const row of overview.rows.filter((one) => one.status !== 'sign')) {
  assert.equal(row.open, row.conflicts + row.missing + row.photos + row.review);
  assert.ok(row.answered + row.open <= row.size);
  assert.equal(row.status === 'open', row.open > 0);
  assert.match(row.label, new RegExp(`^${row.name}: ${row.answered} of ${row.size} answered`));
}
const signatures = overview.rows.find((row) => row.slug === 'signatures');
assert.equal(signatures.status, 'sign');
assert.match(signatures.label, /to sign by the consultant\.$/);

// Before the pipeline is done everything is waiting, nothing is open.
const drafting = checklistOverview(buildModel(template, {}, { finalized: false, warn: () => {} }));
assert.equal(drafting.filled, 0);
assert.equal(drafting.open, 0);
assert.ok(drafting.rows.filter((row) => row.status !== 'sign').every((row) => row.status === 'waiting'));

// A component that is fully answered is settled.
const settled = checklistOverview({ components: [{ slug: 'x', name: 'X', icon: 'doc', entries: [{ kind: 'answer', field: {} }] }],
  answers: [{ kind: 'answer', field: {} }], actionable: [] });
assert.equal(settled.rows[0].status, 'settled');
assert.equal(settled.rows[0].label, 'X: 1 of 1 answered, all settled.');
console.log('checklist overview: ok');
