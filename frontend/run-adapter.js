// FilledChecklist (the pipeline's output, contracts/filled_checklist.schema.json) → the page's
// updates (UPDATES.md). No DOM code: load-run.mjs and the tests use it.
//
// Mapping:
//   status    filled → (none), missing → Missing, conflict → Conflicting,
//             needs_human → Needs review, not_applicable → Not applicable
//   value     {partIds, labels} → the label (Radio) or labels (Checkbox); {text} → the text;
//             {slots: {partId: [files]}} → one field per photo part, with the first photo
//   evidence  transcript segments → excerpts; the first photo file → photo
//   conflict  value + alternatives → options, each with its own excerpts
//   flags, followUps → added to the note of the items they name (and flagsView for the flags panel)
//   evidence of type user (an installer edit through the API) → by: 'installer'
// Signature items are never sent: the page keeps them for the consultant.
//
// Options (all optional): merge adds to what the page shows (no reset, no "complete", empty photo
// parts left alone), stage and from name the source in the messages, photoSrc(file) gives the
// address of a photo that is not in data/raw/images (for example one uploaded in the browser).

import { itemSlots } from './checklist-model.js';
import { applyUpdate } from './visit-updates.js';

export const STATUS_MAP = {
  filled: null,
  missing: 'Missing',
  conflict: 'Conflicting',
  needs_human: 'Needs review',
  not_applicable: 'Not applicable',
};

const basename = (file) => String(file).split(/[\\/]/).pop();
export const photoUrl = (file) => `/photos/${encodeURIComponent(basename(file))}`;

// Segment numbers from transcript evidence. Voice-note segments point into the voice note's own
// speech-to-text, not the meeting transcript the page shows, so they are left out.
function excerptsOf(evidence = []) {
  const segments = evidence.filter((entry) => entry.type === 'transcript').flatMap((entry) => entry.segments ?? []);
  return [...new Set(segments)].sort((a, b) => a - b);
}

export function voiceNotesOf(evidence = []) {
  return [...new Map(evidence.filter((e) => e.type === 'voice_note' && e.file && e.quote)
    .map(({ file, segments, time, quote }) => [JSON.stringify([file, segments, quote]), { file, segments, time, quote }])).values()];
}

function templateItems(template) {
  const items = new Map();
  for (const block of template.blocks) {
    for (const segment of block.segments) {
      for (const item of segment.items) items.set(item.id, { item, block: block.name });
    }
  }
  return items;
}

// A value as the page shows it: a part label, a list of labels, or text.
function plainValue(value, item) {
  if (value === null || value === undefined) return undefined;
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return item.type === 'Checkbox' ? value.map(String) : value.map(String).join(', ');
  if ('text' in value) return value.text;
  if ('partIds' in value) {
    const labels = value.labels?.length
      ? value.labels
      : value.partIds.map((id) => item.parts?.find((part) => part.id === id)?.text).filter(Boolean);
    if (!labels.length) return undefined;
    return item.type === 'Checkbox' ? labels : labels[0];
  }
  return undefined;
}

function joinNotes(...notes) {
  return notes.filter(Boolean).map((note) => String(note).trim()).filter(Boolean).join(' ') || undefined;
}

// The patches for one answered item: one, or one per photo part.
function patchesFor(answer, item, extraNote, { merge = false, photoSrc = photoUrl } = {}) {
  const status = STATUS_MAP[answer.status];
  const excerpts = excerptsOf(answer.evidence);
  const voiceNotes = voiceNotesOf(answer.evidence);
  const confidence = typeof answer.confidence === 'number' ? answer.confidence : undefined;
  const byInstaller = (answer.evidence ?? []).some((entry) => entry.type === 'user');
  const common = { ...(confidence === undefined ? {} : { confidence }), ...(byInstaller ? { by: 'installer' } : {}),
    ...(voiceNotes.length ? { voiceNotes } : {}) };

  if (item.type === 'Image') {
    const parts = item.parts ?? [];
    const slots = answer.value?.slots ?? {};
    return parts.flatMap((part, index) => {
      const files = slots[part.id] ?? [];
      const slot = parts.length > 1 ? { slot: index } : {};
      if (!files.length) {
        if (merge) return [];
        // An empty part of an answered item is only an issue when the checklist requires it.
        const partStatus = status ?? (part.required ? 'Missing' : null);
        if (!partStatus) return [];
        return [{ item: answer.itemId, ...slot, status: partStatus, note: joinNotes(answer.note, extraNote), ...common }];
      }
      const why = answer.evidence?.find((entry) => entry.type === 'photo' && basename(entry.file ?? '') === basename(files[0]))?.note;
      const more = files.length > 1 ? `${files.length - 1} more photo${files.length > 2 ? 's' : ''} in this slot.` : null;
      return [{
        item: answer.itemId,
        ...slot,
        ...(status ? { status } : {}),
        value: why || part.title || 'Photo',
        photo: { src: photoSrc(files[0]), alt: why || part.title || 'Site visit photo' },
        note: joinNotes(answer.note, more, extraNote),
        ...(excerpts.length ? { excerpts } : {}),
        ...common,
      }];
    });
  }

  const value = plainValue(answer.value, item);
  const photo = answer.evidence?.find((entry) => entry.type === 'photo' && entry.file);
  const patch = {
    item: answer.itemId,
    ...(status ? { status } : {}),
    ...(value === undefined ? {} : { value }),
    note: joinNotes(answer.note, extraNote),
    ...(photo ? { photo: { src: photoSrc(photo.file), alt: photo.note || 'Photo evidence' } } : {}),
    ...(excerpts.length ? { excerpts } : {}),
    ...common,
  };
  if (answer.status === 'conflict') {
    const options = [];
    if (value !== undefined) options.push({ value, excerpts, ...(voiceNotes.length ? { voiceNotes } : {}) });
    for (const alternative of answer.alternatives ?? []) {
      const alternativeValue = plainValue(alternative.partIds?.length ? { partIds: alternative.partIds, labels: [].concat(alternative.value ?? []) } : alternative.value, item);
      const notes = voiceNotesOf(alternative.evidence);
      if (alternativeValue !== undefined) options.push({ value: alternativeValue, excerpts: excerptsOf(alternative.evidence),
        ...(notes.length ? { voiceNotes: notes } : {}) });
    }
    // The photo and the transcript can name the same value: one button per value, with both sources' quotes.
    const unique = new Map();
    for (const option of options) {
      const key = JSON.stringify(option.value);
      const seen = unique.get(key);
      if (!seen) unique.set(key, { ...option });
      else {
        if (option.excerpts?.length) seen.excerpts = [...new Set([...(seen.excerpts ?? []), ...option.excerpts])];
        if (option.voiceNotes?.length) seen.voiceNotes = voiceNotesOf([...(seen.voiceNotes ?? []), ...option.voiceNotes]
          .map((note) => ({ ...note, type: 'voice_note' })));
      }
    }
    if (unique.size) patch.options = [...unique.values()];
  }
  if (!patch.note) delete patch.note;
  return [patch];
}

// The flags and follow-up questions that name an item, as one note.
function remarksByItem(filled) {
  const remarks = new Map();
  const add = (itemId, text) => remarks.set(itemId, [...(remarks.get(itemId) ?? []), text]);
  for (const flag of filled.flags ?? []) {
    const text = joinNotes(flag.text, flag.suggestedAction);
    for (const itemId of flag.itemIds ?? []) add(itemId, text);
  }
  for (const followUp of filled.followUps ?? []) {
    for (const itemId of followUp.itemIds ?? []) add(itemId, `Ask the ${followUp.audience}: ${followUp.question}`);
  }
  return remarks;
}

// The whole run as updates: reset, one update per checklist block, complete.
// Returns { updates, warnings, counts }.
export function updatesFromRun(filled, template, { merge = false, stage = 'Pipeline run', from = 'the copilot', photoSrc } = {}) {
  const source = (file) => (photoSrc && photoSrc(file)) || photoUrl(file);
  const items = templateItems(template);
  const remarks = remarksByItem(filled);
  const warnings = [];
  const byBlock = new Map();
  const counts = { filled: 0, toCheck: 0, skippedSignatures: 0 };

  for (const answer of Object.values(filled.items ?? {})) {
    const known = items.get(answer.itemId);
    if (!known) {
      warnings.push(`Item ${answer.itemId} is not in the checklist; left out.`);
      continue;
    }
    if (known.item.type === 'Signature' || answer.type === 'Signature') {
      counts.skippedSignatures += 1;
      continue;
    }
    if (!(answer.status in STATUS_MAP)) {
      warnings.push(`Item ${answer.itemId} has an unknown status "${answer.status}"; left out.`);
      continue;
    }
    if (answer.status === 'filled') counts.filled += 1;
    else if (answer.status !== 'not_applicable') counts.toCheck += 1;
    const extra = [...new Set(remarks.get(answer.itemId) ?? [])].join(' ');
    const patches = patchesFor(answer, known.item, extra, { merge, photoSrc: source });
    byBlock.set(known.block, [...(byBlock.get(known.block) ?? []), ...patches]);
  }

  const flags = filled.flags?.length ?? 0;
  const blocks = [...byBlock].map(([block, fields]) => ({
    type: 'update',
    stage,
    message: `${block}: ${fields.length} field${fields.length === 1 ? '' : 's'} from ${from}.`,
    fields,
  }));
  if (merge) return { updates: blocks, warnings, counts };
  const updates = [
    { type: 'reset', stage, message: `Loading the copilot's run for ${filled.visitId}.` },
    ...blocks,
    {
      type: 'complete',
      stage,
      message: `Copilot run ${filled.visitId}: ${counts.filled} answered, ${counts.toCheck} to check, ${flags} flag${flags === 1 ? '' : 's'}${filled.pipelineVersion ? ` (pipeline ${filled.pipelineVersion})` : ''}.`,
    },
  ];
  return { updates, warnings, counts };
}

// The installer's edits in a result from the API (a reload has no "Changes" in memory): each
// edited item as the copilot drafted it (the first entry of its history) and when it was edited.
export function installerEdits(filled) {
  const items = {};
  const edits = [];
  for (const [id, answer] of Object.entries(filled?.items ?? {})) {
    const user = (answer.evidence ?? []).find((entry) => entry.type === 'user');
    const first = answer.history?.[0];
    if (user && first) {
      // A replaced conflict keeps its other sides in history (copilot.refine), so the draft lists them again.
      items[id] = { ...answer, status: first.status, value: first.value ?? null, evidence: first.evidence ?? [], note: first.note ?? null, alternatives: first.alternatives ?? [], history: [] };
      edits.push({ itemId: id, at: user.at ?? null });
    } else items[id] = answer;
  }
  return { draft: { ...filled, items }, edits };
}

// The page's field states for a whole run, as a fresh object: what the page swaps in after an edit
// or an added photo, so the installer's history (kept outside the fields) survives. No reset.
export function fieldsFromRun(filled, template, options = {}) {
  const slots = itemSlots(template);
  const fields = {};
  for (const update of updatesFromRun(filled, template, { ...options, merge: false }).updates) applyUpdate(fields, update, slots);
  return fields;
}

// The row keys (item id, or "id-slot" for one photo of several) whose state differs.
export function changedKeys(before, after) {
  const changed = new Set();
  const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  for (const id of new Set([...Object.keys(before), ...Object.keys(after)])) {
    const a = before[id];
    const b = after[id];
    if (a?.slots || b?.slots) {
      const count = Math.max(a?.slots?.length ?? 0, b?.slots?.length ?? 0);
      for (let slot = 0; slot < count; slot += 1) {
        if (!same(a?.slots?.[slot], b?.slots?.[slot])) changed.add(count > 1 ? `${id}-${slot}` : id);
      }
    } else if (!same(a, b)) changed.add(id);
  }
  return changed;
}

const LEVELS = ['high', 'medium', 'low'];
const AUDIENCES = ['homeowner', 'consultant', 'planner'];

// The flags panel: flags by level (high first), each with the checklist items it names (ids the
// checklist does not know keep a null title), its photos and transcript lines; flags that name no
// item are kept. Follow-up questions grouped by who should answer them.
export function flagsView(filled, template) {
  const titles = new Map([...templateItems(template)].map(([id, { item }]) => [id, item.title ?? null]));
  const itemsOf = (ids = []) => [...new Set(ids)].map((itemId) => ({ itemId, id8: String(itemId).slice(0, 8), title: titles.get(itemId) ?? null }));
  const flags = (filled.flags ?? []).map((flag) => ({
    id: flag.id,
    level: LEVELS.includes(flag.level) ? flag.level : 'low',
    category: flag.category,
    text: flag.text,
    action: flag.suggestedAction ?? null,
    items: itemsOf(flag.itemIds),
    photos: [...new Set((flag.evidence ?? []).filter((entry) => entry.type === 'photo' && entry.file).map((entry) => basename(entry.file)))],
    segments: excerptsOf(flag.evidence),
    ...(voiceNotesOf(flag.evidence).length ? { voiceNotes: voiceNotesOf(flag.evidence) } : {}),
  }));
  const levels = LEVELS.map((level) => ({ level, flags: flags.filter((flag) => flag.level === level) })).filter((group) => group.flags.length);
  const asked = filled.followUps ?? [];
  const audiences = [...new Set([...AUDIENCES, ...asked.map((followUp) => followUp.audience)])];
  const followUps = audiences
    .map((audience) => ({
      audience,
      questions: asked.filter((followUp) => followUp.audience === audience).map((followUp) => ({ question: followUp.question, items: itemsOf(followUp.itemIds) })),
    }))
    .filter((group) => group.questions.length);
  return { levels, count: flags.length, followUps, followUpCount: asked.length };
}
