// A stand-in for the copilot, for testing the page only: it turns files added on a visit page
// (photos, typed or .txt notes, voice notes) into a FilledChecklist, the same shape the
// pipeline writes (contracts/filled_checklist.schema.json), so run-adapter.js can show it.
//
// It does not understand anything. The rules are deliberately simple and work on any checklist
// (no item ids are written here):
//   notes        each sentence is matched against the checklist: an option's words appear in it
//                ("Frankfurt pan tile"), or a yes/no question's keywords appear in it, or a free
//                text question's keywords appear next to a number
//   photos       placed in the empty photo slot whose title shares a word with the file name,
//                otherwise in the next empty slot (required slots first)
//   voice notes  no speech-to-text runs here, so each voice note gets a made-up line answering
//                one open choice question, marked for review
// Every answer it makes says it is simulated, in its note and in pipelineVersion.

export const SIMULATED_VERSION = 'simulated: stand-in extractor in the browser, not the copilot';

const STOP_WORDS = new Set(('what when where which should does there this that with from have more information about '
  + 'other customer customers need needed will their your into been were they them than then also some photo photos '
  + 'file files make made existing details detail anything else noticeable please take good follow instructions').split(' '));
const NEGATION = /\b(no|not|isn't|isnt|aren't|can't|cannot|can not|won't|without|never|none|nein|kein|keine)\b/i;
const MEASURE = /\d+(?:[.,]\d+)?(?:\s*(?:-|to)\s*\d+(?:[.,]\d+)?)?\s*(?:°|degrees?|kwp|kwh|kw|m²|m2|cm|mm|m|a|amps?|years?|l|litres?|liters?)?(?![a-z])/i;
const UNSURE = /\b(not sure|unsure|maybe|don't know|unclear)\b/i;

const id8 = (id) => String(id).slice(0, 8);
const normalize = (text) => String(text).toLowerCase().replace(/[‐-―]/g, '-').replace(/\s+/g, ' ').trim();
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const stem = (word) => (word.length > 4 && word.endsWith('s') ? word.slice(0, -1) : word);

function keywords(text) {
  return [...new Set(normalize(text).split(/[^a-z0-9äöüß]+/).filter((word) => word.length >= 4 && !STOP_WORDS.has(word)).map(stem))];
}

function contains(sentence, phrase) {
  const pattern = escape(normalize(phrase));
  return new RegExp(`(^|[^a-z0-9])${pattern}($|[^a-z0-9])`).test(normalize(sentence));
}

const isYesNo = (item) => (item.parts ?? []).some((part) => /^yes$/i.test(part.text)) && (item.parts ?? []).some((part) => /^no$/i.test(part.text));
const distinctive = (part) => part.text && part.text.length >= 4 && !/^(yes|no|not sure|other)$/i.test(part.text);

function sentencesOf(text) {
  return String(text).split(/(?<=[.!?])\s+|\n+/).map((line) => line.trim()).filter(Boolean);
}

function checklistItems(template) {
  const list = [];
  for (const block of template.blocks ?? []) {
    for (const segment of block.segments ?? []) {
      for (const item of segment.items ?? []) {
        if (['Radio', 'Checkbox', 'Freetext', 'Image'].includes(item.type)) list.push(item);
      }
    }
  }
  return list;
}

// What the page shows now for an item, so uploads fill gaps and contradictions become conflicts.
function currentValue(fields, item) {
  const field = fields[id8(item.id)];
  if (!field || field.slots) return undefined;
  if (field.value === undefined || field.value === null || field.value === '') return undefined;
  return field;
}

function slotTaken(fields, item, index) {
  return Boolean(fields[id8(item.id)]?.slots?.[index]?.image);
}

const sameValue = (a, b) => normalize([].concat(a).join('|')) === normalize([].concat(b).join('|'));

// How well a question's title words appear in a sentence: [share of its words, how many], or null.
function titleMatch(item, sentence) {
  const words = keywords(item.title);
  const found = words.filter((word) => keywords(sentence).includes(word)).length;
  if (!words.length || found < Math.min(2, words.length)) return null;
  return [found / words.length, found];
}

// One sentence against one question: { value, match } or undefined. match is null when an
// option's own words were found (always kept), else how well the title matched (only the best
// title match of a sentence is kept, so "meter cabinet number" does not also answer "meter number").
function readSentence(item, sentence) {
  if (item.type === 'Radio' || item.type === 'Checkbox') {
    const hits = (item.parts ?? []).filter(distinctive).filter((part) => contains(sentence, part.text));
    if (hits.length) return { value: item.type === 'Checkbox' ? hits : [hits.sort((a, b) => b.text.length - a.text.length)[0]], match: null };
    if (item.type === 'Radio' && isYesNo(item)) {
      const match = titleMatch(item, sentence);
      if (!match) return undefined;
      const unsure = item.parts.find((part) => /^not sure$/i.test(part.text));
      if (unsure && UNSURE.test(sentence)) return { value: [unsure], match };
      return { value: [item.parts.find((part) => (NEGATION.test(sentence) ? /^no$/i : /^yes$/i).test(part.text))], match };
    }
    return undefined;
  }
  if (item.type === 'Freetext') {
    if (!/\d/.test(sentence)) return undefined;
    const match = titleMatch(item, sentence);
    if (!match) return undefined;
    // The measurement itself ("35 degrees"); the whole sentence stays as the quote.
    return { value: sentence.match(MEASURE)?.[0].trim() ?? sentence, match };
  }
  return undefined;
}

const better = (a, b) => a[0] - b[0] || a[1] - b[1];

function contractValue(item, value) {
  if (item.type === 'Freetext') return { text: value };
  return { partIds: value.map((part) => part.id), labels: value.map((part) => part.text) };
}

function pageValue(item, value) {
  if (item.type === 'Freetext') return value;
  return item.type === 'Checkbox' ? value.map((part) => part.text) : value[0].text;
}

// The answer for a claim, as a conflict when the page already shows something else.
function answerFor(item, value, evidence, { note, status = 'filled', confidence }, fields) {
  const answer = { itemId: item.id, type: item.type, status, value: contractValue(item, value), evidence, note, confidence };
  const now = currentValue(fields, item);
  if (!now) return answer;
  if (sameValue(now.value, pageValue(item, value))) return null;
  const labels = [].concat(now.value);
  const partIds = (item.parts ?? []).filter((part) => labels.some((label) => sameValue(label, part.text))).map((part) => part.id);
  return {
    ...answer,
    status: 'conflict',
    note: `${note} The page already said “${labels.join(', ')}”.`,
    alternatives: [{
      source: 'transcript',
      value: item.type === 'Freetext' ? { text: labels.join(', ') } : labels,
      ...(partIds.length ? { partIds } : {}),
      evidence: [{ type: 'transcript', segments: now.excerpts ?? [] }],
    }],
  };
}

/**
 * @param {object} input
 * @param {object} input.template    the checklist (checklist.example.en.json shape)
 * @param {object} input.fields      what the page shows now, keyed by 8-character item id
 * @param {string} input.visitId
 * @param {number} input.startIndex  the transcript length now: new note lines are numbered from it
 * @param {{file: string, name: string}[]} input.photos
 * @param {{name: string, text: string}[]} input.texts
 * @param {{name: string}[]} input.voices
 * @returns {{filled: object, segments: object[], counts: object}}
 */
export function simulateExtraction({ template, fields = {}, visitId = 'visit', startIndex = 0, photos = [], texts = [], voices = [] }) {
  const items = checklistItems(template);
  const answers = new Map();
  const segments = [];
  const counts = { sentences: 0, fromText: 0, photosPlaced: 0, photosUnplaced: 0, fromVoice: 0, conflicts: 0 };
  const addLine = (speaker, text) => {
    segments.push({ timeSeconds: null, speaker, text });
    return startIndex + segments.length - 1;
  };
  const claim = (answer) => {
    if (!answer || answers.has(answer.itemId)) return false;
    answers.set(answer.itemId, answer);
    if (answer.status === 'conflict') counts.conflicts += 1;
    return true;
  };

  // Notes: the first sentence that answers a question wins.
  for (const { name, text } of texts) {
    for (const sentence of sentencesOf(text)) {
      counts.sentences += 1;
      const index = addLine(`Note · ${name}`, sentence);
      const read = items.filter((item) => item.type !== 'Image' && !answers.has(item.id))
        .map((item) => ({ item, ...readSentence(item, sentence) })).filter((entry) => entry.value !== undefined);
      const best = read.filter((entry) => entry.match).map((entry) => entry.match).sort(better).at(-1);
      // Items repeated in the checklist (same title in two blocks) count once.
      const titles = new Set();
      for (const { item, value, match } of read) {
        if (match && better(match, best) < 0) continue;
        if (match && titles.has(item.title)) continue;
        if (match) titles.add(item.title);
        const evidence = [{ type: 'transcript', file: name, segments: [index], quote: sentence }];
        if (claim(answerFor(item, value, evidence, { note: `Simulated from “${name}”.`, confidence: 0.7 }, fields))) counts.fromText += 1;
      }
    }
  }

  // Photos: by file name, otherwise the next empty slot.
  const slots = items.filter((item) => item.type === 'Image').flatMap((item) => (item.parts ?? []).map((part, index) => ({
    item, part, index, words: keywords(`${item.title} ${part.title ?? part.text ?? ''}`), free: !slotTaken(fields, item, index),
  })));
  for (const photo of photos) {
    const words = keywords(photo.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '));
    const open = slots.filter((slot) => slot.free);
    const scored = open.map((slot) => ({ slot, score: slot.words.filter((word) => words.includes(word)).length })).sort((a, b) => b.score - a.score);
    const byName = scored[0]?.score > 0 ? scored[0].slot : null;
    const target = byName ?? open.find((slot) => slot.part.required) ?? open[0];
    if (!target) {
      counts.photosUnplaced += 1;
      continue;
    }
    target.free = false;
    counts.photosPlaced += 1;
    const why = byName ? `its name matches “${target.part.title ?? target.item.title}”` : 'it went into the next empty photo slot';
    const answer = answers.get(target.item.id) ?? { itemId: target.item.id, type: 'Image', status: 'filled', value: { slots: {} }, evidence: [], notes: [] };
    answer.value.slots[target.part.id] = [photo.file];
    answer.evidence.push({ type: 'photo', file: photo.file });
    answer.notes.push(`Simulated: “${photo.name}” placed here because ${why}.`);
    answers.set(target.item.id, answer);
  }

  // Voice notes: a made-up line for one open choice question each, to be checked.
  for (const { name } of voices) {
    const item = items.find((candidate) => candidate.type === 'Radio' && !answers.has(candidate.id)
      && !currentValue(fields, candidate) && (candidate.parts ?? []).some(distinctive));
    if (!item) continue;
    const part = item.parts.find(distinctive);
    const line = `${item.title.replace(/\?\s*$/, '')}: ${part.text}.`;
    const index = addLine(`Voice note (simulated) · ${name}`, line);
    const evidence = [{ type: 'transcript', file: name, segments: [index], quote: line }];
    const note = `Simulated: no speech-to-text runs here, so this line from “${name}” was made up to test the page.`;
    if (claim(answerFor(item, [part], evidence, { note, status: 'needs_human', confidence: 0.4 }, fields))) counts.fromVoice += 1;
  }

  const itemsOut = {};
  for (const [itemId, answer] of answers) {
    const { notes, ...rest } = answer;
    itemsOut[itemId] = notes ? { ...rest, note: notes.join(' ') } : rest;
    if (itemsOut[itemId].confidence === undefined) delete itemsOut[itemId].confidence;
  }
  return {
    filled: {
      visitId,
      checklistType: template.name ?? 'checklist',
      pipelineVersion: SIMULATED_VERSION,
      items: itemsOut,
      flags: [],
    },
    segments,
    counts,
  };
}
