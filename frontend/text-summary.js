// Summary-first text for the visit page (display only: the run data stays as it is).
// A note becomes one short line (the summary) plus the rest as a list (the details, shown on click).
// Pure and deterministic: no DOM, no model calls. Tested by test-text-summary.mjs.

export const SUMMARY_MAX = 90;

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// Internal pipeline wording the installer does not need: removed or said neutrally.
const REWRITES = [
  [/\s*\[after [^\]]*\]/gi, ''],
  [/\bthe strong[- ]model double[- ]check\b/gi, 'a double-check'],
  [/;?\s*triage had sorted it as [\w ,-]+?(?=[.;]|$)/gi, ''],
  [/\btriage said [\w ,-]+?(?:;\s*|(?=[.]|$))/gi, ''],
  [/\btriage: [\w ,-]+?(?:\((?:primary|secondary) category\))?(?:;\s*|(?=[.]|$))/gi, ''],
  [/\bstrong[- ]model check:\s*/gi, ''],
  [/\s*\(double-checked with the strong model\)/gi, ' (double-checked)'],
  [/\s+(?:with|by) the strong model\b/gi, ''],
  [/(^|[.;]\s+)strong model:\s*/gi, '$1'],
  [/\bthe strong model rejected\b/gi, 'a double-check rejected'],
  [/\b(?:the )?strong[- ]model\b/gi, 'a double-check'],
  [/\s+(?:by|with|from|using) (?:gpt-[\w.-]+|sol(?:-[\w-]+)?|luna)\b/gi, ''],
  [/\bgpt-\d[\w.-]*\b/gi, 'the model'],
  // "Not confirmed: property.build_year on property:main. Mention only as unconfirmed, never as a fact."
  [/\bNot confirmed: [a-z_][\w.]* on [a-z_]+:[\w-]+\./g, 'Not confirmed yet.'],
  [/\s*Mention only as unconfirmed, never as a fact\.?/gi, ''],
  // raw keys in brackets: "(roof.tile_type)"
  [/\s*\((?:[a-z_][a-z0-9_]*\.)+[a-z_][a-z0-9_]*\)/g, ''],
  // photo file names
  [/\b[\w-]+\.(?:jpe?g|png|webp|heic|gif)\b/gi, 'a photo'],
];

// Sentences that only describe the pipeline (a failed internal check): dropped.
const DROP = [/\bfailed: \w*(?:Exceeded|Error)\b/i, /^Not analysed: /i];

// "meters.merge_needed" → "merge needed"; "heating_system" → "heating system".
function plainKeys(text) {
  return text
    .replace(/\b[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+\b/g, (key) => (key.includes('_') ? key.split('.').pop() : key))
    .replace(/\b[a-z]+(?:_[a-z0-9]+)+\b/g, (key) => key.replaceAll('_', ' '));
}

// The item's own name is already the heading: "Nameplate …: shown" → "shown", "No photo for 'Nameplate …'" → "No photo yet".
function stripNames(text, names) {
  let out = text;
  for (let pass = 0; pass < 3; pass++) {
    const before = out;
    for (const name of names) {
      const n = escape(name);
      out = out
        .replace(new RegExp(`(^|['‘“(]|:\\s)${n}:\\s+`, 'gi'), '$1')
        .replace(new RegExp(`\\bNo photo for ['‘“]${n}['’”] \\(required\\)`, 'gi'), 'Required photo missing')
        .replace(new RegExp(`\\bNo photo for ['‘“]${n}['’”]`, 'gi'), 'No photo yet')
        .replace(new RegExp(`:\\s+${n}(?=\\s*(?:\\(|[.;]|$))`, 'gi'), '');
    }
    if (out === before) break;
  }
  return out;
}

// "'Photos of the solar thermal system: Solar thermal system, outside view'" → "'Solar thermal system, outside view'".
const shortQuotes = (text) => text.replace(/(^|[\s(])(['‘])([^'’:]{3,60}):\s+([^'’]+)(['’])(?![a-z])/gi, '$1$2$4$5');

const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

export function splitSentences(text) {
  return String(text ?? '')
    .split(/(?<=[.!?])\s+(?=[A-Z'"“‘(])/)
    .map((part) => part.trim())
    .filter(Boolean);
}

const keyOf = (sentence) => sentence.toLowerCase().replace(/\([^)]*\)/g, '').replace(/[^a-z0-9]+/g, ' ').trim();

// The cleaned, deduplicated sentences of a note (or of several notes).
// options.names: the headings already on screen (item title, part title, short label).
export function cleanSentences(input, { names = [] } = {}) {
  const parts = (Array.isArray(input) ? input : [input]).filter(Boolean).map(String);
  const sorted = [...new Set(names.filter((name) => name && name.length > 2))].sort((a, b) => b.length - a.length);
  const out = [];
  for (const part of parts) {
    let text = part.replace(/\s+/g, ' ').trim();
    for (const [pattern, replacement] of REWRITES) text = text.replace(pattern, replacement);
    // Sentence by sentence, so a heading stripped from the start leaves a sentence of its own.
    for (let sentence of splitSentences(text)) {
      sentence = plainKeys(shortQuotes(stripNames(sentence, sorted)));
      sentence = sentence.replace(/([.!?])\)\./g, '$1)').replace(/\s+([.,;:?!])/g, '$1').replace(/^[\s:;,.-]+/, '').replace(/\s{2,}/g, ' ').trim();
      if (!/[a-z0-9]/i.test(sentence) || sentence.replace(/[^a-z]/gi, '').length < 3) continue;
      if (DROP.some((pattern) => pattern.test(sentence))) continue;
      if (!/[.!?…]\)?$/.test(sentence)) sentence += '.';
      out.push(capitalize(sentence));
    }
  }
  // Dedupe: the same sentence (ignoring brackets and punctuation), or one fully inside a longer one.
  const keys = out.map(keyOf);
  return out.filter((sentence, i) => {
    const key = keys[i];
    if (keys.indexOf(key) !== i) return false;
    return !keys.some((other, j) => j !== i && key.length >= 20 && other.length > key.length && other.includes(key));
  });
}

export function cleanText(input, options) {
  return cleanSentences(input, options).join(' ');
}

const IMPERATIVE = /^(?:please )?(?:retake|take|add|ask|check|confirm|plan|have|measure|send|get|call|upload|answer|request|verify|photograph|enter|choose|pick|look|make|open)\b/i;
const QUESTION_FORM = /^ask the [\w ]+?:/i;
const NEXT = /^(?:needed|next(?: step)?|to do):/i;
const PROBLEM = /\b(?:not (?:found|readable|seen|usable|confirmed|measured|recorded|visible|legible|known|answered|clear)|missing|no photo|disagree|too (?:small|distant|dark|blurry|far)|unknown|cannot|can't|unclear|weak|rejected|none shows|illegible|blurry|glare)\b/i;

const isAction = (sentence) => (IMPERATIVE.test(sentence) && !QUESTION_FORM.test(sentence)) || NEXT.test(sentence);

// One line at a word boundary, ending in "…".
export function clampLine(text, max = SUMMARY_MAX) {
  const line = String(text ?? '').trim();
  if (line.length <= max) return line;
  const cut = line.slice(0, max - 1);
  const space = cut.lastIndexOf(' ');
  return `${(space > max * 0.5 ? cut.slice(0, space) : cut).replace(/[\s,;:.(–-]+$/, '')}…`;
}

// Drop "(…)" asides when that is what makes a line fit.
const withoutAsides = (text) => text.replace(/\s*\([^)]*\)/g, '').replace(/\s+([.,;:?!])/g, '$1');

function fit(text, max) {
  if (text.length <= max) return text;
  return clampLine(withoutAsides(text), max);
}

// { summary, details[], clipped }: summary is one short line; details are the other sentences, in their
// order (a sentence cut short in the summary also appears in full). Short notes have no details.
export function summarizeNote(input, { names = [], max = SUMMARY_MAX } = {}) {
  const sentences = cleanSentences(input, { names });
  if (!sentences.length) return { summary: '', details: [] };
  const whole = sentences.join(' ');
  if (whole.length <= max) return { summary: whole, details: [] };

  const action = sentences.find((s) => IMPERATIVE.test(s) && !QUESTION_FORM.test(s))
    ?? sentences.find((s) => NEXT.test(s))
    ?? sentences.find((s) => QUESTION_FORM.test(s));
  const problem = sentences.find((s) => s !== action && !isAction(s) && !QUESTION_FORM.test(s) && PROBLEM.test(s))
    ?? sentences.find((s) => s !== action && !isAction(s) && !QUESTION_FORM.test(s));

  let used;
  if (problem && action && `${problem} ${action}`.length <= max) {
    used = sentences.filter((s) => s === problem || s === action);
  } else {
    used = [action ?? problem ?? sentences[0]];
  }
  const joined = used.join(' ');
  const summary = fit(joined, max);
  const shownWhole = summary === joined;
  const details = sentences.filter((s) => !shownWhole || !used.includes(s));
  return { summary, details };
}

// A review headline: the first sentence (clamped by CSS), the rest and the next step on click.
export function headlineParts(text, action) {
  const sentences = cleanSentences(text);
  const next = action ? cleanText(action) : '';
  const details = sentences.slice(1);
  if (next) details.push(NEXT.test(next) ? next : `Next: ${next.charAt(0).toLowerCase()}${next.slice(1)}`);
  return { headline: sentences[0] ?? '', details };
}
