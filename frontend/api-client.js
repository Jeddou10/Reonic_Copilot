// The copilot API (backend/src/copilot/api) as the visit page uses it. No DOM code, so the tests
// run it with a fake fetch. server.mjs forwards /api/health and /api/visits* to the API, so every
// URL here is relative and works on the page's own origin.
//
// Cost rule: the page never sends maxUsd, so the server's COPILOT_API_MAX_USD applies to every run, edit
// and photo (unset = open, 0 = cached model answers only, else a cap; /api/health spendAllowedUsd says
// which: null = open). The API says what it could not analyse in costSafety.message.

export const AUTHOR = 'Installer';

const basename = (file) => String(file).split(/[\\/]/).pop();
const enc = encodeURIComponent;

// The address of a photo of an API visit, from the file name its evidence gives.
export const photoSrcFor = (apiId) => (file) => `/api/visits/${enc(apiId)}/photos/${enc(basename(file))}`;

// A new API visit id per run, so edits from a rehearsal are never replayed.
export const freshApiId = (pageId, now = Date.now()) => `${pageId}-${now.toString(36)}`;

// A visit id the way the API makes it safe (copilot.ingest.slug_visit_id): ASCII a-z, 0-9 and "-".
export function slugId(text) {
  const ascii = String(text).normalize('NFKD').replace(/[^\x00-\x7f]/g, '');
  return ascii.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'visit';
}

// "New visit" on the board: the multipart body of POST /api/visits. The photos, transcript,
// checklist and voice notes are the files as picked (originals: a re-encoded photo misses the cache).
export function visitForm({ visitId, meta = {}, photos = [], transcript = null, checklist = null, voiceNotes = [] }) {
  const form = new FormData();
  form.append('visitId', visitId);
  form.append('meta', JSON.stringify(meta));
  for (const photo of photos) form.append('photos', photo, photo.name);
  if (transcript) form.append('transcript', transcript, transcript.name);
  if (checklist) form.append('checklist', checklist, checklist.name);
  for (const note of voiceNotes) form.append('voiceNotes', note, note.name);
  return form;
}

// What the board checks before sending (the API checks everything again). Only the name and the
// address are needed: photos, the transcript and voice notes can be added later on the visit page.
export function newVisitProblems({ name, address }) {
  const problems = [];
  if (!String(name ?? '').trim()) problems.push('Add the homeowner’s name.');
  if (!String(address ?? '').trim()) problems.push('Add the address.');
  return problems;
}

// True when "New visit" has something for the copilot to analyse (then it runs at once).
export const hasFiles = ({ photos = [], transcript = null, voiceNotes = [] }) => Boolean(photos.length || transcript || voiceNotes.length);

// "Add to this visit": the multipart body of POST /api/visits/{id}/inputs. The original files as
// picked or captured (a re-encoded photo misses the model cache); never maxUsd.
export function inputsForm({ photos = [], transcript = null, voiceNotes = [], author = AUTHOR }) {
  const form = new FormData();
  for (const photo of photos) form.append('photos', photo, photo.name);
  if (transcript) form.append('transcript', transcript, transcript.name);
  for (const note of voiceNotes) form.append('voiceNotes', note, note.name);
  if (author) form.append('author', author);
  return form;
}

// What a visit already has, from its summary: `inputs` when the API sends it, else the older
// fields (photos, hasTranscript, voiceNotes).
export function inputsOf(summary) {
  const given = summary?.inputs;
  const names = (list) => (Array.isArray(list) ? list.map((entry) => basename(typeof entry === 'string' ? entry : entry?.name ?? entry?.audio ?? '')).filter(Boolean) : []);
  if (given && typeof given === 'object') {
    return { photos: names(given.photos), transcript: given.transcript ? basename(given.transcript) : null, voiceNotes: names(given.voiceNotes) };
  }
  return { photos: names(summary?.photos), transcript: summary?.hasTranscript ? 'transcript' : null, voiceNotes: names(summary?.voiceNotes) };
}

export const hasInputs = (inputs) => Boolean(inputs && (inputs.photos?.length || inputs.transcript || inputs.voiceNotes?.length));

// The inputs after a 202 from /inputs, before the summary is read again.
export function mergeInputs(inputs, added = {}) {
  const base = inputs ?? { photos: [], transcript: null, voiceNotes: [] };
  return {
    photos: [...new Set([...(base.photos ?? []), ...(added.photos ?? [])])],
    transcript: added.transcript ?? base.transcript ?? null,
    voiceNotes: [...new Set([...(base.voiceNotes ?? []), ...(added.voiceNotes ?? [])])],
  };
}

const counted = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// "12 photos · transcript · 1 voice note" (empty when there is nothing yet).
export function inputsSummaryText(inputs) {
  if (!inputs) return '';
  return [
    inputs.photos?.length ? counted(inputs.photos.length, 'photo') : '',
    inputs.transcript ? 'transcript' : '',
    inputs.voiceNotes?.length ? counted(inputs.voiceNotes.length, 'voice note') : '',
  ].filter(Boolean).join(' · ');
}

// "3 photos and the transcript" from a 202's `added` (or the files about to be sent).
export function addedText(added = {}) {
  const parts = [
    added.photos?.length ? counted(added.photos.length, 'photo') : '',
    added.transcript ? 'the transcript' : '',
    added.voiceNotes?.length ? counted(added.voiceNotes.length, 'voice note') : '',
  ].filter(Boolean);
  if (parts.length < 2) return parts[0] ?? 'nothing';
  return `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`;
}

// ---------- photo check right after a shot or a pick (POST /api/visits/{id}/photos/check) ----------

// The badge a photo gets from its check: the model's view (mode=full) wins over the code check
// (mode=code: blur, dark, glare). null while nothing has answered (no badge, never blocks sending).
export function photoCheckState(code = null, full = null) {
  const check = full ?? code;
  if (!check) return null;
  const tone = { good: 'good', degraded: 'warn', unusable: 'bad' }[check.usable];
  if (!tone) return null;
  return {
    tone,
    label: { good: 'Looks good', warn: 'Check this photo', bad: 'Not usable' }[tone],
    problems: (check.problems ?? []).map(sentence).filter(Boolean),
    tips: (check.tips ?? []).map(sentence).filter(Boolean),
    shows: String(check.shows ?? '').trim() || null,
    issues: check.issues ?? [],
    byModel: check.checkedBy === 'model' || Boolean(full),
  };
}

// A short line for the live camera view as soon as the code check flags the shot ("" when fine).
export function cameraToast(check) {
  if (!check || check.usable === 'good') return '';
  const ids = (check.issues ?? []).join(' ').toLowerCase();
  if (/blur/.test(ids)) return 'Blurry — hold still and retake';
  if (/dark/.test(ids)) return 'Too dark — add light and retake';
  if (/glare|bright|overexpos/.test(ids)) return 'Glare — change the angle and retake';
  const first = check.problems?.[0];
  return first ? `${sentence(first).replace(/\.$/, '')} — retake?` : '';
}

// Whether the photo starts ticked for sending: "Not usable" ones are unticked by default.
export const includeByDefault = (state) => state?.tone !== 'bad';

// "Add 5 photos (1 needs a retake)" for the photos that are ticked.
export function sendPhotosLabel(entries) {
  const ticked = entries.filter((entry) => entry.include !== false);
  if (!ticked.length) return entries.length ? 'Tick a photo to add' : 'Add photos';
  const flagged = ticked.filter((entry) => ['warn', 'bad'].includes(entry.state?.tone) && !entry.kept).length;
  return `Add ${counted(ticked.length, 'photo')}${flagged ? ` (${flagged} ${flagged === 1 ? 'needs' : 'need'} a retake)` : ''}`;
}

// A check that cannot run here (no endpoint yet, not implemented, API away): no badge, no error.
export const checkUnavailable = (error) => [0, 404, 405, 501, 502, 503].includes(error?.status);

// A run refused because the visit has no photo, transcript or voice note yet (422 from /run).
export function nothingToAnalyse(error) {
  const detail = error?.body?.detail;
  return error?.status === 422 && Boolean(detail?.problems?.some((problem) => /nothing to analyse/i.test(reasonOf(problem))));
}


// null when the file is JSON (or there is no file), else one sentence.
export async function checkJsonFile(file, what) {
  if (!file) return null;
  try {
    JSON.parse(await file.text());
    return null;
  } catch {
    return `${file.name} is not JSON: the ${what} must be the JSON file${what === 'transcript' ? ' from Reonic' : ''}.`;
  }
}

// A visit created through the API (or listed by it) as the board and the visit page keep it.
export function apiVisitRecord(summary) {
  const meta = summary.meta ?? {};
  const name = meta.name || summary.visitId;
  const first = summary.photos?.[0];
  return {
    id: summary.visitId,
    apiId: summary.visitId,
    name,
    address: meta.address ?? '',
    date: meta.date ?? String(summary.createdAt ?? new Date().toISOString()).slice(0, 10),
    visitEnd: meta.visitEnd ?? summary.createdAt ?? null,
    installer: meta.installer ?? 'You',
    systems: Array.isArray(meta.systems) ? meta.systems : [],
    cover: first ? { src: photoSrcFor(summary.visitId)(first), alt: name } : null,
    photos: [],
    transcriptText: '',
    warnings: summary.warnings ?? [],
    source: 'upload',
    pipeline: 'running',
    fields: {},
  };
}

// The photo slot of a page entry: the full item id and the id of the slot's part.
export const slotTarget = (item, slot) => ({ itemId: item.id, partId: item.parts[slot ?? 0].id });

// A page edit (the patch commitEdit applies: part texts, free text or a status) as the API's
// Edit body. Returns { body } to send, or { body: null, reason } when it must not be sent, with
// `local: true` when the page may still keep it for itself.
export function editBody(item, patch) {
  if (item.type === 'Signature') return { body: null, reason: 'Signature items are signed on the device, never here.' };
  if (patch.status === 'Not applicable') {
    // The API marks a whole item not needed, so one photo of several stays a page-only change.
    if (item.type === 'Image' && item.parts.length > 1) {
      return { body: null, local: true, reason: 'Kept on this page only: the copilot marks a whole photo question not needed, not one photo of it.' };
    }
    return { body: { author: AUTHOR, status: 'not_applicable' } };
  }
  if (item.type === 'Image') return { body: null, reason: 'A photo is added with the photo upload.' };
  if (item.type === 'Radio' || item.type === 'Checkbox') {
    const texts = [].concat(patch.value ?? []).map(String);
    const partIds = [];
    for (const text of texts) {
      const part = item.parts.find((candidate) => candidate.text === text);
      if (!part) return { body: null, reason: `“${text}” is not an option of this question.` };
      partIds.push(part.id);
    }
    if (item.type === 'Radio' && partIds.length !== 1) return { body: null, reason: 'Pick one option.' };
    if (!partIds.length) return { body: null, reason: 'Pick at least one option.' };
    return { body: { author: AUTHOR, value: { partIds } } };
  }
  const text = Array.isArray(patch.value) ? patch.value.join(', ') : String(patch.value ?? '').trim();
  if (!text) return { body: null, reason: 'Type an answer first.' };
  return { body: { author: AUTHOR, value: { text } } };
}

// The same photo for the twin of a photo slot (the question both registration forms ask): the
// file names the API gave the upload, added to what that slot already holds in the latest result.
export function slotFilesBody(item, slot, files, filled) {
  const { itemId, partId } = slotTarget(item, slot);
  const current = filled?.items?.[itemId]?.value?.slots?.[partId] ?? [];
  return { author: AUTHOR, value: { slots: { [partId]: [...new Set([...current, ...files])] } } };
}

const sentence = (text) => {
  const trimmed = String(text).trim();
  if (!trimmed) return '';
  const capital = trimmed[0].toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(capital) ? capital : `${capital}.`;
};

const reasonOf = (entry) => (typeof entry === 'string' ? entry : entry?.reason ?? entry?.message ?? JSON.stringify(entry));

// One sentence for any answer that is not a success (FastAPI's {detail: ...} in all its shapes).
export function problemText(status, body) {
  if (!status) return 'The copilot API could not be reached.';
  const detail = body?.detail;
  if (typeof detail === 'string' && detail.trim()) return sentence(detail);
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0];
    const where = Array.isArray(first?.loc) ? first.loc.filter((part) => part !== 'body').join('.') : '';
    return `The copilot refused this: ${where ? `${where}: ` : ''}${String(first?.msg ?? reasonOf(first)).replace(/\.$/, '')}.`;
  }
  if (detail && typeof detail === 'object') {
    if (detail.problems?.length) return `The copilot refused this: ${detail.problems.map(reasonOf).join('; ').replace(/\.$/, '')}.`;
    const rejected = [...(detail.rejected ?? []), ...(detail.rejectedPhotos ?? [])];
    if (rejected.length) return `The copilot did not accept the change: ${rejected.map(reasonOf).join('; ').replace(/\.$/, '')}.`;
    if (detail.message) return sentence(detail.message);
  }
  return `The copilot API answered with an error (${status}).`;
}

// A 409 from GET /result while the run (or the cache-only rebuild after an API restart) is still going.
export const keepPolling = (status, body) => status === 409 && ['queued', 'running', 'stored'].includes(body?.detail?.status);

// A refused upload as lists to show under the form: every problem, and the warnings.
export function problemList(status, body) {
  const detail = body?.detail;
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && (detail.problems || detail.warnings)) {
    return { problems: (detail.problems ?? []).map((entry) => sentence(reasonOf(entry))), warnings: (detail.warnings ?? []).map((entry) => sentence(reasonOf(entry))) };
  }
  return { problems: [problemText(status, body)], warnings: [] };
}

export class ApiError extends Error {
  constructor(status, body, message = problemText(status, body)) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

// "1 answer changed · follow-up questions 3 → 2." from the refine report of an edit or a photo.
export function refineSummaryText(refine) {
  const summary = refine?.summary;
  if (!summary) return '';
  const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  const parts = [];
  if (summary.changedItems) parts.push(`${count(summary.changedItems, 'answer')} changed`);
  if (summary.flagsAdded) parts.push(`${count(summary.flagsAdded, 'flag')} added`);
  if (summary.flagsRemoved) parts.push(`${count(summary.flagsRemoved, 'flag')} resolved`);
  if (summary.followUpsBefore !== summary.followUpsAfter) parts.push(`follow-up questions ${summary.followUpsBefore} → ${summary.followUpsAfter}`);
  return parts.length ? `${parts.join(' · ')}.` : 'Nothing else changed.';
}

const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

// fetchFn and wait are injectable for the tests. Every method returns the parsed JSON or throws an
// ApiError whose message is one readable sentence.
export function createClient({ fetchFn = (...args) => fetch(...args), wait = sleep, pollMs = 700, maxPolls = 600 } = {}) {
  async function call(path, init = {}) {
    let response;
    try {
      response = await fetchFn(path, init);
    } catch {
      throw new ApiError(0, null);
    }
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, body);
    return body;
  }
  const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const visitPath = (apiId) => `/api/visits/${enc(apiId)}`;
  const notePath = (apiId, noteId) => `${visitPath(apiId)}/voice-notes${noteId ? `/${enc(noteId)}` : ''}`;

  return {
    // 30 s: a cold API start loads the pipeline first; a stopped API answers at once (502 from server.mjs).
    health: () => call('/api/health', { signal: globalThis.AbortSignal?.timeout?.(30000) }),
    fromTestcase: (caseId, apiId) => call(`/api/visits/from-testcase/${enc(caseId)}?visitId=${enc(apiId)}`, { method: 'POST' }),
    // An empty body: never maxUsd, so the server's COPILOT_API_MAX_USD applies (unset = open, 0 = cache only).
    run: (apiId) => call(`${visitPath(apiId)}/run`, json('POST', {})),
    summary: (apiId) => call(visitPath(apiId)),
    list: () => call('/api/visits'),
    // Permanent: the visit, its files and its latest run folder (204). 404 = already gone, 409 = a run,
    // an edit or a voice note is still going.
    deleteVisit: (apiId) => call(visitPath(apiId), { method: 'DELETE' }),
    createVisit: (form) => call('/api/visits', { method: 'POST', body: form }),
    result: (apiId) => call(`${visitPath(apiId)}/result`),
    checklist: (apiId) => call(`${visitPath(apiId)}/checklist`),
    transcript: (apiId) => call(`${visitPath(apiId)}/transcript`),
    voiceNotes: (apiId) => call(notePath(apiId)),
    voiceNote: (apiId, noteId) => call(notePath(apiId, noteId)),
    voiceNoteTranscript: (apiId, noteId) => call(`${notePath(apiId, noteId)}/transcript`),
    voiceNoteAudio: (apiId, noteId) => `${notePath(apiId, noteId)}/audio`,
    retryVoiceNote: (apiId, noteId, maxUsd = 0) => call(`${notePath(apiId, noteId)}/retry`,
      json('POST', maxUsd > 0 ? { maxUsd } : {})),
    addVoiceNote(apiId, file, maxUsd = 0) {
      const body = new FormData();
      body.append('audio', file, file.name);
      if (maxUsd > 0) body.append('maxUsd', String(maxUsd));
      return call(notePath(apiId), { method: 'POST', body });
    },
    async waitForVoiceNote(apiId, note, onStatus = () => {}) {
      for (let poll = 0; poll < maxPolls; poll += 1) {
        onStatus(note);
        if (!['queued', 'transcribing', 'analysing'].includes(note.status)) return note;
        await wait(pollMs);
        note = await call(notePath(apiId, note.noteId));
      }
      throw new ApiError(504, null, 'The note is still processing. Refresh saved notes to check again.');
    },
    patchItem: (apiId, itemId, body) => call(`${visitPath(apiId)}/items/${enc(itemId)}`, json('PATCH', body)),
    // The original files, as the installer picked them: a re-encoded copy misses the model cache.
    addPhotos(apiId, files, target = null) {
      const form = new FormData();
      for (const file of files) form.append('photos', file, file.name);
      if (target) {
        form.append('itemId', target.itemId);
        form.append('partId', target.partId);
      }
      form.append('author', AUTHOR);
      return call(`${visitPath(apiId)}/photos`, { method: 'POST', body: form });
    },
    // Photos, the transcript and voice notes added after the visit was created: the API stores them
    // and starts a new run itself (202 queued; the server's spending default); waitForResult follows it.
    addInputs: (apiId, files) => call(`${visitPath(apiId)}/inputs`, { method: 'POST', body: inputsForm(files) }),
    // Checks photos without storing them or starting a run: mode 'code' (blur, dark, glare; about a
    // second, $0) or 'full' (adds what the photo shows; its model answers are reused by the run).
    checkPhotos(apiId, files, mode = 'code') {
      const form = new FormData();
      for (const file of files) form.append('photos', file, file.name);
      return call(`${visitPath(apiId)}/photos/check?mode=${enc(mode)}`, { method: 'POST', body: form });
    },
    // The result once the run is done: polls GET /result and keeps going through 409 queued/running
    // (also right after an API restart, while the visit is rebuilt from the cache).
    // A visit re-run after "Add to this visit" still answers with its previous result while the new
    // run is queued or running (200, status queued/running): that one is skipped too.
    async waitForResult(apiId, { onStatus = () => {} } = {}) {
      for (let poll = 0; poll < maxPolls; poll += 1) {
        try {
          const result = await call(`${visitPath(apiId)}/result`);
          if (!['queued', 'running'].includes(result?.status)) return result;
          onStatus(result.status);
        } catch (error) {
          if (!(error instanceof ApiError) || !keepPolling(error.status, error.body)) {
            const detail = error.body?.detail;
            if (error.status === 409 && detail?.status === 'failed') throw new ApiError(409, error.body, sentence(`The run failed: ${detail.error ?? 'no reason given'}`));
            throw error;
          }
          onStatus(error.body.detail.status);
        }
        await wait(pollMs);
      }
      throw new ApiError(504, null, 'The copilot run is taking too long. Reload the page to check again.');
    },
  };
}
