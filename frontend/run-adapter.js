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
//   flags, followUps → added to the note of the items they name
// Signature items are never sent: the page keeps them for the consultant.
//
// Options (all optional): merge adds to what the page shows (no reset, no "complete", empty photo
// parts left alone), stage and from name the source in the messages, photoSrc(file) gives the
// address of a photo that is not in data/raw/images (for example one uploaded in the browser).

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
  const confidence = typeof answer.confidence === 'number' ? answer.confidence : undefined;
  const common = { ...(confidence === undefined ? {} : { confidence }) };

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
    if (value !== undefined) options.push({ value, excerpts });
    for (const alternative of answer.alternatives ?? []) {
      const alternativeValue = plainValue(alternative.partIds?.length ? { partIds: alternative.partIds, labels: [].concat(alternative.value ?? []) } : alternative.value, item);
      if (alternativeValue !== undefined) options.push({ value: alternativeValue, excerpts: excerptsOf(alternative.evidence) });
    }
    if (options.length) patch.options = options;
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
