// The copilot API (backend/src/copilot/api) as the visit page uses it. No DOM code, so the tests
// run it with a fake fetch. server.mjs forwards /api/health and /api/visits* to the API, so every
// URL here is relative and works on the page's own origin.
//
// Cost rule: nothing here ever sends maxUsd, so every run, edit and photo uses cached model answers
// only ($0). The API says what it could not analyse in costSafety.message.

export const AUTHOR = 'Installer';

const basename = (file) => String(file).split(/[\\/]/).pop();
const enc = encodeURIComponent;

// The address of a photo of an API visit, from the file name its evidence gives.
export const photoSrcFor = (apiId) => (file) => `/api/visits/${enc(apiId)}/photos/${enc(basename(file))}`;

// A new API visit id per run, so edits from a rehearsal are never replayed (the API has no delete).
export const freshApiId = (pageId, now = Date.now()) => `${pageId}-${now.toString(36)}`;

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

// A 409 from GET /result while the run (or the $0 rebuild after an API restart) is still going.
export const keepPolling = (status, body) => status === 409 && ['queued', 'running', 'stored'].includes(body?.detail?.status);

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

  return {
    health: () => call('/api/health', { signal: globalThis.AbortSignal?.timeout?.(3000) }),
    fromTestcase: (caseId, apiId) => call(`/api/visits/from-testcase/${enc(caseId)}?visitId=${enc(apiId)}`, { method: 'POST' }),
    // An empty body: a cache-only run. Never maxUsd.
    run: (apiId) => call(`${visitPath(apiId)}/run`, json('POST', {})),
    summary: (apiId) => call(visitPath(apiId)),
    result: (apiId) => call(`${visitPath(apiId)}/result`),
    checklist: (apiId) => call(`${visitPath(apiId)}/checklist`),
    transcript: (apiId) => call(`${visitPath(apiId)}/transcript`),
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
    // The result once the run is done: polls GET /result and keeps going through 409 queued/running
    // (also right after an API restart, while the visit is rebuilt from the cache).
    async waitForResult(apiId, { onStatus = () => {} } = {}) {
      for (let poll = 0; poll < maxPolls; poll += 1) {
        try {
          return await call(`${visitPath(apiId)}/result`);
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
