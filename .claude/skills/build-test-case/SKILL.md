---
name: build-test-case
description: How to build a test site visit with a known answer key (composed, perturbed, synthetic, adversarial, other-checklist) in data/testcases/. Use when creating or editing test data or expected answers.
---

# Build a test visit

Read `docs/EVALUATION.md` and `data/testcases/README.md` first.

## Steps
1. Pick a kind: composed, perturbed, synthetic, adversarial, other-checklist.
2. Create `data/testcases/<id>/` with `visit.json` (which photos, which transcript, which checklist, notes) and `expected.json` (schema: `contracts/expected_answers.schema.json`). Copy `data/testcases/_template/`.
3. **Only list items you are certain about.** Unlisted items are not scored. Write a one-line `why` for each expected answer.
4. Add `mustNotFill` for invention bait: signatures, date of birth when not stated, fuse rating behind a cover.
5. Add expected flags with keywords, e.g. `["asbestos"]`, `["meter cabinet", "replace"]`.

## Kinds
- **Composed:** choose photos by their labels in `data/catalog/photos.json` and one provided transcript; take answers from `docs/data/TRANSCRIPT_DIGESTS.md` and the photo labels. Where the photo and the transcript disagree, the expected status is `conflict`.
- **Perturbed:** copy a transcript into the test folder and change one fact or delete the answering segments. Record exactly what changed in `visit.json`.
- **Synthetic:** write a fact sheet first, then generate the transcript (LLM) and photos (image model) from it. Commit the fact sheet and prompts; media go to `data/generated/` (gitignored) or are small enough to keep in the test folder.
- **Adversarial:** only bad photos, hedged answers, misleading small talk.
- **Voice (`v-`, kind `voice`):** a visit plus a recorded or synthesised memo listed in `voiceNotes` (raw audio, fictional content only). The speech-to-text and the memo extraction cost money once (ask first), then the eval runs from the cache. Expect what the memo adds or contradicts by the documented Fact Store rules.
- **Other checklist:** a small checklist JSON from the same blocks with `conditionalAction` and different item ids.

## Keep a held-out set
Mark at least 3 visits `"heldOut": true` in `visit.json`. Do not tune prompts on them.
