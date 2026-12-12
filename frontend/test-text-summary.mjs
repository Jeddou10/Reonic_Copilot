// Summary-first text: cleanup, dedupe and the one-line summary (real texts from Becker runs).
import test from 'node:test';
import assert from 'node:assert/strict';
import { SUMMARY_MAX, clampLine, cleanSentences, cleanText, headlineParts, splitSentences, summarizeNote } from './text-summary.js';

const NAMEPLATE = ['Nameplate of the current heating system', 'Photos of the current heating system'];
const SCREENSHOT = "An instantaneous water heater or hot water tank documents the current heating and hot water setup. Nameplate of the current heating system: Found by the strong-model double-check; triage had sorted it as heating_system. Nameplate of the current heating system: To confirm on the photo: the nameplate text is readable. Photos of the current heating system: Nameplate of the current heating system: shown, but not usable yet. Needed: the nameplate text is readable. Strong model: The current boiler is visible, but the text on its small labels is too distant to read. [after sol, sol-full-res] Retake closer, steady and without flash or glare. Ask the consultant: Could you retake 'Photos of the current heating system: Nameplate of the current heating system' so that the nameplate text is readable?";

test('the area panel note becomes one actionable line, with internal wording gone', () => {
  const { summary, details } = summarizeNote(SCREENSHOT, { names: NAMEPLATE });
  assert.equal(summary, 'Shown, but not usable yet. Retake closer, steady and without flash or glare.');
  assert.ok(summary.length <= SUMMARY_MAX);
  const all = [summary, ...details].join(' ');
  for (const internal of ['[after', 'triage', 'heating_system', 'sol-full-res', 'Strong model', 'strong-model', 'Nameplate of the current heating system:', 'Photos of the current heating system']) {
    assert.ok(!all.includes(internal), `${internal} is shown`);
  }
  assert.ok(details.includes('Needed: the nameplate text is readable.'));
  assert.ok(details.includes('Found by a double-check.'));
  assert.ok(details.includes("Ask the consultant: Could you retake 'Nameplate of the current heating system' so that the nameplate text is readable?"));
});

test('repeated sentences show once; a bracketed variant counts as the same sentence', () => {
  const note = "No photo for 'Nameplate of the current heating system' (required). Nameplate of the current heating system: Double-checked 1 candidate photo(s) with the strong model: none shows it. Required photo missing: Photos of the current heating system: Nameplate of the current heating system (double-checked with the strong model). Ask the consultant or homeowner for this photo.";
  const sentences = cleanSentences(note, { names: NAMEPLATE });
  assert.deepEqual(sentences, [
    'Required photo missing.',
    'Double-checked 1 candidate photo(s): none shows it.',
    'Ask the consultant or homeowner for this photo.',
  ]);
  assert.equal(summarizeNote(note, { names: NAMEPLATE }).summary, 'Required photo missing. Ask the consultant or homeowner for this photo.');
});

test('a name that is not the heading stays, only its group prefix in quotes goes', () => {
  assert.equal(cleanText("Could you add a photo for 'Photos of the current heating system: Nameplate of the current heating system'?"),
    "Could you add a photo for 'Nameplate of the current heating system'?");
  assert.equal(cleanText("Check the noise limits and the distance to the neighbour's windows."), "Check the noise limits and the distance to the neighbour's windows.");
  assert.equal(cleanText('Ask the consultant: Could you provide: Desired system size in kWp?', { names: ['Desired system size in kWp'] }),
    'Ask the consultant: Could you provide: Desired system size in kWp?');
});

test('raw keys, model names, file names and failed internal checks are not shown', () => {
  assert.equal(cleanText('Sources disagree on the tile type (roof.tile_type): corrugated_fibre_cement vs frankfurt_pan.'),
    'Sources disagree on the tile type: corrugated fibre cement vs frankfurt pan.');
  assert.equal(cleanText('second read on a crop by gpt-5.6-luna'), 'Second read on a crop.');
  assert.equal(cleanText('Not confirmed: hot_water.tank_volume_l on hot_water:main. Mention only as unconfirmed, never as a fact.'), 'Not confirmed yet.');
  assert.equal(cleanText('Roof tile: Strong-model check of Gemini_Generated_Image_1q04.jpeg failed: BudgetExceeded. Roof tile: No plausible candidate photo for a double-check.', { names: ['Roof tile'] }),
    'No plausible candidate photo for a double-check.');
  assert.equal(cleanText('Removed Gemini_Generated_Image_dojg.jpeg: the inspector saw no 2.8.0 register.'), 'Removed a photo: the inspector saw no 2.8.0 register.');
  assert.equal(cleanText('Location: triage: hp_indoor_location (secondary category); strong-model check: The photo shows a basement. [after sol, sol-full-res, sol-max]', { names: ['Location'] }),
    'The photo shows a basement.');
});

test('a next step is preferred; short notes stay whole with no details', () => {
  assert.deepEqual(summarizeNote('Not found in the photos or the conversation. Next: ask the consultant. Ask the consultant: Could you provide: Ownership?'), {
    summary: 'Not found in the photos or the conversation. Next: ask the consultant.',
    details: ['Ask the consultant: Could you provide: Ownership?'],
  });
  assert.deepEqual(summarizeNote('Not seen on 2 photos; a photo shows only part of the house. Please confirm.'),
    { summary: 'Not seen on 2 photos; a photo shows only part of the house. Please confirm.', details: [] });
  assert.deepEqual(summarizeNote(''), { summary: '', details: [] });
});

test('a long single sentence is cut at a word with "…" and kept whole in the details', () => {
  const long = 'The copilot cannot read this question from the photos or the conversation (no known topic matches it), so it was not answered; please answer it.';
  const { summary, details } = summarizeNote(long);
  assert.ok(summary.endsWith('…') && summary.length <= SUMMARY_MAX, summary);
  assert.ok(!summary.includes('('));
  assert.deepEqual(details, [long]);
  assert.equal(clampLine('one two three four', 12), 'one two…');
  assert.equal(clampLine('short', 12), 'short');
});

test('sentences split at sentence ends only', () => {
  assert.deepEqual(splitSentences('Reading 2.8.0 is 12.5 kWh. Next one.'), ['Reading 2.8.0 is 12.5 kWh.', 'Next one.']);
});

test('review headlines: the first sentence, the rest and the next step behind "More"', () => {
  assert.deepEqual(headlineParts('Possible asbestos roof (corrugated fibre cement). Do not drill or walk on it before an assessment.', 'Have the roof sheets assessed for asbestos before planning any roof work.'), {
    headline: 'Possible asbestos roof (corrugated fibre cement).',
    details: ['Do not drill or walk on it before an assessment.', 'Next: have the roof sheets assessed for asbestos before planning any roof work.'],
  });
  assert.deepEqual(headlineParts('Please confirm the tank volume: 160 L (not confirmed).'), { headline: 'Please confirm the tank volume: 160 L (not confirmed).', details: [] });
});
