// Checks the upload test path: fake-extract.js (a stand-in, not the copilot) → run-adapter.js
// with merge → the page's updates. Items are found by their checklist titles, not by id.
// Run: node test-fake-extract.mjs

import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { simulateExtraction, SIMULATED_VERSION } from './fake-extract.js';
import { updatesFromRun } from './run-adapter.js';
import { applyUpdate, checkUpdate } from './visit-updates.js';
import { buildModel, itemSlots } from './checklist-model.js';

const template = JSON.parse(readFileSync(new URL('../data/raw/checklist/checklist.example.en.json', import.meta.url), 'utf8'));
const slots = itemSlots(template);
const all = template.blocks.flatMap((block) => block.segments.flatMap((segment) => segment.items));
const byTitle = (title) => all.find((item) => item.title === title);
const key = (title) => byTitle(title).id.slice(0, 8);

const tile = byTitle('Tile type');
// The page already shows a tile type from the visit conversation, quoted at line 3.
const before = { [key('Tile type')]: { value: 'Beaver tail', excerpts: [3] } };
const startIndex = 10;
const { filled, segments, counts } = simulateExtraction({
  template,
  fields: before,
  visitId: 'test',
  startIndex,
  texts: [{ name: 'notes.txt', text: 'The customer wants 10-15 kWp. The roof pitch is about 35 degrees.\nThe roof has Frankfurt pan tile. Scaffolding cannot be put up on the north side.' }],
  photos: [{ file: 'upload-a-meter.jpg', name: 'meter cabinet.jpg' }, { file: 'upload-b-IMG_0042.jpg', name: 'IMG_0042.jpg' }],
  voices: [{ name: 'memo.m4a' }],
});
const { updates } = updatesFromRun(filled, template, { merge: true, stage: 'Simulated extraction', from: 'your files', photoSrc: (file) => `data:${file}` });
const fields = structuredClone(before);
for (const update of updates) applyUpdate(fields, update, slots);

let passed = 0;
const check = (name, test) => {
  test();
  passed += 1;
  console.log(`ok  ${name}`);
};

check('the result is labelled simulated, and every update passes the page checks without a reset', () => {
  assert.equal(filled.pipelineVersion, SIMULATED_VERSION);
  assert.ok(updates.length && updates.every((update) => update.type === 'update' && update.stage === 'Simulated extraction'));
  for (const update of updates) assert.deepEqual(checkUpdate(update, slots), []);
  assert.ok(Object.values(filled.items).every((answer) => /Simulated/.test(answer.note)));
});

check('note sentences become transcript lines, and answers quote their own line', () => {
  assert.equal(segments.length, 5); // 4 sentences + 1 made-up voice line
  assert.equal(segments[0].speaker, 'Note · notes.txt');
  assert.equal(fields[key('Desired system size in kWp')].value, '10-15 kWp');
  assert.deepEqual(fields[key('Desired system size in kWp')].excerpts, [startIndex]);
  assert.equal(fields[key('Roof pitch')].value, '35 degrees');
  assert.equal(fields[key('Can scaffolding be put up?')].value, 'No');
});

check('a note that contradicts the page becomes a conflict with both sides', () => {
  const field = fields[key('Tile type')];
  assert.equal(field.status, 'Conflicting');
  assert.deepEqual(field.options.map((option) => option.value), ['Frankfurt pan tile', 'Beaver tail']);
  assert.deepEqual(field.options[1].excerpts, [3]);
  assert.equal(counts.conflicts, 1);
  assert.ok(tile);
});

check('photos go to the slot their name matches, else the next empty required slot', () => {
  const meter = fields[key('Photos of the meter cabinet')];
  assert.equal(meter.slots[0].image.src, 'data:upload-a-meter.jpg');
  assert.match(meter.slots[0].note, /name matches/);
  const placed = Object.values(fields).filter((field) => field.slots?.some((slot) => slot?.image?.src === 'data:upload-b-IMG_0042.jpg'));
  assert.equal(placed.length, 1);
  assert.equal(counts.photosPlaced, 2);
});

check('a voice note gives one made-up answer marked Needs review; signatures are never touched', () => {
  const voiced = Object.values(fields).filter((field) => field.status === 'Needs review');
  assert.equal(voiced.length, 1);
  assert.match(voiced[0].note, /no speech-to-text/);
  for (const item of all.filter((candidate) => candidate.type === 'Signature')) assert.equal(fields[item.id.slice(0, 8)], undefined);
});

check('a sentence answers only the question whose title it matches best', () => {
  const { filled: one } = simulateExtraction({ template, texts: [{ name: 'n', text: 'The meter cabinet number is 4711.' }] });
  assert.deepEqual(Object.values(one.items).map((answer) => byTitle('Meter cabinet number').id === answer.itemId), [true]);
  assert.deepEqual(Object.values(one.items)[0].value, { text: '4711' });
});

check('the page model builds from the merged fields', () => {
  const unknown = [];
  buildModel(template, fields, { warn: (message) => unknown.push(message) });
  assert.deepEqual(unknown, []);
});

console.log(`\n${passed} checks passed`);
