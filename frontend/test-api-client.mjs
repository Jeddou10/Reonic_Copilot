// Checks api-client.js and the API parts of run-adapter.js without a network (a fake fetch):
//   1. edits become the API's Edit body (full item id, option ids from the part texts, author Installer),
//   2. every API error shape becomes one readable sentence; 409 queued/running keeps polling,
//   3. photo URLs, fresh visit ids, and the requests the client sends (never maxUsd, the original File, DELETE),
//   4. installer evidence, the flags view (item-less flags too), and a result swapped in without a reset,
//   5. "New visit": the upload form carries the original files, ids and records match the API.
//   6. "Add to this visit": POST /inputs (original files, author, never maxUsd), what a visit has, an empty
//      visit created without a run, the photo check and its badges, names for captured files.
// Run: node test-api-client.mjs

import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import {
  AUTHOR, ApiError, apiVisitRecord, checkJsonFile, createClient, editBody, freshApiId, keepPolling, newVisitProblems, photoSrcFor,
  problemList, problemText, refineSummaryText, slotFilesBody, slotTarget, slugId, visitForm,
  addedText, cameraToast, checkUnavailable, hasFiles, hasInputs, includeByDefault, inputsForm, inputsOf, inputsSummaryText, mergeInputs,
  nothingToAnalyse, photoCheckState, sendPhotosLabel,
} from './api-client.js';
import { audioExtension, captureName, clock, isAudioFile, pickAudioMime, stamp } from './upload-files.js';
import { changedKeys, conflictSides, dedupeItems, evidenceCounts, fieldsFromRun, flagsView, groupMissingPhotos, levelCounts, missingPhotoLabel, previewFollowUps, splitFlagText, stripRawKeys, updatesFromRun } from './run-adapter.js';
import { itemSlots } from './checklist-model.js';
import { applyUpdate } from './visit-updates.js';

const readJson = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const template = readJson('../data/raw/checklist/checklist.example.en.json');
const filled = readJson('./fixtures/filled_checklist.sample.json');
const items = new Map(template.blocks.flatMap((block) => block.segments).flatMap((segment) => segment.items).map((item) => [item.id.slice(0, 8), item]));
const byType = (type, test = () => true) => [...items.values()].find((item) => item.type === type && test(item));

let passed = 0;
const check = async (name, test) => {
  await test();
  passed += 1;
  console.log(`ok  ${name}`);
};

await check('edit bodies: option texts become option ids, free text stays text, always the installer', () => {
  const radio = byType('Radio');
  assert.deepEqual(editBody(radio, { value: radio.parts[1].text }), { body: { author: AUTHOR, value: { partIds: [radio.parts[1].id] } } });
  const box = byType('Checkbox', (item) => item.parts.length >= 2);
  assert.deepEqual(editBody(box, { value: [box.parts[0].text, box.parts[1].text] }).body,
    { author: 'Installer', value: { partIds: [box.parts[0].id, box.parts[1].id] } });
  const text = byType('Freetext');
  assert.deepEqual(editBody(box, { value: [] }), { body: null, reason: 'Pick at least one option.' });
  assert.deepEqual(editBody(text, { value: '80 cm wide, 190 cm high' }).body, { author: 'Installer', value: { text: '80 cm wide, 190 cm high' } });
  assert.deepEqual(editBody(radio, { status: 'Not applicable' }).body, { author: 'Installer', status: 'not_applicable' });
});

await check('edit bodies that are never sent: signatures, unknown options, one photo of several marked not needed', () => {
  const signature = byType('Signature');
  const sign = editBody(signature, { value: 'x' });
  assert.equal(sign.body, null);
  assert.match(sign.reason, /signed/i);
  const radio = byType('Radio');
  const unknown = editBody(radio, { value: 'Maybe' });
  assert.equal(unknown.body, null);
  assert.match(unknown.reason, /“Maybe” is not an option/);
  const multi = byType('Image', (item) => item.parts.length > 1);
  const local = editBody(multi, { status: 'Not applicable' });
  assert.equal(local.body, null);
  assert.equal(local.local, true);
  const single = byType('Image', (item) => item.parts.length === 1);
  assert.deepEqual(editBody(single, { status: 'Not applicable' }).body, { author: 'Installer', status: 'not_applicable' });
  // A photo goes through the photo upload, not PATCH.
  assert.equal(editBody(single, { photo: { src: 'blob:x' }, value: 'Added by the installer' }).body, null);
});

await check('slot target: full item id and the part id of the slot', () => {
  const multi = byType('Image', (item) => item.parts.length > 1);
  assert.deepEqual(slotTarget(multi, 1), { itemId: multi.id, partId: multi.parts[1].id });
  assert.deepEqual(slotTarget(multi, undefined), { itemId: multi.id, partId: multi.parts[0].id });
  assert.equal(multi.id.length, 36);
  const filledSlot = { items: { [multi.id]: { value: { slots: { [multi.parts[1].id]: ['old.jpeg'] } } } } };
  assert.deepEqual(slotFilesBody(multi, 1, ['IMG_2041.jpeg'], filledSlot),
    { author: 'Installer', value: { slots: { [multi.parts[1].id]: ['old.jpeg', 'IMG_2041.jpeg'] } } });
  assert.deepEqual(slotFilesBody(multi, 0, ['a.jpeg'], { items: {} }).value.slots, { [multi.parts[0].id]: ['a.jpeg'] });
});

await check('every error shape becomes one readable sentence', () => {
  const down = 'The copilot API is not running at http://127.0.0.1:8000 (start it in backend/ with “uv run uvicorn copilot.api:app --port 8000”).';
  assert.equal(problemText(502, { detail: down }), down);
  assert.equal(problemText(422, { detail: { problems: ['transcriptText is not JSON: paste the transcript JSON', 'nothing to analyse'], warnings: [] } }),
    'The copilot refused this: transcriptText is not JSON: paste the transcript JSON; nothing to analyse.');
  assert.equal(problemText(422, { detail: { rejected: [{ itemId: 'x', reason: "option ids not in this item: ['nope']" }], rejectedPhotos: [] } }),
    "The copilot did not accept the change: option ids not in this item: ['nope'].");
  assert.equal(problemText(409, { detail: { message: 'no result yet: run the visit first', status: 'created', error: null } }),
    'No result yet: run the visit first.');
  assert.equal(problemText(409, { detail: 'a run of visit v is in progress; edit when it is done' }),
    'A run of visit v is in progress; edit when it is done.');
  assert.equal(problemText(413, { detail: 'big.jpeg is larger than the limit of 25 MB per file (COPILOT_API_MAX_FILE_MB)' }),
    'Big.jpeg is larger than the limit of 25 MB per file (COPILOT_API_MAX_FILE_MB).');
  assert.equal(problemText(422, { detail: [{ loc: ['body', 'author'], msg: 'String should have at most 80 characters' }] }),
    'The copilot refused this: author: String should have at most 80 characters.');
  assert.equal(problemText(500, null), 'The copilot API answered with an error (500).');
  assert.equal(problemText(0, null), 'The copilot API could not be reached.');
});

await check('a result that is not there yet keeps polling only while queued or running', () => {
  assert.equal(keepPolling(409, { detail: { message: 'no result yet', status: 'queued' } }), true);
  assert.equal(keepPolling(409, { detail: { message: 'no result yet', status: 'running' } }), true);
  assert.equal(keepPolling(409, { detail: { message: 'no result yet', status: 'failed', error: 'boom' } }), false);
  assert.equal(keepPolling(409, { detail: { message: 'no result yet', status: 'created' } }), false);
  assert.equal(keepPolling(502, { detail: 'down' }), false);
});

await check('photo URLs and fresh visit ids', () => {
  assert.equal(photoSrcFor('hoffmann-m4x2')('a/b/IMG 1.jpeg'), '/api/visits/hoffmann-m4x2/photos/IMG%201.jpeg');
  assert.equal(photoSrcFor('v')('C:\\x\\y.jpeg'), '/api/visits/v/photos/y.jpeg');
  assert.match(freshApiId('hoffmann', 1765530000000), /^hoffmann-[a-z0-9]+$/);
  assert.notEqual(freshApiId('hoffmann', 1), freshApiId('hoffmann', 2));
});

await check('refine summary in words', () => {
  assert.equal(refineSummaryText({ summary: { changedItems: 1, flagsAdded: 0, flagsRemoved: 0, followUpsBefore: 3, followUpsAfter: 2 } }),
    '1 answer changed · follow-up questions 3 → 2.');
  assert.equal(refineSummaryText({ summary: { changedItems: 2, flagsAdded: 2, flagsRemoved: 1, followUpsBefore: 3, followUpsAfter: 3 } }),
    '2 answers changed · 2 flags added · 1 flag resolved.');
  assert.equal(refineSummaryText({ summary: { changedItems: 0, flagsAdded: 0, flagsRemoved: 0, followUpsBefore: 1, followUpsAfter: 1 } }), 'Nothing else changed.');
  assert.equal(refineSummaryText(undefined), '');
});

// A fake API: records each request and answers from a script.
function fakeApi(answers) {
  const calls = [];
  const fetchFn = async (url, init = {}) => {
    calls.push({ url, method: init.method ?? 'GET', body: init.body, headers: init.headers ?? {} });
    const next = answers.shift();
    if (next instanceof Error) throw next;
    const [status, body] = next ?? [500, null];
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  };
  return { calls, fetchFn };
}

await check('client: create from a test case, run with an empty body (never maxUsd), poll through queued after a restart', async () => {
  const api = fakeApi([
    [201, { visitId: 'hoffmann-abc', status: 'created' }],
    [202, { visitId: 'hoffmann-abc', status: 'queued' }],
    [409, { detail: { message: 'no result yet: run the visit first', status: 'queued' } }],
    [409, { detail: { message: 'no result yet: run the visit first', status: 'running' } }],
    [200, { visitId: 'hoffmann-abc', status: 'done', filled, costSafety: { complete: true, newSpendUsd: 0, message: 'Complete' } }],
  ]);
  const client = createClient({ fetchFn: api.fetchFn, wait: async () => {} });
  const created = await client.fromTestcase('c-001-hoffmann-heatpump', 'hoffmann-abc');
  assert.equal(created.visitId, 'hoffmann-abc');
  await client.run('hoffmann-abc');
  const seen = [];
  const result = await client.waitForResult('hoffmann-abc', { onStatus: (status) => seen.push(status) });
  assert.equal(result.filled.visitId, filled.visitId);
  assert.deepEqual(seen, ['queued', 'running']);
  assert.equal(api.calls[0].url, '/api/visits/from-testcase/c-001-hoffmann-heatpump?visitId=hoffmann-abc');
  assert.equal(api.calls[0].method, 'POST');
  assert.equal(api.calls[1].url, '/api/visits/hoffmann-abc/run');
  assert.equal(api.calls[1].body, '{}');
  assert.equal(api.calls[2].url, '/api/visits/hoffmann-abc/result');
  assert.ok(api.calls.every((call) => !String(call.body ?? '').includes('maxUsd')));
});

await check('client: a failed run or a 502 stops with the API sentence', async () => {
  const failed = fakeApi([[409, { detail: { message: 'no result yet: run the visit first', status: 'failed', error: 'ValueError: no photos' } }]]);
  await assert.rejects(createClient({ fetchFn: failed.fetchFn, wait: async () => {} }).waitForResult('v'),
    (error) => error instanceof ApiError && /The run failed: ValueError: no photos/.test(error.message));
  const down = fakeApi([[502, { detail: 'The copilot API is not running at http://127.0.0.1:8000.' }]]);
  await assert.rejects(createClient({ fetchFn: down.fetchFn }).patchItem('v', 'id', {}), /not running/);
  const offline = fakeApi([new TypeError('Failed to fetch')]);
  await assert.rejects(createClient({ fetchFn: offline.fetchFn }).health(), (error) => error.status === 0 && /could not be reached/.test(error.message));
});

await check('client: PATCH with the full item id; photo upload carries the original File and the slot', async () => {
  const api = fakeApi([[200, { filled }], [200, { filled, files: ['IMG_2041.jpeg'] }]]);
  const client = createClient({ fetchFn: api.fetchFn });
  const radio = byType('Radio');
  await client.patchItem('hoffmann-abc', radio.id, editBody(radio, { value: radio.parts[0].text }).body);
  assert.equal(api.calls[0].url, `/api/visits/hoffmann-abc/items/${radio.id}`);
  assert.equal(api.calls[0].method, 'PATCH');
  assert.deepEqual(JSON.parse(api.calls[0].body), { author: 'Installer', value: { partIds: [radio.parts[0].id] } });
  const original = new File([new Uint8Array([0xff, 0xd8, 0xff, 1, 2, 3])], 'IMG_2041.jpeg', { type: 'image/jpeg' });
  const slot = byType('Image', (item) => item.parts.length > 1);
  await client.addPhotos('hoffmann-abc', [original], slotTarget(slot, 1));
  const form = api.calls[1].body;
  assert.equal(api.calls[1].url, '/api/visits/hoffmann-abc/photos');
  assert.equal(api.calls[1].method, 'POST');
  assert.ok(form instanceof FormData);
  assert.equal(form.get('photos').size, original.size);
  assert.equal(form.get('photos').name, 'IMG_2041.jpeg');
  assert.deepEqual(new Uint8Array(await form.get('photos').arrayBuffer()), new Uint8Array(await original.arrayBuffer()));
  assert.equal(form.get('itemId'), slot.id);
  assert.equal(form.get('partId'), slot.parts[1].id);
  assert.equal(form.get('author'), 'Installer');
  assert.equal(form.get('maxUsd'), null);
});

await check('client: delete a visit (204 without a body), 409 while it runs, 404 when it is gone', async () => {
  const api = fakeApi([
    [204, undefined],
    [409, { detail: 'a run, an edit or a voice note of visit brandl-abc is in progress; delete it when that is done' }],
    [404, { detail: 'unknown visit gone-1' }],
  ]);
  api.fetchFn = ((inner) => async (url, init) => {
    const response = await inner(url, init);
    return response.status === 204 ? { ...response, json: async () => { throw new SyntaxError('no body'); } } : response;
  })(api.fetchFn);
  const client = createClient({ fetchFn: api.fetchFn });
  assert.equal(await client.deleteVisit('brandl-abc'), null);
  assert.deepEqual([api.calls[0].url, api.calls[0].method], ['/api/visits/brandl-abc', 'DELETE']);
  await assert.rejects(client.deleteVisit('brandl-abc'), (error) => error.status === 409 && /in progress/.test(error.message));
  await assert.rejects(client.deleteVisit('gone 1'), (error) => error.status === 404);
  assert.equal(api.calls[2].url, '/api/visits/gone%201');
});

await check('installer edits arrive as entered by the installer', () => {
  const edited = structuredClone(filled);
  const answer = Object.values(edited.items).find((entry) => entry.itemId.startsWith('6c27d96c'));
  answer.evidence = [{ type: 'user', author: 'Installer', at: '2026-12-12T14:55:16Z' }];
  const fields = fieldsFromRun(edited, template);
  assert.equal(fields['6c27d96c'].by, 'installer');
  assert.equal(fieldsFromRun(filled, template)['6c27d96c'].by, undefined);
});

await check('flags view: by level, linked to items and evidence, item-less flags and follow-ups kept', () => {
  const run = structuredClone(filled);
  run.flags.push(
    { id: 'photo-unusable-1', level: 'low', category: 'quality', text: 'Photo x.jpeg is unusable.', evidence: [{ type: 'photo', file: 'x.jpeg', note: 'blur' }], suggestedAction: 'Retake it.' },
    { id: 'rule-2', level: 'medium', category: 'conflict', text: 'Sources disagree.', itemIds: ['d9a11fbf-unknown', 'not-in-checklist'], evidence: [{ type: 'transcript', segments: [212, 211] }, { type: 'photo', file: 'dir/y.jpeg' }, { type: 'photo', file: 'y.jpeg' }] },
  );
  const view = flagsView(run, template);
  assert.deepEqual(view.levels.map((level) => [level.level, level.flags.map((flag) => flag.id)]),
    [['high', ['flag-1']], ['medium', ['rule-2']], ['low', ['photo-unusable-1']]]);
  assert.equal(view.count, 3);
  const high = view.levels[0].flags[0];
  assert.equal(high.action, 'Plan a meter cabinet replacement in the offer.');
  assert.deepEqual(high.items.map((item) => item.id8), ['9e18fc3f']);
  assert.ok(high.items[0].title.length > 0);
  assert.deepEqual(high.segments, [156]);
  const loose = view.levels[2].flags[0];
  assert.deepEqual(loose.items, []);
  assert.deepEqual(loose.photos, ['x.jpeg']);
  const conflict = view.levels[1].flags[0];
  assert.deepEqual(conflict.segments, [211, 212]);
  assert.deepEqual(conflict.photos, ['y.jpeg']);
  // Ids the checklist does not know are kept, with no title.
  assert.deepEqual(conflict.items.map((item) => item.title), [null, null]);
  assert.deepEqual(view.followUps, [{ audience: 'homeowner', questions: [{ question: 'Have you received another offer for this system?', items: [{ itemId: 'b9ff8b42-c19f-4c29-977e-0a5eaaf41984', id8: 'b9ff8b42', title: items.get('b9ff8b42').title }] }] }]);
  assert.deepEqual(flagsView({ items: {} }, template), { levels: [], count: 0, counts: { all: 0, high: 0, medium: 0, low: 0 }, followUps: [], followUpCount: 0 });
  assert.deepEqual(view.counts, { all: 3, high: 1, medium: 1, low: 1 });
  assert.equal(conflict.headline, 'Sources disagree');
  assert.deepEqual(view.levels[1].cards, [{ kind: 'flag', flag: conflict }]);
});

await check('compact flag rows and follow-ups: evidence counts, first questions before Show all', () => {
  assert.deepEqual(evidenceCounts({ photos: ['a.jpg', 'b.jpg'], segments: [3, 99], voiceNotes: [{}] }, (index) => index < 10), { photos: 2, quotes: 1, voiceNotes: 1 });
  assert.deepEqual(evidenceCounts({ photos: [], segments: [] }), { photos: 0, quotes: 0, voiceNotes: 0 });
  const q = (n) => Array.from({ length: n }, (_, i) => ({ question: `Q${i + 1}?`, items: [] }));
  const groups = [{ audience: 'consultant', questions: q(4) }, { audience: 'homeowner', questions: q(5) }, { audience: 'planner', questions: q(2) }];
  const preview = previewFollowUps(groups, 6);
  assert.deepEqual(preview.groups.map((group) => [group.audience, group.shown.length, group.questions.length]), [['consultant', 4, 4], ['homeowner', 2, 5]]);
  assert.equal(preview.hidden, 5);
  const all = previewFollowUps(groups, Infinity);
  assert.deepEqual(all.groups.map((group) => group.shown.length), [4, 5, 2]);
  assert.equal(all.hidden, 0);
  assert.deepEqual(previewFollowUps([], 6), { groups: [], hidden: 0 });
});

await check('flags panel display: headline and detail, conflict sides, raw keys, item dedupe, missing photos, counts', () => {
  assert.equal(stripRawKeys('Sources disagree on the heating type (heating.type): oil vs gas.'), 'Sources disagree on the heating type: oil vs gas.');
  assert.equal(stripRawKeys('Meter reading (meter.reading_1_8_0) missing (not confirmed).'), 'Meter reading missing (not confirmed).');
  assert.deepEqual(splitFlagText('Sources disagree on the heating type (heating.type): oil vs gas.'),
    { headline: 'Sources disagree on the heating type', detail: '', sides: ['oil', 'gas'] });
  assert.deepEqual(splitFlagText('Sources disagree on the tile type (roof.tile_type): corrugated_fibre_cement vs frankfurt_pan vs beaver_tail.').sides,
    ['corrugated fibre cement', 'frankfurt pan', 'beaver tail']);
  assert.deepEqual(splitFlagText('Meter cabinet replacement likely: din rail breakers, ferraris meter.'),
    { headline: 'Meter cabinet replacement likely', detail: 'Din rail breakers, ferraris meter.', sides: [] });
  // A colon inside parentheses does not split; a sentence end does.
  assert.deepEqual(splitFlagText('Possible asbestos roof (not confirmed: unclear). Do not drill.'),
    { headline: 'Possible asbestos roof (not confirmed: unclear)', detail: 'Do not drill.', sides: [] });
  assert.deepEqual(splitFlagText('Passage not measured (width and height).'), { headline: 'Passage not measured (width and height)', detail: '', sides: [] });
  assert.deepEqual(conflictSides('8 m estimated on a photo. Under 10 m vs 14 m'), []);
  // The main fuse disagreement is one sentence, not "the readings disagree (35" vs "50)".
  assert.deepEqual(splitFlagText('Main fuse rating unclear: the readings disagree (35 vs 50)'),
    { headline: 'Main fuse rating unclear', detail: 'The readings disagree (35 vs 50)', sides: [] });
  // Abbreviations and URLs do not end the headline.
  assert.equal(splitFlagText('Fuse 35 A vs. 50 A: check on site.').headline, 'Fuse 35 A vs. 50 A');
  assert.equal(splitFlagText('Check e.g. the chimney. Then the roof.').headline, 'Check e.g. the chimney');
  assert.equal(splitFlagText('Distance approx. 8 m: measure it.').headline, 'Distance approx. 8 m');
  assert.equal(splitFlagText('See https://x/a: the guide.').headline, 'See https://x/a');
  // Two different linkable items with the same title both stay.
  assert.deepEqual(dedupeItems([{ title: 'Meter number', linked: true, key: 'a' }, { title: 'Meter number', linked: true, key: 'b' }, { title: 'Meter number', linked: false }]).map((entry) => entry.key),
    ['a', 'b']);
  assert.deepEqual(dedupeItems([{ title: 'Photo of meter 1.8.0', linked: false, n: 1 }, { title: 'Tile type', linked: true }, { title: 'Photo of meter 1.8.0', linked: true, n: 2 }, { title: 'Tile type', linked: false }]),
    [{ title: 'Photo of meter 1.8.0', linked: true, n: 2 }, { title: 'Tile type', linked: true }]);
  assert.deepEqual(missingPhotoLabel('Required photo missing: Photos of the solar thermal system: Solar thermal system, outside view (double-checked with the strong model).'),
    { section: 'Photos of the solar thermal system', item: 'Solar thermal system, outside view', doubleChecked: true });
  const flags = [
    { id: 'a', level: 'medium', text: 'Required photo missing: A: one.' },
    { id: 'b', level: 'medium', text: 'Main fuse rating unknown.' },
    { id: 'c', level: 'medium', text: 'Required photo missing: B: two.' },
    { id: 'd', level: 'low', text: 'Passage not measured.' },
  ];
  const cards = groupMissingPhotos(flags.slice(0, 3));
  assert.deepEqual(cards.map((card) => card.kind), ['missing-photos', 'flag']);
  assert.deepEqual(cards[0].flags.map((flag) => [flag.id, flag.photo.item]), [['a', 'one'], ['c', 'two']]);
  assert.deepEqual(groupMissingPhotos(flags.slice(0, 2)).map((card) => card.kind), ['flag', 'flag']);
  assert.deepEqual(levelCounts(flags), { all: 4, high: 0, medium: 3, low: 1 });
});

await check('a refine result swaps in without a reset: only the edited keys change', () => {
  const slots = itemSlots(template);
  const before = {};
  for (const update of updatesFromRun(filled, template).updates) applyUpdate(before, update, slots);
  assert.deepEqual(fieldsFromRun(filled, template), before);
  const edited = structuredClone(filled);
  const missing = Object.values(edited.items).find((entry) => entry.itemId.startsWith('b9ff8b42'));
  const item = items.get('b9ff8b42');
  Object.assign(missing, {
    status: 'filled',
    value: item.type === 'Freetext' ? { text: 'No other offer' } : { partIds: [item.parts[0].id], labels: [item.parts[0].text] },
    evidence: [{ type: 'user', author: 'Installer', at: '2026-12-12T15:00:00Z' }],
  });
  const next = fieldsFromRun(edited, template);
  assert.deepEqual([...changedKeys(before, next)], ['b9ff8b42']);
  assert.equal(next.b9ff8b42.status, undefined);
  assert.equal(next.b9ff8b42.by, 'installer');
  // Photo slots are compared one by one.
  const roof = structuredClone(next);
  roof['1aa2942f'].slots[1] = { value: 'Photo', image: { src: '/api/visits/v/photos/new.jpeg', alt: 'x' } };
  assert.deepEqual([...changedKeys(next, roof)], ['1aa2942f-1']);
});

await check('new visit ids: the API slug rule, fresh per upload', () => {
  assert.equal(slugId('Müller-Lüdenscheidt residence!'), 'muller-ludenscheidt-residence');
  assert.equal(slugId('  Ößé  '), 'oe');
  assert.equal(slugId('!!!'), 'visit');
  assert.match(freshApiId(slugId('Becker'), 1765530000000), /^becker-[a-z0-9]+$/);
});

await check('new visit form: original files, meta as JSON, optional checklist and voice note, never maxUsd', async () => {
  const photo = new File([new Uint8Array([0xff, 0xd8, 0xff, 9, 8, 7, 6])], 'IMG_0001.jpeg', { type: 'image/jpeg' });
  const transcript = new File(['{"segments": []}'], 'transcript-3.json', { type: 'application/json' });
  const checklist = new File(['{"blocks": []}'], 'checklist.json', { type: 'application/json' });
  const voice = new File([new Uint8Array([1, 2, 3])], 'note.m4a', { type: 'audio/mp4' });
  const meta = { name: 'Müller residence', address: 'Hauptstraße 1, Dachau', systems: ['Heat pump'], installer: 'You', date: '2026-12-12' };
  const form = visitForm({ visitId: 'muller-abc', meta, photos: [photo], transcript, checklist, voiceNotes: [voice] });
  assert.equal(form.get('visitId'), 'muller-abc');
  assert.deepEqual(JSON.parse(form.get('meta')), meta);
  assert.equal(form.getAll('photos').length, 1);
  assert.deepEqual(new Uint8Array(await form.get('photos').arrayBuffer()), new Uint8Array(await photo.arrayBuffer()));
  assert.equal(form.get('photos').name, 'IMG_0001.jpeg');
  assert.equal(form.get('transcript').name, 'transcript-3.json');
  assert.equal(form.get('checklist').name, 'checklist.json');
  assert.equal(form.get('voiceNotes').name, 'note.m4a');
  assert.equal(form.get('maxUsd'), null);
  assert.equal(form.get('transcriptText'), null);
  const minimal = visitForm({ visitId: 'v', meta: {}, photos: [photo] });
  assert.equal(minimal.get('transcript'), null);
  assert.equal(minimal.get('checklist'), null);
  assert.equal(minimal.get('voiceNotes'), null);
});

await check('new visit checks before sending: only name and address are required, JSON files', async () => {
  assert.deepEqual(newVisitProblems({ name: '', address: '', photos: [], transcript: null, voiceNotes: [] }),
    ['Add the homeowner’s name.', 'Add the address.']);
  assert.deepEqual(newVisitProblems({ name: 'A', address: 'B', photos: [], transcript: null, voiceNotes: [] }), []);
  assert.equal(hasFiles({ photos: [], transcript: null, voiceNotes: [] }), false);
  assert.equal(hasFiles({ voiceNotes: [new File(['x'], 'n.m4a')] }), true);
  assert.equal(await checkJsonFile(new File(['{"segments": []}'], 't.json'), 'transcript'), null);
  assert.equal(await checkJsonFile(new File(['Installer: hello'], 'talk.txt'), 'transcript'),
    'talk.txt is not JSON: the transcript must be the JSON file from Reonic.');
  assert.equal(await checkJsonFile(null, 'checklist'), null);
});

await check('new visit: 422 problems and warnings become a list; the API summary becomes a board card', async () => {
  const body = { detail: { problems: ['transcript.json: no segments', 'nothing to analyse'], warnings: ['no checklist uploaded: the example checklist is used'] } };
  assert.deepEqual(problemList(422, body), { problems: ['Transcript.json: no segments.', 'Nothing to analyse.'], warnings: ['No checklist uploaded: the example checklist is used.'] });
  assert.deepEqual(problemList(413, { detail: 'big.jpeg is larger than the limit of 25 MB per file' }), { problems: ['Big.jpeg is larger than the limit of 25 MB per file.'], warnings: [] });
  const record = apiVisitRecord({
    visitId: 'muller-abc', status: 'done', source: 'upload', photos: ['IMG 1.jpeg', 'b.jpeg'], hasTranscript: true,
    meta: { name: 'Müller residence', address: 'Hauptstraße 1', systems: ['Heat pump'], installer: 'You', date: '2026-12-12', visitEnd: '2026-12-12T10:00:00Z' },
    createdAt: '2026-12-12T10:01:00Z', warnings: [],
  });
  assert.deepEqual(record, {
    id: 'muller-abc', apiId: 'muller-abc', name: 'Müller residence', address: 'Hauptstraße 1', date: '2026-12-12',
    visitEnd: '2026-12-12T10:00:00Z', installer: 'You', systems: ['Heat pump'],
    cover: { src: '/api/visits/muller-abc/photos/IMG%201.jpeg', alt: 'Müller residence' }, photos: [],
    transcriptText: '', warnings: [], source: 'upload', pipeline: 'running', fields: {},
  });
  const bare = apiVisitRecord({ visitId: 'v-1', status: 'created', source: 'upload', photos: [], meta: {}, createdAt: '2026-12-11T09:00:00Z' });
  assert.equal(bare.name, 'v-1');
  assert.equal(bare.date, '2026-12-11');
  assert.equal(bare.cover, null);
  assert.deepEqual(bare.systems, []);
  const api = fakeApi([[201, { visitId: 'muller-abc', status: 'created', warnings: [] }], [200, [{ visitId: 'muller-abc' }]]]);
  const client = createClient({ fetchFn: api.fetchFn });
  const form = visitForm({ visitId: 'muller-abc', meta: {}, photos: [new File(['x'], 'a.jpeg')] });
  await client.createVisit(form);
  assert.equal(api.calls[0].url, '/api/visits');
  assert.equal(api.calls[0].method, 'POST');
  assert.equal(api.calls[0].body, form);
  await client.list();
  assert.equal(api.calls[1].url, '/api/visits');
  assert.equal(api.calls[1].method, 'GET');
});

await check('add to this visit: POST /inputs carries the original files and the author, never maxUsd; 202 then the new result', async () => {
  const photo = new File([new Uint8Array([255, 216, 255, 1, 2, 3])], 'IMG_0001.jpeg', { type: 'image/jpeg' });
  const transcript = new File(['{"segments": []}'], 'transcript.json', { type: 'application/json' });
  const note = new File(['ogg'], 'voice-note-20261212-101500.webm', { type: 'audio/webm' });
  const form = inputsForm({ photos: [photo], transcript, voiceNotes: [note] });
  assert.equal(form.getAll('photos')[0].name, 'IMG_0001.jpeg');
  assert.equal(form.getAll('photos')[0].size, photo.size);
  assert.equal(form.get('transcript').name, 'transcript.json');
  assert.equal(form.getAll('voiceNotes')[0].name, note.name);
  assert.equal(form.get('author'), AUTHOR);
  assert.equal(form.get('maxUsd'), null);
  const photosOnly = inputsForm({ photos: [photo] });
  assert.equal(photosOnly.get('transcript'), null);
  assert.equal(photosOnly.get('voiceNotes'), null);
  const api = fakeApi([
    [202, { visitId: 'v-1', status: 'queued', added: { photos: ['IMG_0001.jpeg'], transcript: null, voiceNotes: [] }, warnings: ['IMG_0002.jpeg is a copy of a visit photo: skipped'] }],
    // The previous result is still answered while the new run is queued or running: keep polling.
    [200, { visitId: 'v-1', status: 'queued', filled, costSafety: { complete: true } }],
    [409, { detail: { message: 'no result yet', status: 'running' } }],
    [200, { visitId: 'v-1', status: 'done', filled, costSafety: { complete: true, message: 'Complete: 3 model calls, 2 from the cache, new spend $0.01.' } }],
  ]);
  const seen = [];
  const client = createClient({ fetchFn: api.fetchFn, wait: async () => {} });
  const answer = await client.addInputs('v-1', { photos: [photo] });
  assert.equal(api.calls[0].url, '/api/visits/v-1/inputs');
  assert.equal(api.calls[0].method, 'POST');
  assert.equal(api.calls[0].body.getAll('photos')[0].size, photo.size);
  assert.equal(api.calls[0].body.get('maxUsd'), null);
  assert.equal(answer.status, 'queued');
  const result = await client.waitForResult('v-1', { onStatus: (state) => seen.push(state) });
  assert.equal(result.status, 'done');
  assert.deepEqual(seen, ['queued', 'running']);
  assert.equal(addedText(answer.added), '1 photo');
  assert.equal(addedText({ photos: ['a', 'b'], transcript: 't.json', voiceNotes: ['n.webm'] }), '2 photos, the transcript and 1 voice note');
  assert.match(problemText(409, { detail: 'visit v-1 already has a transcript' }), /already has a transcript/);
});

await check('what a visit has: inputs from the summary (or the older fields), merged after a 202, as one line', () => {
  const inputs = inputsOf({ inputs: { photos: ['a.jpeg', 'b.jpeg'], transcript: 'transcript.json', voiceNotes: ['n.webm'] } });
  assert.deepEqual(inputs, { photos: ['a.jpeg', 'b.jpeg'], transcript: 'transcript.json', voiceNotes: ['n.webm'] });
  assert.equal(inputsSummaryText(inputs), '2 photos · transcript · 1 voice note');
  assert.deepEqual(inputsOf({ photos: ['x.jpeg'], hasTranscript: false, voiceNotes: [] }), { photos: ['x.jpeg'], transcript: null, voiceNotes: [] });
  assert.equal(inputsOf({ photos: [], hasTranscript: true }).transcript, 'transcript');
  const empty = inputsOf({ inputs: { photos: [], transcript: null, voiceNotes: [] } });
  assert.equal(hasInputs(empty), false);
  assert.equal(inputsSummaryText(empty), '');
  assert.deepEqual(mergeInputs(empty, { photos: ['c.jpeg'], transcript: 't.json' }), { photos: ['c.jpeg'], transcript: 't.json', voiceNotes: [] });
  assert.deepEqual(mergeInputs(inputs, { photos: ['a.jpeg', 'c.jpeg'] }).photos, ['a.jpeg', 'b.jpeg', 'c.jpeg']);
});

await check('an empty visit: created without a run; a run with nothing to analyse is a 422 the page shows as its empty state', async () => {
  const api = fakeApi([
    [201, { visitId: 'neu-1', status: 'created', source: 'upload', photos: [], meta: { name: 'Neu residence' }, inputs: { photos: [], transcript: null, voiceNotes: [] } }],
    [422, { detail: { problems: ['nothing to analyse yet: add photos, a transcript or a voice note'], warnings: [] } }],
  ]);
  const client = createClient({ fetchFn: api.fetchFn });
  const form = visitForm({ visitId: 'neu-1', meta: { name: 'Neu residence' } });
  assert.equal(form.get('photos'), null);
  const created = await client.createVisit(form);
  assert.equal(api.calls.length, 1);
  assert.equal(created.status, 'created');
  assert.equal(hasInputs(inputsOf(created)), false);
  const refused = await client.run('neu-1').catch((error) => error);
  assert.equal(nothingToAnalyse(refused), true);
  assert.equal(nothingToAnalyse(new ApiError(409, { detail: 'a run of visit neu-1 is already in progress' })), false);
  assert.equal(nothingToAnalyse(new ApiError(422, { detail: { problems: ['photo.txt is not a photo'] } })), false);
});

await check('photo check: POST /photos/check with the original file per mode; results become badges; a missing endpoint is no badge', async () => {
  const photo = new File([new Uint8Array([255, 216, 255, 9])], 'photo-20261212-101500.jpg', { type: 'image/jpeg' });
  const api = fakeApi([
    [200, { photos: [{ name: photo.name, usable: 'degraded', issues: ['blur'], problems: ['the photo is blurred'], tips: ['hold the phone still'], shows: null, checkedBy: 'code' }] }],
    [404, { detail: 'Not Found' }],
  ]);
  const client = createClient({ fetchFn: api.fetchFn });
  const answer = await client.checkPhotos('v-1', [photo], 'code');
  assert.equal(api.calls[0].url, '/api/visits/v-1/photos/check?mode=code');
  assert.equal(api.calls[0].method, 'POST');
  assert.equal(api.calls[0].body.getAll('photos')[0].size, photo.size);
  assert.equal(api.calls[0].body.get('maxUsd'), null);
  const missing = await client.checkPhotos('v-1', [photo], 'full').catch((error) => error);
  assert.equal(api.calls[1].url, '/api/visits/v-1/photos/check?mode=full');
  assert.equal(checkUnavailable(missing), true);
  assert.equal(checkUnavailable(new ApiError(0, null)), true);
  assert.equal(checkUnavailable(new ApiError(422, null)), false);

  const code = answer.photos[0];
  const warn = photoCheckState(code, null);
  assert.deepEqual([warn.tone, warn.label, warn.problems, warn.tips, warn.byModel], ['warn', 'Check this photo', ['The photo is blurred.'], ['Hold the phone still.'], false]);
  assert.equal(cameraToast(code), 'Blurry — hold still and retake');
  assert.equal(cameraToast({ usable: 'unusable', issues: ['too_dark'] }), 'Too dark — add light and retake');
  assert.equal(cameraToast({ usable: 'good', issues: [] }), '');
  const full = { name: photo.name, usable: 'good', issues: [], problems: [], tips: [], shows: 'Meter cabinet, open', checkedBy: 'model' };
  const good = photoCheckState(code, full);
  assert.deepEqual([good.tone, good.label, good.shows, good.byModel], ['good', 'Looks good', 'Meter cabinet, open', true]);
  const bad = photoCheckState(null, { usable: 'unusable', issues: ['subject_cut_off'], problems: ['the meter is cut off'], tips: [], shows: 'Meter cabinet', checkedBy: 'model' });
  assert.equal(bad.label, 'Not usable');
  assert.equal(includeByDefault(bad), false);
  assert.equal(includeByDefault(warn), true);
  assert.equal(includeByDefault(null), true);
  assert.equal(photoCheckState(null, null), null);
  assert.equal(photoCheckState({ usable: 'what' }), null);

  const entries = [{ include: true, state: good }, { include: true, state: warn }, { include: false, state: bad }, { include: true, state: null }, { include: true, state: warn, kept: true }];
  assert.equal(sendPhotosLabel(entries), 'Add 4 photos (1 needs a retake)');
  assert.equal(sendPhotosLabel([{ include: true, state: good }]), 'Add 1 photo');
  assert.equal(sendPhotosLabel([{ include: false, state: bad }]), 'Tick a photo to add');
});

await check('captured files: names a person can sort, a recording format the API takes', () => {
  const at = new Date(2026, 11, 12, 9, 5, 7);
  assert.equal(stamp(at), '20261212-090507');
  assert.equal(captureName('photo', 'jpg', at), 'photo-20261212-090507.jpg');
  assert.equal(captureName('photo', 'jpg', at, ['photo-20261212-090507.jpg', 'photo-20261212-090507-2.jpg']), 'photo-20261212-090507-3.jpg');
  assert.equal(captureName('voice-note', 'webm', at), 'voice-note-20261212-090507.webm');
  assert.equal(pickAudioMime((type) => type === 'audio/webm;codecs=opus'), 'audio/webm;codecs=opus');
  assert.equal(pickAudioMime((type) => type.startsWith('audio/ogg')), 'audio/ogg;codecs=opus');
  assert.equal(pickAudioMime(() => false), '');
  assert.equal(pickAudioMime(() => { throw new Error('no'); }), '');
  assert.equal(audioExtension('audio/webm;codecs=opus'), 'webm');
  assert.equal(audioExtension('audio/ogg;codecs=opus'), 'ogg');
  assert.equal(audioExtension('audio/mp4'), 'm4a');
  assert.equal(audioExtension(''), 'webm');
  assert.equal(isAudioFile(new File(['x'], 'memo.m4a')), true);
  assert.equal(isAudioFile(new File(['x'], 'a.webm', { type: 'audio/webm' })), true);
  assert.equal(isAudioFile(new File(['x'], 'notes.txt', { type: 'text/plain' })), false);
  assert.equal(clock(65.4), '1:05');
});

console.log(`\n${passed} checks passed`);
