// Checks run-adapter.js on fixtures/filled_checklist.sample.json (hand-written in the contract
// shape, validated against contracts/filled_checklist.schema.json):
//   1. every update passes the checks the page applies to incoming updates,
//   2. statuses, values, quotes, photos and conflict options arrive as the page expects,
//   3. signatures are never sent, and flags and follow-ups reach the items they name.
// Run: node test-run-adapter.mjs

import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { updatesFromRun, STATUS_MAP, installerEdits } from './run-adapter.js';
import { applyUpdate, checkUpdate } from './visit-updates.js';
import { buildModel, checklistStats, describeField, itemSlots } from './checklist-model.js';

const readJson = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const template = readJson('../data/raw/checklist/checklist.example.en.json');
const filled = readJson('./fixtures/filled_checklist.sample.json');
const slots = itemSlots(template);
const { updates, warnings, counts } = updatesFromRun(filled, template);

const fields = {};
for (const update of updates) applyUpdate(fields, update, slots);

let passed = 0;
const check = (name, test) => {
  test();
  passed += 1;
  console.log(`ok  ${name}`);
};

check('the run becomes reset, block updates, complete, and each passes the page checks', () => {
  assert.equal(updates[0].type, 'reset');
  assert.equal(updates.at(-1).type, 'complete');
  assert.ok(updates.slice(1, -1).every((update) => update.type === 'update' && update.fields.length));
  for (const update of updates) assert.deepEqual(checkUpdate(update, slots), [], JSON.stringify(update).slice(0, 200));
  assert.deepEqual(warnings, []);
  assert.deepEqual(counts, { filled: 4, toCheck: 3, skippedSignatures: 1 });
  assert.match(updates.at(-1).message, /4 answered, 3 to check, 1 flag/);
});

check('statuses map to the page statuses; full item ids are accepted', () => {
  assert.deepEqual(Object.keys(STATUS_MAP).sort(), ['conflict', 'filled', 'missing', 'needs_human', 'not_applicable']);
  assert.equal(fields['6c27d96c'].status, undefined);
  assert.equal(fields.d9a11fbf.status, 'Conflicting');
  assert.equal(fields.b4da743f.status, 'Needs review');
  assert.equal(fields.b9ff8b42.status, 'Missing');
  assert.ok(updates.slice(1, -1).flatMap((update) => update.fields).every((patch) => patch.item.length === 36));
});

check('values, quotes and confidence arrive as the page expects', () => {
  assert.equal(fields['6c27d96c'].value, '10-15 kWp');
  assert.deepEqual(fields['6c27d96c'].excerpts, [222, 225]);
  assert.equal(fields['6c27d96c'].confidence, 0.85);
  assert.equal(fields.faf31360.value, '28°');
  assert.equal(fields['9e18fc3f'].value, 'Yes');
});

check('a conflict keeps both sides as options, each with its own quotes, and its photo', () => {
  const tile = fields.d9a11fbf;
  assert.equal(tile.value, 'Frankfurt pan tile');
  assert.deepEqual(tile.options, [
    { value: 'Frankfurt pan tile', excerpts: [212] },
    { value: 'Beaver tail', excerpts: [211] },
  ]);
  assert.equal(tile.image.src, '/photos/Gemini_Generated_Image_ud0zlwud0zlwud0z.jpeg');
});

check('a conflict whose photo and transcript name the same value shows one button for it, with both quotes', () => {
  const twice = structuredClone(filled);
  const answer = twice.items['d9a11fbf-48f0-41ce-a06a-4ff3ad12a64b'];
  answer.alternatives.push({ source: 'photo', value: ['Frankfurt pan tile'], partIds: answer.value.partIds,
    evidence: [{ type: 'transcript', segments: [210], time: 1160, quote: 'Frankfurt pan, yes.' }] });
  const own = {};
  for (const update of updatesFromRun(twice, template).updates) applyUpdate(own, update, slots);
  assert.deepEqual(own.d9a11fbf.options, [
    { value: 'Frankfurt pan tile', excerpts: [212, 210] },
    { value: 'Beaver tail', excerpts: [211] },
  ]);
});

check('photo items fill their slot with the first photo; an empty required part is Missing', () => {
  const roof = fields['1aa2942f'].slots;
  assert.equal(roof[0].image.src, '/photos/Gemini_Generated_Image_g965f0g965f0g965.jpeg');
  assert.match(roof[0].value, /main roof/);
  assert.match(roof[0].note, /1 more photo in this slot/);
  // Both roof parts are required in the checklist, so the empty one needs a photo.
  assert.equal(roof[1].status, 'Missing');
});

check('signatures are never sent; flags and follow-ups reach their items', () => {
  assert.equal(fields.e0d8bd3b, undefined);
  assert.match(fields['9e18fc3f'].note, /Old meter cabinet with screw-in fuses/);
  assert.match(fields.b9ff8b42.note, /Ask the homeowner: Have you received another offer/);
});

check('the page model builds from the loaded run, with the open issues counted', () => {
  const unknown = [];
  const model = buildModel(template, fields, { warn: (message) => unknown.push(message) });
  assert.deepEqual(unknown, []);
  const stats = checklistStats(model);
  // System size, roof pitch, meter cabinet and the first roof photo; the tile is a conflict.
  assert.equal(stats.filled, 4);
  assert.ok(stats.issues.some((entry) => entry.id8 === 'd9a11fbf' && entry.field.status === 'Conflicting'));
});

check('a reload rebuilds the installer edits from the history: the draft is the first answer', () => {
  const [id, answer] = Object.entries(filled.items).find(([, a]) => a.status === 'filled');
  const edited = { ...answer, value: { text: 'set by hand' }, evidence: [{ type: 'user', author: 'Installer', at: '2026-12-12T16:00:00Z' }],
    history: [{ status: answer.status, value: answer.value, evidence: answer.evidence, note: answer.note ?? null }] };
  const { draft, edits } = installerEdits({ ...filled, items: { ...filled.items, [id]: edited } });
  assert.deepEqual(edits, [{ itemId: id, at: '2026-12-12T16:00:00Z' }]);
  assert.deepEqual(draft.items[id].value, answer.value);
  assert.deepEqual(draft.items[id].evidence, answer.evidence);
  assert.equal(installerEdits(filled).edits.length, 0);
});

check('after a reload the drafted conflict gets its sides back from history', () => {
  const [id, answer] = Object.entries(filled.items).find(([key]) => key.startsWith('d9a11fbf'));
  const edited = { ...answer, status: 'filled', alternatives: undefined, evidence: [{ type: 'user', author: 'Planner', at: '2026-12-12T16:00:00Z' }],
    history: [{ status: answer.status, value: answer.value, evidence: answer.evidence, note: answer.note ?? null, alternatives: answer.alternatives }] };
  const { draft } = installerEdits({ ...filled, items: { ...filled.items, [id]: edited } });
  const redrafted = {};
  for (const update of updatesFromRun(draft, template).updates) applyUpdate(redrafted, update, slots);
  assert.deepEqual(redrafted.d9a11fbf.options.map((option) => option.value), fields.d9a11fbf.options.map((option) => option.value));
  assert.equal(describeField(redrafted.d9a11fbf), describeField(fields.d9a11fbf));
});

check('a conflict reads as its sides in "Changes", never as just "Photo"', () => {
  const conflict = fields.d9a11fbf;
  assert.equal(describeField(conflict), 'Conflicting: Frankfurt pan tile');
  // No chosen value, a photo, and the same side twice (photo and talk), as on the Becker run.
  const open = { ...conflict, value: undefined, options: [{ value: 'Other' }, { value: 'Frankfurt pan tile' }, { value: 'Frankfurt pan tile' }, { value: 'Beaver tail' }] };
  assert.equal(describeField(open), 'Conflicting: Other vs Frankfurt pan tile vs Beaver tail');
  assert.equal(describeField({ status: 'Missing' }), 'Missing');
  assert.equal(describeField({ image: { src: 'x.jpg' } }), 'Photo');
});

console.log(`\n${passed} checks passed`);
