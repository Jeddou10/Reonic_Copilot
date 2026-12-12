// How an update from the pipeline changes the field states the page shows.
// The update format is described in UPDATES.md. This module has no DOM code, so the
// simulator and the tests can use it too.

export const UPDATE_TYPES = ['reset', 'update', 'complete'];
const STATUSES = ['Filled', 'Missing', 'Needs review', 'Conflicting', 'Not applicable'];

const id8 = (item) => String(item ?? '').slice(0, 8);

function photoOf(photo) {
  if (!photo) return undefined;
  if (typeof photo === 'string') return { src: photo, alt: 'Site visit photo' };
  return { src: String(photo.src), alt: String(photo.alt ?? 'Site visit photo') };
}

// One field patch from an update, as the page stores it.
export function fieldState(patch) {
  const state = {};
  if (patch.value !== undefined && patch.value !== null && patch.value !== '') state.value = patch.value;
  if (patch.note) state.note = String(patch.note);
  const image = photoOf(patch.photo);
  if (image) state.image = image;
  if (Array.isArray(patch.excerpts) && patch.excerpts.length) state.excerpts = patch.excerpts.map(Number);
  if (Array.isArray(patch.voiceNotes) && patch.voiceNotes.length) state.voiceNotes = patch.voiceNotes;
  if (patch.status && patch.status !== 'Filled') state.status = patch.status;
  // The values a conflict could be settled with, each with its own evidence.
  if (Array.isArray(patch.options) && patch.options.length) {
    state.options = patch.options.map((option) => ({
      value: option.value,
      ...(Array.isArray(option.excerpts) ? { excerpts: option.excerpts.map(Number) } : {}),
      ...(Array.isArray(option.voiceNotes) && option.voiceNotes.length ? { voiceNotes: option.voiceNotes } : {}),
    }));
  }
  // 0 to 1, when the pipeline sends one; otherwise the page judges by the evidence.
  if (typeof patch.confidence === 'number') state.confidence = Math.min(1, Math.max(0, patch.confidence));
  if (patch.by === 'installer') state.by = 'installer';
  return state;
}

// Check an update before it reaches the page. Returns a list of problems (empty when fine).
// `items` maps every checklist item id (8 characters) to its number of photo slots, or 0.
export function checkUpdate(update, items) {
  const problems = [];
  if (!update || typeof update !== 'object') return ['The update is not an object.'];
  if (!UPDATE_TYPES.includes(update.type)) problems.push(`Unknown type "${update.type}". Use ${UPDATE_TYPES.join(', ')}.`);
  if (update.fields !== undefined && !Array.isArray(update.fields)) problems.push('"fields" must be a list.');
  (update.fields ?? []).forEach((patch, index) => {
    const where = `fields[${index}]`;
    if (!items.has(id8(patch?.item))) problems.push(`${where}: unknown checklist item "${patch?.item}".`);
    else {
      const slots = items.get(id8(patch.item));
      if (slots > 1 && !(Number.isInteger(patch.slot) && patch.slot >= 0 && patch.slot < slots)) {
        problems.push(`${where}: item ${id8(patch.item)} has ${slots} photo slots, so "slot" must be 0 to ${slots - 1}.`);
      }
    }
    if (patch?.status && !STATUSES.includes(patch.status)) problems.push(`${where}: unknown status "${patch.status}".`);
  });
  return problems;
}

// Apply an update to `fields` (keyed like recordedFields) and return the keys of the
// checklist rows that changed: the item id, or "id-slot" for one photo of several.
export function applyUpdate(fields, update, items) {
  const changed = new Set();
  if (update.type === 'reset') {
    for (const key of Object.keys(fields)) delete fields[key];
    return changed;
  }
  for (const patch of update.fields ?? []) {
    const item = id8(patch.item);
    const slots = items.get(item) ?? 0;
    const state = fieldState(patch);
    if (slots) {
      const slot = slots > 1 ? patch.slot : 0;
      const current = fields[item]?.slots ?? [];
      const next = Array.from({ length: slots }, (_, i) => current[i]);
      next[slot] = state;
      fields[item] = { slots: next };
      changed.add(slots > 1 ? `${item}-${slot}` : item);
    } else {
      fields[item] = state;
      changed.add(item);
    }
  }
  return changed;
}

// The patches that rebuild one recorded field (in the recordedFields format).
export function patchesFor(item, recorded) {
  const toPatch = (state, slot) => ({
    item,
    ...(slot === undefined ? {} : { slot }),
    ...(state.status ? { status: state.status } : {}),
    ...(state.value !== undefined && state.value !== null ? { value: state.value } : {}),
    ...(state.note ? { note: state.note } : {}),
    ...(state.image ? { photo: state.image } : {}),
    ...(state.excerpts?.length ? { excerpts: state.excerpts } : {}),
    ...(state.options?.length ? { options: state.options } : {}),
  });
  if (recorded.slots) return recorded.slots.map((state, slot) => toPatch(state ?? {}, recorded.slots.length > 1 ? slot : undefined));
  return [toPatch(recorded)];
}
