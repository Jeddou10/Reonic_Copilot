# Evaluation — how we know it works

"How you know it works" is step 4 of the demo and part of the technical depth score. The organizers say teams that build their own test cases well will stand out. Treat this as a product feature, not an afterthought.

## The problem

There is no answer key: the example checklist is empty and the provided photos and transcripts come from different "visits". So we build **test visits** where we decide the right answers in advance.

## Test visit types

| Kind | How it is made | What it tests |
|---|---|---|
| **Composed** | Pick provided photos (labels in `data/catalog/photos.json`) plus one provided transcript; write `expected.json` by hand from the digest and the photo labels | Realistic end to end; photo-vs-speech conflicts appear naturally because sources are unlinked — use them deliberately |
| **Perturbed** | Copy a provided transcript and change one fact on purpose (tile type, hot water, distance, ownership), or delete the segments that answer an item | Conflict detection and `missing` detection with a known right answer |
| **Synthetic** | LLM writes a short transcript from a fact sheet; an image model makes matching photos; expected answers come from the fact sheet | Generalization beyond the three transcripts |
| **Adversarial** | Bad photos only, hedged answers, wrong speaker, invention bait ("what's your date of birth?" never answered) | Flag-don't-invent discipline |
| **Other checklist** | A small checklist built from the same blocks, with `conditionalAction` | The "any checklist" stretch goal |

Each lives in `data/testcases/<id>/` (see `data/testcases/README.md`), with `expected.json` following `contracts/expected_answers.schema.json`.

## Metrics

Computed per item and aggregated per item type, per source (photo / transcript / both) and per test kind.

| Metric | Definition |
|---|---|
| Choice accuracy | Radio/Checkbox: predicted part ids equal expected |
| Freetext match | All `textContains` strings present |
| Slot precision / recall | Image parts: assigned files vs expected files |
| Status accuracy | Predicted status equals expected status |
| **Invention rate** | Items filled although expected `missing`/`needs_human`, plus any `mustNotFill` filled. **Most important number; target 0** |
| Conflict recall | Expected conflicts detected |
| Flag recall | Expected flags raised (keyword match) |
| Evidence validity | Share of transcript quotes found verbatim and photo files that exist. Must be 100% after the grounding verifier |
| Cost and latency | USD and seconds per visit, from the LLM log |

## Rules

- The eval runner never calls the network unless asked; cached LLM responses make re-runs free.
- Every run writes `eval/results/<timestamp>/report.md` and `metrics.json`. Commit only the summary we show in the deck.
- **Failures are part of the demo.** Keep a "known weak spots" list in `eval/README.md` from real failures, not guesses.
- Do not tune prompts on the same test visits you report. Keep a held-out set of at least 3 visits.

## Target for the demo (set at kickoff, adjust honestly)

- Invention rate: 0 on all test visits.
- Evidence validity: 100%.
- Choice accuracy on photo-and-transcript items: high enough to show a clear table; report the real number.
- At least: asbestos roof, old meter cabinet, hidden main fuse, missing nameplate photo, and one photo-vs-speech conflict detected live.
