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
//   voice notes  no speech-to-text runs here, so a voice note only adds a line saying it was
//                received; it answers nothing (flag, never invent)
// An answer the installer entered, or one backed by a photo, is never replaced: a note that
// contradicts it is reported in counts.kept instead.
// Every answer it makes says it is simulated, in its note and in pipelineVersion.

export const SIMULATED_VERSION = 'simulated: stand-in extractor in the browser, not the copilot';

const STOP_WORDS = new Set(('what when where which should does there this that with from have more information about '
  + 'other customer customers need needed will their your into been were they them than then also some photo photos '
  + 'file files make made existing details detail anything else noticeable please take good follow instructions').split(' '));
const NEGATION = /\b(no|not|isn't|isnt|aren't|can't|cannot|can not|won't|don't|dont|doesn't|doesnt|didn't|without|never|none|nein|kein|keine)\b/i;
const MEASURE_SOURCE = /\d+(?:[.,]\d+)?(?:\s*(?:-|to)\s*\d+(?:[.,]\d+)?)?\s*(?:°|degrees?|kwp|kwh|kw|m²|m2|cm|mm|m|a|amps?|years?|l|litres?|liters?)?(?![a-z0-9])/gi;
const ID_QUESTION = /\b(number|nummer|serial|id|code)\b/i;
const ID_TOKEN = /\b(?=[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{5,}\b/gi;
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
// A claim agrees with the page when it says the same; for Checkbox, order does not matter and a
// note naming only some of the ticked options agrees too.
function agrees(item, now, claimed) {
  if (item.type !== 'Checkbox') return sameValue(now, claimed);
  const ticked = new Set([].concat(now).map(normalize));
  return [].concat(claimed).every((label) => ticked.has(normalize(label)));
}
// "They don't want a wallbox": a negation shortly before the option's words.
function negatedBefore(sentence, phrase) {
  const text = normalize(sentence);
  const at = text.indexOf(normalize(phrase));
  return at > 0 && NEGATION.test(text.slice(Math.max(0, at - 30), at));
}
// The number in a sentence closest to the question's own words ("Since 2019 the roof pitch is
// 35 degrees" gives 35 degrees); ID questions keep the whole token ("1EBZ0100507409").
function pickNumber(item, sentence) {
  const text = sentence.replace(/[‐-―]/g, '-');
  const words = keywords(item.title);
  // Where each question word ends; a number after the words ("pitch is 35") beats one before.
  const anchors = words.flatMap((word) => {
    const match = new RegExp(`\\b${escape(word)}[a-z]*`, 'i').exec(text);
    return match ? [match.index + match[0].length] : [];
  });
  if (!anchors.length) return null;
  const ids = ID_QUESTION.test(item.title) ? [...text.matchAll(ID_TOKEN)] : [];
  const found = ids.length ? ids : [...text.matchAll(MEASURE_SOURCE)];
  if (!found.length) return null;
  const distance = (match) => Math.min(...anchors.map((end) => (match.index >= end ? match.index - end : 3 * (end - match.index))));
  const best = found.sort((x, y) => distance(x) - distance(y))[0];
  // Give the token back in the sentence's own spelling.
  return sentence.slice(best.index, best.index + best[0].length).trim() || null;
}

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
    const hits = (item.parts ?? []).filter(distinctive).filter((part) => contains(sentence, part.text) && !negatedBefore(sentence, part.text));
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
    const value = pickNumber(item, sentence);
    return value ? { value, match } : undefined;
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
  if (agrees(item, now.value, pageValue(item, value))) return null;
  // Never replace what the installer entered or what a photo backs: report it instead.
  if (now.by === 'installer' || now.image || now.photo) return { kept: true, itemId: item.id, title: item.title, page: [].concat(now.value).join(', '), claimed: [].concat(pageValue(item, value)).join(', '), evidence };
  const labels = [].concat(now.value);
  const partIds = (item.parts ?? []).filter((part) => labels.some((label) => sameValue(label, part.text))).map((part) => part.id);
  return {
    ...answer,
    status: 'conflict',
    note: `${note} The page already said “${labels.join(', ')}”.`,
    alternatives: [{
      source: 'talk',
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
  const counts = { sentences: 0, fromText: 0, photosPlaced: 0, photosUnplaced: 0, voices: 0, conflicts: 0, kept: [] };
  const addLine = (speaker, text) => {
    segments.push({ timeSeconds: null, speaker, text });
    return startIndex + segments.length - 1;
  };
  const claim = (answer) => {
    if (!answer || answers.has(answer.itemId)) return false;
    if (answer.kept) {
      counts.kept.push({ itemId: answer.itemId, title: answer.title, page: answer.page, claimed: answer.claimed, quote: answer.evidence[0]?.quote });
      return false;
    }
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

  // Voice notes: nothing transcribes audio here, so they answer nothing.
  for (const { name } of voices) {
    addLine(`Voice note · ${name}`, 'Voice note received: not transcribed yet.');
    counts.voices += 1;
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
