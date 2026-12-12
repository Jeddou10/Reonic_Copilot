// One or two sentences per component, written from fixed templates (no AI call). Only
// verified answers are used: a field that is missing, conflicting or waiting for review is
// left out of the sentence, and its open issue is shown next to the summary instead.
//
// Each phrase that states an answer is marked with the item it came from, so the page can
// show that answer's evidence. `value(id)` returns the verified value of an item (a photo's
// caption for photo items), or undefined; `mark(id, text)` ties `text` to item `id`.

import { checklistLayout } from './checklist-layout.js';

const OPEN = '';
const MID = '';
const CLOSE = '';
const mark = (id, text) => (text ? `${OPEN}${id}${MID}${text}${CLOSE}` : '');

// Change the first visible letter, skipping a mark's opening.
const firstLetter = (text, change) => text?.replace(new RegExp(`^((?:${OPEN}[^${MID}]*${MID})?)(.)`, 's'), (_, prefix, letter) => prefix + change(letter));
const lower = (text) => firstLetter(text, (letter) => letter.toLowerCase());
const sentence = (text) => (text ? firstLetter(text, (letter) => letter.toUpperCase()) + (/[.!?]?$/.test(text) ? '' : '.') : '');
const join = (...parts) => parts.filter(Boolean).join(', ');

const templates = {
  // One sentence: the system, battery and energy management, then timing and tariff. Parts of
  // "Other wishes" that are not about the battery or tariff follow as a second sentence.
  wishes(value) {
    const fact = (id) => {
      const rule = checklistLayout.wishFacts.find((candidate) => candidate.id === id);
      const answer = value(rule.item);
      return answer ? rule.pick(answer) : null;
    };
    const size = value('6c27d96c');
    const battery = fact('battery');
    const tariff = fact('tariff');
    const energy = value('b5e75f13') === 'Yes' ? mark('b5e75f13', 'smart energy management') : null;
    const timing = value('9e6950c6');
    const extras = [battery?.phrase ? mark('3a610b58', battery.phrase) : null, energy].filter(Boolean);
    const wants = size
      ? `wants a ${mark('6c27d96c', `${size} PV system`)}${extras.length ? ` with ${extras.join(' and ')}` : ''}`
      : extras.length ? `wants ${extras.join(' and ')}` : null;
    const main = sentence(join(wants, timing ? mark('9e6950c6', lower(timing)) : null, tariff?.phrase ? mark('3a610b58', tariff.phrase) : null));
    const used = [battery?.sentence, tariff?.sentence];
    const rest = (value('3a610b58') ?? '').split(/(?<=[.!?])\s+/).filter((part) => part && !used.includes(part.trim())).join(' ');
    return [main, sentence(mark('3a610b58', rest))];
  },
  roof(value, { photos }) {
    const tile = value('d9a11fbf');
    const pitch = value('faf31360');
    return [
      sentence(join(tile ? mark('d9a11fbf', `${tile} roof`) : null, pitch ? mark('faf31360', `pitch ${pitch}`) : null)),
      photos.total ? `${photos.taken} of ${photos.total} roof photos taken.` : '',
    ];
  },
  building(value) {
    const scaffolding = { Yes: 'scaffolding can be put up', No: 'scaffolding cannot be put up' }[value('bd6aa2b7')];
    const listed = { Yes: 'the building is listed', No: 'not a listed building' }[value('e38f2040')];
    return [sentence(join(mark('bd6aa2b7', scaffolding), mark('e38f2040', listed)))];
  },
  meter(value) {
    const replace = { Yes: 'cabinet replacement recommended', No: 'the cabinet can stay', 'Not sure': 'cabinet replacement unclear' }[value('9e18fc3f')];
    const merge = value('bbb6898c') === 'Yes' ? mark('bbb6898c', 'two meters to merge') : null;
    const number = value('02312763');
    const place = value('28e68255');
    return [
      sentence(join(mark('9e18fc3f', replace), merge)),
      sentence(join(number ? mark('02312763', `meter ${number}`) : null, mark('28e68255', lower(place)))),
    ];
  },
  heating(value) {
    const boiler = value('1c1070c9');
    return [boiler ? `Existing heating: ${mark('1c1070c9', boiler)}.` : '', sentence(mark('aeea755f', value('aeea755f')))];
  },
  'heat-pump'(value) {
    const spot = value('aaa8f15f');
    const distance = value('a2aa5384');
    return [sentence(join(
      spot ? `planned outdoor spot: ${mark('aaa8f15f', lower(spot))}` : null,
      distance ? mark('a2aa5384', `${distance} from neighbouring buildings`) : null))];
  },
  registration(value) {
    const module = value('5b22bc4f');
    const existing = { No: 'no existing PV system', Yes: 'an existing PV system is registered' }[value('0c08e347')];
    const born = value('04111cdb');
    return [
      sentence(join(module ? mark('5b22bc4f', `reduced grid fees: ${module}`) : null, mark('0c08e347', existing))),
      born ? `${mark('04111cdb', 'Customer details')} for both forms are recorded.` : '',
    ];
  },
};

// The summary as a list of pieces: plain text, or { id, text } for a phrase backed by an item.
export function componentSummary(slug, value, extra) {
  const text = (templates[slug]?.(value, extra) ?? []).filter(Boolean).slice(0, 2).join(' ');
  const pieces = [];
  let last = 0;
  for (const match of text.matchAll(new RegExp(`${OPEN}([^${MID}]*)${MID}([^${CLOSE}]*)${CLOSE}`, 'g'))) {
    if (match.index > last) pieces.push(text.slice(last, match.index));
    pieces.push({ id: match[1], text: match[2] });
    last = match.index + match[0].length;
  }
  if (last < text.length) pieces.push(text.slice(last));
  return pieces;
}
