// The pure parts of the WhatsApp and mail icons: counts, newest-first lists, short lines, what is forwarded.
import test from 'node:test';
import assert from 'node:assert/strict';
import { SHORT_MAX, channelCounts, channelMessages, forwardable, noteStateText, shortMessage, truncate } from './channel-inbox.js';

const items = [
  { id: 'a', channel: 'whatsapp', type: 'text', status: 'ready', text: 'The meter cabinet is in the basement.', created_at: '2026-12-12T10:00:00Z' },
  { id: 'b', channel: 'email', type: 'text', status: 'processing', text: 'Roof is 30 degrees', created_at: '2026-12-12T11:00:00Z' },
  { id: 'c', channel: 'whatsapp', type: 'image', status: 'ready', summary: '', created_at: '2026-12-12T12:00:00Z',
    extracted_information: [{ label: 'Meter', value: 'Two-way' }, { label: 'Fuse', value: '35 A' }, { label: 'Rail', value: 'free' }, { label: 'Fourth', value: 'hidden' }] },
  { id: 'd', channel: 'website', type: 'text', status: 'ready', text: 'Website note', created_at: '2026-12-12T13:00:00Z' },
  { id: 'e', channel: 'whatsapp', type: 'voice', status: 'failed', transcript: 'x'.repeat(300), created_at: '2026-12-12T09:00:00Z' },
  { id: 'f', channel: 'email', type: 'text', status: 'ready', text: '   ', created_at: '2026-12-12T08:00:00Z' },
];

test('counts only WhatsApp and email submissions', () => {
  assert.deepEqual(channelCounts(items), { whatsapp: 3, email: 2 });
  assert.deepEqual(channelCounts([]), { whatsapp: 0, email: 0 });
});

test('lists one channel newest first', () => {
  assert.deepEqual(channelMessages(items, 'whatsapp').map(({ id }) => id), ['c', 'a', 'e']);
  assert.deepEqual(channelMessages(items, 'email').map(({ id }) => id), ['b', 'f']);
});

test('short lines: text, photo fallback, truncated transcript, status, three facts at most', () => {
  assert.equal(shortMessage(items[0]).text, 'The meter cabinet is in the basement.');
  assert.equal(shortMessage(items[0]).status, '');
  assert.equal(shortMessage(items[1]).status, 'Processing…');
  const photo = shortMessage(items[2]);
  assert.equal(photo.text, 'Photo received');
  assert.deepEqual(photo.facts, ['Meter: Two-way', 'Fuse: 35 A', 'Rail: free']);
  const voice = shortMessage(items[4]);
  assert.equal(voice.status, 'Failed');
  assert.equal(voice.text.length, SHORT_MAX);
  assert.ok(voice.text.endsWith('…'));
  assert.equal(shortMessage({ ...items[0], summary: 'Meter cabinet in basement' }).text, 'Meter cabinet in basement');
  assert.equal(truncate('  a \n b  '), 'a b');
});

test('forwards ready, non-empty WhatsApp and email texts once', () => {
  assert.deepEqual(forwardable(items), [{ channel: 'whatsapp', text: 'The meter cabinet is in the basement.', submissionId: 'a' }]);
  assert.deepEqual(forwardable(items, new Set(['a'])), []);
});

test('note states read in one short phrase', () => {
  assert.equal(noteStateText({ status: 'applied' }), 'Added to checklist');
  assert.equal(noteStateText({ status: 'not_analysed', reason: 'no checklist fact' }), 'Not analysed: no checklist fact');
  assert.equal(noteStateText({ status: 'queued' }), 'Analysing…');
  assert.equal(noteStateText({ status: 'something-new' }), 'Analysing…');
  assert.equal(noteStateText(undefined), '');
});
