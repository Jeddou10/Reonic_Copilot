import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createClient } from './api-client.js';
import { fieldsFromRun, flagsView } from './run-adapter.js';
import { assistantActions, assistantSummary, durationLabel, noteBadge, recordingExtension, recordingFormat, reviewKind, spendLabel,
  startCapture, startLocalPreview } from './site-assistant.js';

test('uses supported browser containers and stops every capture track on discard', () => {
  class Recorder {
    static isTypeSupported = (type) => type === 'audio/mp4';
    constructor(_stream, { mimeType }) { this.mimeType = mimeType; }
    start() { this.state = 'recording'; }
    stop() {
      this.state = 'inactive';
      this.ondataavailable({ data: new Blob(['example'], { type: this.mimeType }) });
      this.onstop();
    }
  }
  assert.equal(recordingFormat(Recorder), 'audio/mp4');
  assert.equal(recordingExtension('audio/webm;codecs=opus'), 'webm');
  assert.equal(recordingExtension('video/webm'), undefined);
  let stopped = 0;
  const stream = { getTracks: () => [{ stop: () => stopped++ }] };
  const output = [];
  startCapture(stream, Recorder, { ready: (file) => output.push(file), error: assert.fail })(true);
  assert.equal(output.length, 0);
  assert.ok(stopped > 0);
  startCapture(stream, Recorder, { ready: (file) => output.push(file), error: assert.fail })();
  assert.equal(output[0].name, 'site-note.m4a');
  assert.equal(output[0].type, 'audio/mp4');
});

test('records progress for the specific note and sends no maxUsd by default', async () => {
  const sent = [];
  const states = ['queued', 'transcribing', 'analysing', 'applied'];
  const client = createClient({ wait: async () => {}, fetchFn: async (path, init) => {
    sent.push([path, init]);
    return new Response(JSON.stringify({ noteId: 'n1', visitId: 'house', status: states.shift() }), { status: 200 });
  } });
  const note = await client.addVoiceNote('house', new File(['audio'], 'clip.webm'));
  const observed = [];
  await client.waitForVoiceNote('house', note, (one) => observed.push(one.status));
  assert.deepEqual(observed, ['queued', 'transcribing', 'analysing', 'applied']);
  assert.equal(sent[0][1].body.has('maxUsd'), false);
  assert.equal(sent[0][1].body.get('audio').name, 'clip.webm');
  assert.ok(sent.slice(1).every(([path]) => path === '/api/visits/house/voice-notes/n1'));
});

test('live preview only uses on-device speech with the existing capture track', () => {
  let recognizer;
  const track = {};
  class LocalSpeech {
    static available = async () => 'available';
    processLocally = false;
    constructor() { recognizer = this; }
    start(input) { assert.equal(input, track); assert.equal(this.processLocally, true); }
    abort() { this.stopped = true; }
  }
  class RemoteOnly {
    static available = async () => 'available';
    start() { assert.fail('Remote speech must not start'); }
  }
  const preview = [];
  const options = { track, language: 'de-DE', text: (text) => preview.push(text), unavailable: assert.fail };
  assert.equal(startLocalPreview(RemoteOnly, options), null);
  const stop = startLocalPreview(LocalSpeech, options);
  assert.equal(recognizer.interimResults, true);
  assert.equal(recognizer.lang, 'de-DE');
  recognizer.onresult({ results: [[{ transcript: 'Sechs' }], [{ transcript: 'Zentimeter' }]] });
  assert.deepEqual(preview, ['Sechs Zentimeter']);
  stop();
  assert.equal(recognizer.stopped, true);
  assert.equal(recognizer.onresult, null);
});

test('only the explicit analyse action sends positive spend; transcripts use the selected note', async () => {
  const requests = [];
  const client = createClient({ fetchFn: async (path, init) => {
    requests.push([path, init]);
    return new Response('{}');
  } });
  await client.addVoiceNote('house', new File(['audio'], 'clip.webm'), .1);
  await client.retryVoiceNote('house', 'note-a', .1);
  await client.voiceNoteTranscript('house', 'note-b');
  assert.equal(requests[0][1].body.get('maxUsd'), '0.1');
  assert.deepEqual(JSON.parse(requests[1][1].body), { maxUsd: .1 });
  assert.equal(requests[2][0], '/api/visits/house/voice-notes/note-b/transcript');
});

test('prioritizes and deduplicates actions in scope without marking anything resolved', () => {
  const entry = (id, component, kind, status) => ({ item: { id, required: true }, field: { status }, kind, component });
  const entries = [entry('area-pitch', 'roof', 'value', 'Conflicting'), entry('other', 'other', 'photo', 'Missing'),
    entry('hidden', 'roof', 'value', 'Not applicable')];
  const answer = { audience: 'consultant', itemIds: ['area-pitch'], question: 'Confirm the pitch' };
  const filled = { flags: [{ id: 'urgent', text: 'Check fuse', level: 'high', itemIds: [] },
    { id: 'hidden', level: 'high', itemIds: ['hidden'] }], followUps: [answer, answer,
    { audience: 'planner', itemIds: ['other'], question: 'Photo needed' }] };
  const actions = assistantActions(filled, entries, 'roof');
  assert.deepEqual(actions.map((item) => item.text), ['Check fuse', 'Confirm the pitch', 'Photo needed']);
  assert.equal(actions[2].photo, true);
  assert.equal(assistantActions(filled, entries, 'roof', new Set([actions[1].key])).length, 2);
  assert.equal(filled.followUps.length, 3);
});

test('meeting and two voice notes citing segment 0 stay separate on answers, both conflict sides, and flags', () => {
  const item = { id: 'roofpitch-1', type: 'Freetext', title: 'Pitch' };
  const template = { blocks: [{ name: 'A', segments: [{ items: [item] }] }] };
  const meeting = { type: 'transcript', segments: [0], quote: 'first' };
  const voice = (file, quote) => ({ type: 'voice_note', file, segments: [0], time: 0, quote });
  const a = voice('a.m4a', 'forty');
  const b = voice('b.webm', 'thirty');
  const filled = { items: { pitch: { itemId: item.id, status: 'conflict', type: item.type, value: { text: '40' },
    evidence: [meeting, a], alternatives: [{ value: '30', evidence: [b] }] } },
  flags: [{ id: '1', evidence: [meeting, a, b], itemIds: [item.id] }] };
  const field = fieldsFromRun(filled, template)[item.id.slice(0, 8)];
  assert.deepEqual(field.excerpts, [0]);
  assert.equal(field.voiceNotes[0].file, 'a.m4a');
  assert.equal(field.options[1].voiceNotes[0].file, 'b.webm');
  const flag = flagsView(filled, template).levels[0].flags[0];
  assert.deepEqual(flag.segments, [0]);
  assert.deepEqual(flag.voiceNotes.map((one) => one.file), ['a.m4a', 'b.webm']);
});

test('panel wording: spend opt-in, durations, header chip and saved-note chips', () => {
  assert.equal(spendLabel(0.1), 'Allow up to $0.10 for this note');
  assert.equal(spendLabel(5.25), 'Allow up to $5.25 for this note');
  assert.equal(durationLabel(6.4), '6 s');
  assert.equal(durationLabel(75), '1:15 min');
  assert.equal(durationLabel(undefined), '0 s');
  assert.equal(assistantSummary(3, 1), '3 to review · 1 note');
  assert.equal(assistantSummary(0, 2), 'Nothing to review · 2 notes');
  assert.equal(assistantSummary(1, 0), '1 to review');
  assert.deepEqual(noteBadge('not_analysed'), { text: 'Not analysed', tone: 'warning', icon: 'alert' });
  assert.equal(noteBadge('applied').tone, 'done');
  assert.equal(noteBadge('transcribing').text, 'Transcribing…');
  assert.equal(noteBadge('odd_state').text, 'odd state');
});

test('review rows get an icon by kind and the open controls get field labels', () => {
  assert.deepEqual(reviewKind({ flag: { level: 'high', category: 'safety' } }),
    { kind: 'risk', tone: 'high', icon: 'alert', label: 'High priority · Safety' });
  assert.equal(reviewKind({ flag: { level: 'medium', category: 'missing_photo' } }).icon, 'camera');
  assert.equal(reviewKind({ flag: { level: 'odd' } }).label, 'Flag');
  assert.deepEqual(reviewKind({ audience: 'consultant', photo: false }), { kind: 'question', tone: 'info', icon: 'help', label: 'Ask the consultant' });
  assert.equal(reviewKind({ audience: 'consultant', photo: true }).icon, 'camera');
  const entries = [{ item: { id: 'a', required: true }, field: { status: 'Missing' }, kind: 'photo', component: 'roof', label: 'Roof photo', short: 'Roof' },
    { item: { id: 'b', required: true }, field: { status: 'Missing' }, kind: 'answer', component: 'roof', label: 'Pitch' }];
  const [row] = assistantActions({ flags: [{ id: 'f', text: 'Check', level: 'high', itemIds: ['a', 'b'] }] }, entries, 'roof');
  assert.deepEqual(row.labels, ['Roof', 'Pitch']);
  assert.equal(row.photo, true);
});
