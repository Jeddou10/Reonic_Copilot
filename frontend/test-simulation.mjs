// Checks the recorded pipeline run in simulation.js:
//   1. every update passes the same checks the page applies,
//   2. the steps before the installer's refine end at exactly the answers in visit-data.js,
//   3. the refine step changes only the field it names.
// Run: node test-simulation.mjs

import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { recordedFields } from './visit-data.js';
import { visitSimulation } from './simulation.js';
import { applyUpdate, checkUpdate, fieldState } from './visit-updates.js';

const template = JSON.parse(readFileSync(new URL('../data/raw/checklist/checklist.example.en.json', import.meta.url), 'utf8'));
const items = new Map();
for (const item of template.blocks.flatMap((block) => block.segments).flatMap((segment) => segment.items)) {
  if (item.type === 'Title' || item.type === 'Description') continue;
  items.set(item.id.slice(0, 8), item.type === 'Image' ? item.parts.length : 0);
}

// The page stores fields through fieldState, so compare the recorded data in that form.
const normalize = (state) => (state ? fieldState({ ...state, photo: state.image }) : undefined);
function normalized(fields) {
  return Object.fromEntries(Object.entries(fields).map(([key, value]) => [
    key, value.slots ? { slots: value.slots.map(normalize) } : normalize(value),
  ]));
}

let passed = 0;
const check = (name, test) => {
  test();
  passed += 1;
  console.log(`ok  ${name}`);
};

const refine = visitSimulation.findIndex((update) => update.stage === 'Refine');

check('every update passes the page checks', () => {
  visitSimulation.forEach((update, index) => assert.deepEqual(checkUpdate(update, items), [], `step ${index}`));
});

const fields = {};
check('the run before the refine ends at the recorded visit', () => {
  for (const update of visitSimulation.slice(0, refine)) applyUpdate(fields, update, items);
  assert.deepEqual(normalized(fields), normalized(recordedFields));
});

check('the refine step changes only the wall penetration photo', () => {
  const before = structuredClone(fields);
  const changed = applyUpdate(fields, visitSimulation[refine], items);
  assert.deepEqual([...changed], ['409f7ad8']);
  assert.equal(fields['409f7ad8'].slots[0].image.src, '/photos/Gemini_Generated_Image_ts3bdcts3bdcts3b.jpeg');
  delete before['409f7ad8'];
  delete fields['409f7ad8'];
  assert.deepEqual(fields, before);
});

check('an update naming an unknown item is refused', () => {
  assert.equal(checkUpdate({ type: 'update', fields: [{ item: 'ffffffff', value: 'x' }] }, items).length, 1);
  assert.equal(checkUpdate({ type: 'update', fields: [{ item: '1aa2942f', value: 'x' }] }, items).length, 1, 'two photo slots need a slot number');
  assert.equal(checkUpdate({ type: 'nonsense' }, items).length, 1);
});

console.log(`\n${passed} checks passed`);
