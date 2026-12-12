# Fact Store design (v0.2, implemented)

The Fact Store is the shared memory of one site visit. Every extractor writes into it; Cross-Check, the Verifier and the Item Answerer read from it.
Contracts: `contracts/topics.json` (what can be known) and `contracts/fact_store.schema.json` (record shapes).

The design follows what our data actually contains (see `docs/DATA.md`, `docs/data/`): photos and transcripts overlap on about ten topics, most photos are partly obstructed, AI photos contain garbled text, and the transcripts are full of corrections, estimates, third-party facts and a non-present speaker.

## 1. Principles

1. **Observations are separate from beliefs.** Agents write *facts*. Only code writes *claims*. A claim can always be recomputed from facts.
2. **Append-only.** A fact is never edited. A correction is a new fact that `supersedes` the old one; the Verifier can `reject` a fact. History is free.
3. **A closed vocabulary.** Facts only use topics from `contracts/topics.json`. Values are normalized when written, so comparisons are code, not prompts.
4. **Entities, not just topics.** Main roof vs. dormer, meter 1 vs. meter 2, this house vs. the neighbour's house are different entities.
5. **Every fact says how it is known**: its kind, speaker role, evidence and photo quality. The resolution rules use exactly this.
6. **Gaps are records too.** What we don't know becomes an open question with a target, not silence.

## 2. Layers

```text
            write (record_fact)                 recompute (code)
extractors ───────────────▶  FACTS  ──────────────────────────▶  CLAIMS  ──▶ Item Answerer
  (photo, transcript,      append-only,          compare + precedence        one per
   OCR, user, inspector)   verified on entry                                 entity+topic
                                ▲                                    │
                                │ answers                            │ gaps, conflicts,
                                │                                    ▼ low quality
                           Inspector / human  ◀──────────────  OPEN QUESTIONS
```

Side tables: **entities**, **speaker roles**, **item-topic map** (per checklist, built by code: section 12).

## 3. Records (summary; full shapes in the schema)

| Record | Key fields | Written by |
|---|---|---|
| Entity | `id` like `roof:dormer`, `type`, `scope` = visited_property or other_property | Extractors propose, code merges by id and alias |
| Fact | entity, topic, normalized `value`, `candidates`, `raw`, `kind`, `speakerRole`, `evidence[]`, `photoQuality[]`, `confidence`, `supersedes`, `status`, `verification`, `extractedBy` | Extractors via `record_fact`, Verifier sets status |
| Claim | entity, topic, `value`, `status` resolved/conflict/unknown/needs_human, `winner`, `factIds`, `opposing`, `rule`, `explanation` | Resolver (code) |
| Open question | entity, topic, `reason`, `target`, allowed values, candidate photos or segments, `status`, answer fact | Resolver, Cross-Check, Flags |
| Speaker role | transcript label -> consultant/homeowner/other_present/media/unknown, evidence segments | Transcript Analyst, checked by Verifier |
| Item-topic link | checklist item -> topics, entity selector, value -> part id map | Generated once per checklist, verified against it |

### Fact kinds

| Kind | Meaning | Example from our transcripts |
|---|---|---|
| `observed` | Seen in a photo | Screw fuses on a wooden board |
| `absent_observed` | Looked for and not there | No collectors on any of three roof photos |
| `measured` | Measured with a tape, tool, drone or document | "Seven forty. To their back wall." |
| `stated` | Said clearly | "The electricity contract is in my name." |
| `estimated` | A guess | "Ten, twelve metres?" |
| `hedged` | Said with "I think", "roughly" | "Four hundred watt each, I think." |
| `wish` | What the customer wants | Battery: "Fifteen." |
| `proposal` | What the consultant suggests; never answers a wish question | "I've actually put two of the fifteens in." |
| `inferred` | Concluded by code from other facts | Replacement likely, from cabinet signs |
| `announced` | Consultant says a photo is being taken | "I'll take a photo of the nameplate." |

"Not mentioned" and "not visible" are **not** facts. They leave the claim `unknown`.

## 4. The write gate: `record_fact`

The only way into the store. It rejects, with a reason the agent sees:
- unknown topic (except `other.<label>`, which is stored for review and never used for answers),
- a value that does not fit the topic's type, enum or unit,
- a kind not in the topic's `eligibleKinds` (e.g. a proposal on a wish topic),
- a kind that does not fit its evidence: `observed` and `absent_observed` need photo or OCR evidence; `stated`, `hedged`, `wish`, `proposal` and `announced` need transcript, voice-note or email evidence, or a user correction (`measured`, `estimated` and `inferred` may come from any source: a distance judged by eye on a photo is `estimated`),
- evidence pointing to a photo or segment that does not exist in this visit,
- a transcript fact without a quote, a photo fact without a file,
- a voice-note fact whose audio file is not in the visit, or without the segment indices of its speech-to-text.

Normalization happens here, in code: numbers in words ("seven forty" -> 7.40, "two oh two" -> 2.02, "sixty-six hundred" -> 6600), units, spelled IDs ("one E S Y, one one six one ..." -> `1ESY1161...`). Where a spelled character is ambiguous ("one" as 1 or I, "oh" as 0 or O) both versions go into `candidates`.

Fact ids are a hash of entity, topic, value, kind and evidence, so reruns produce identical ids and diffs between runs are meaningful.

## 5. Resolution: from facts to claims (code)

For each entity and topic, over facts that are `active`, verified, about the visited property, not `media`, not `proposal`:

1. **Correction chains first.** Within one speaker, a later fact on the same entity and topic supersedes an earlier one it disagrees with, **if the later one is at least as strong** by the precedence in step 3. A later guess ("roughly ten, I guess") does not erase an earlier measurement ("seven forty"): both stay and precedence decides. Corrections across speakers (consultant corrects homeowner) are not automatic: they go to step 3. Only the latest planner edit counts; earlier edits become `superseded`. Not on topics with `aggregate: "min"` (passage width and height): there a different value is another measurement point, and only an explicit `supersedes` replaces a value. Not on `objectId` topics (meter number, meter cabinet number) either: a different id read later by the same speaker is usually a second object (the attic meter), so it is never an automatic correction; a misread id is corrected with an explicit `supersedes`. Two ids left on one entity tie in step 4 and the question asks about a second object.
2. **Compare** with the topic's method (`contracts/topics.json` -> `compareMethods`):

   | Method | Topics (examples) | Agreement means |
   |---|---|---|
   | `exact_id` | meter number, readings, main fuse label, cabinet number | Ids: equal after normalization (a candidate reading may match); a single different character is a disagreement. Readings (numbers): integer parts within the topic tolerance (1 kWh) |
   | `enum` | tile type, heating type, hot water system | Same value (sets for multi-valued topics) |
   | `number` | distance to neighbour, pitch, collector count, passage width | Within tolerance **and** in the same checklist bucket |
   | `presence` | existing PV, solar thermal, scaffolding possible | `absent_observed` counts; "not seen" does not. On topics with `absenceIsLocal` (existing PV, solar thermal, wallbox) a photo shows only its frame: when someone states (or measures) that the system exists, the photos that did not see it rank below that statement and do not dispute it; a hedge or a guess does not get this |
   | `text` | notes, cabinet condition text, brand | The only place a model is asked |
   | `none` | wishes, timeline, ownership, DOB, §14a | Single source: correction chain and verifier only |

3. **Pick a winner** by precedence: user > measured > observed > stated by consultant > stated by homeowner > stated by other present person > estimated > hedged > inferred. Photo facts with `obstructed`, `dark`, `blur`, `reflection` or `ai_text_artifact` drop below `stated`. A wish belongs to the customer: a consultant's `wish` (repeating it, or noting it in a voice note) still counts, but ranks below every customer statement.
4. **Status:**
   - all eligible facts agree -> `resolved`;
   - they disagree and precedence decides -> `resolved`, losers listed in `opposing`. When an observer's **own strongest fact** lost and it is another source than the winner (photo vs. talk, meeting vs. voice note; an observer is each speaker, each photo file, each voice note), `crossSourceDisagreement` is set (one speaker or one photo agreeing does not hide another that disagrees; two speakers alone, or two photos alone, are not cross-source; evidence that agrees with the winner never creates a dispute; a talk guess losing to a talk measurement is not photo vs. talk; a winning `measured` fact over losers that are only `estimated` or `hedged` is no dispute either, the losers stay in `opposing` and the explanation says so) and the **item becomes `conflict` with the stronger value preselected** (`draft_for_item`: `suggested`, `alternatives`), so the planner sees and confirms it. A planner edit settles it: a claim won by `user` never has `crossSourceDisagreement`;
   - multi-valued topics: when two sources name values and share none ("a small heater under the sink" vs. a photo of a tank), the union stays the suggestion, `crossSourceDisagreement` is set and a consultant question asks to confirm. A planner edit replaces the whole set;
   - a speaker later **hedges the opposite** of their own winning `stated` fact ("No, we don't have panels." ... "I think it's still up there.") -> `needs_human`, plus a consultant question: they took it back. When a photo that shows the value or a measurement backs the winner, the claim stays `resolved` with `crossSourceDisagreement` and the explanation names the hedge. A later hedge of the same value changes nothing; a stated self-correction supersedes as before (step 1);
   - they disagree and precedence cannot decide -> `conflict`, plus an open question. On `aggregate: "min"` topics the lowest of the equally strong values wins instead (`rule: number:min:<key>`), the higher ones go to `opposing` and no question is asked; weaker values still lose by precedence, even when smaller;
   - only low-quality evidence -> `needs_human`, plus an open question;
   - no eligible fact -> `unknown`; if the checklist needs it, an open question. Talk facts whose speaker is not yet mapped to a role are not eligible (fail closed); the explanation says how many wait for their speaker.
   - personal-data topics without a `stated` fact from the right person or a planner edit -> `needs_human`. The date of birth is read by code, never by the model (`copilot.transcript.personal`, DECISIONS 2026-12-12).

The claim stores the `rule` that decided, so the UI and the Verifier can show and recheck it.

## 6. Open questions drive Cross-Check and the Inspector

Questions are created by the resolver (gaps, conflicts, low quality), by Cross-Check (ambiguous text comparisons) and by the announced-photo check. Each names entity, topic, allowed values, candidate photos or segments, and a target:

| Target | Used when |
|---|---|
| `inspector` | A photo might answer it: e.g. main fuse rating, candidate photos with the box, "cover may be closed" |
| `transcript` | A targeted search in the conversation might answer it |
| `consultant` / `homeowner` | Nobody can answer from the data: becomes a follow-up in the output |
| `planner` | A judgement call: e.g. "terraced" has no checklist option |

The Inspector answers one question at a time, into the same typed topic, or answers `unanswerable` with a reason ("cover closed"). The answer is a new fact, verified on entry, and only that entity and topic are re-resolved. Loops are capped (e.g. 2 rounds per question).

## 7. Verifier invariants

The Verifier never trusts the writer; it recomputes. On every fact:

- **Confidence** is capped by how sure the speaker was: `hedged` at 0.45 (a lone hedge stays below the resolver's 0.5 minimum, so `needs_human`), `estimated` at 0.6. Two independent sources together still fill the item.
- **Quote** appears verbatim in the cited segments (contiguous existing segments; case, whitespace, Unicode compatibility forms (NFKC), curly quotes and dash variants ignored; whole words and whole numbers only ("5 kWp" never inside "6,5 kWp"); `fusion/quotes.py`, the same check grounding runs, so a quote accepted here is never dropped there), of the meeting transcript or of the voice note's speech-to-text; otherwise reject. Voice-note segments are addressed by (file, index) and their speaker is the consultant.
- **Speaker role** recorded on the fact matches the speaker map for the cited segment.
- **Number round-trip:** the normalized value can be re-derived from the quote ("seven forty" really gives 7.40).
- **Correction order:** a superseding fact is later in time than the fact it replaces, and both are talk facts of the same speaker: talk never supersedes a photo fact (or the reverse); precedence decides. A fact is `superseded` exactly while an active fact corrects it: if the correction is rejected later (by a reviewer or after the speaker map changed), the corrected fact counts again.
- **Photo** file exists in the visit; region inside the image; confidence capped by `photoQuality`.
- **Digits from photos** (meter numbers, readings, fuse labels) agree with an OCR pass; otherwise `needs_human`.
- **Scope:** facts about `other_property` entities or from `media` speakers are never linked to a claim. Talk facts from a speaker with no role yet wait until the Transcript Analyst maps it.

On every claim and answer:

- Re-running resolution gives the same value and status (deterministic).
- A `filled` answer has at least one eligible, verified fact; signatures have none; personal data only from `stated`.
- An unresolved conflict forces item status `conflict`.
- Every part id in an answer exists in the checklist (via the item-topic map).

## 8. Storage and indexes

- **In memory** during a run: `FactStore` in `backend/src/copilot/fusion/store.py`, Pydantic models in `models.py`, the resolver in `resolve.py` (section 12).
- **Snapshot per run** under `out/runs/<visit>/<timestamp>/fact_store.json`, matching `contracts/fact_store.schema.json`. This is what the evidence UI, the eval and debugging read.
- **Indexes:** by (entity, topic) for resolution; by segment and by photo for the evidence pane and the Verifier; by checklist item via the item-topic map.
- SQLite is not needed for the hackathon.

## 9. Worked examples from our data

**Tile type, transcript 1.** Homeowner: "They're beaver tails, I think." (`hedged`, homeowner). Consultant: "No, those aren't beaver tails." Tile close-up photo: Frankfurt pan (`observed`). Resolution: photo outranks a hedge -> `frankfurt_pan`, resolved, homeowner fact in `opposing`, conflict flag shown to the planner.

**Meter reading, transcript 3 paired with meter photo.** Talk: "48,213" (`stated`). Photo: 48312.7 (`observed`, OCR agrees). `exact_id` compare: different digits -> not "close enough". Photo wins on precedence but the mismatch is flagged; if OCR disagreed with the photo reading, the claim becomes `needs_human`.

**Existing PV, transcript 2.** Wife: "No, nothing." Then the balcony kit comes up and she agrees. Within-speaker correction supersedes "no". A meter photo with 2.8.0 = 112 kWh is independent `observed` evidence for `pv_existing.present = true`.

**Neighbour distance, transcripts 2 and 3.** Guess "Ten, twelve metres?" (`estimated`) vs. "Seven forty" (`measured`): measured wins and the bucket moves from 10-20 m to 5-10 m. In transcript 3, 3.60 m measured -> `<5 m` and the `outdoor_unit_close_to_neighbour` flag.

**Testimonial video, transcript 2.** Speaker 4 is mapped to `media`. Its "terraced house, boiler in the attic" facts are stored but never eligible.

**Main fuse behind a cover.** Photo shows a closed box (`scb.cover_closed = true`), no rating readable. Claim `unknown` -> open question to the Inspector -> `unanswerable: cover closed` -> follow-up to the consultant, flag `main_fuse_unknown`.

**Announced but missing photo.** Transcript 1 announces a nameplate photo; no photo is classified as `heating_nameplate`. -> open question `announced_photo_missing` -> specific missing-photo flag: "The consultant photographed the nameplate (at 14:20) but the photo is not in the upload."

## 10. What is code and what is a model

| Part | Code | Model |
|---|---|---|
| `record_fact` gate, normalization, ids | yes | |
| Resolution, precedence, buckets, statuses | yes | |
| `text` comparisons | | yes, small structured call |
| Writing facts from photos and talk | | yes (extractors) |
| Answering open questions | | yes (Inspector, transcript search) |
| Verifier invariants | yes | never |

## 11. Tests (implemented in `backend/tests/test_fact_store*.py`)

- Topic catalog loads; every enum topic has values; every `flags` id has a rule in the flag rules (task C5) and a row in the `docs/DOMAIN.md` flag table.
- `record_fact` rejects each invalid case in section 4.
- Normalizer: the number-in-words and spelled-ID cases quoted in `docs/data/TRANSCRIPT_DIGESTS.md`.
- Resolver: one unit test per worked example in section 9, written as plain fact lists without any model call.

## 12. Implementation (`backend/src/copilot/fusion/`)

How to call it from a stage: `.claude/skills/fact-store/SKILL.md`. Choices and rejected alternatives: `docs/DECISIONS.md` (2026-12-11, Fact Store implementation). Research note: `docs/research/fact-store.md`.

| Module | Role |
|---|---|
| `models.py` | Pydantic mirror of `contracts/fact_store.schema.json` (camelCase JSON, snake_case Python). `FactIn` is what extractors pass in; `WriteResult` is what they get back |
| `topics.py` | Loads `contracts/topics.json`; buckets (`bucket_of`), default entity `<type>:main`; `aggregate` (only `min`, only on single-valued number topics, refused otherwise at load); `photo_category_keys()` from `contracts/photo_categories.json` |
| `context.py` | `VisitContext`: segments, voice-note segments per audio file, photo files, photo categories (from triage, checked by `set_photo_categories` against `contracts/photo_categories.json`); builders from transcript files or a test-case `visit.json` (`voiceNotes: [{audio, transcript}]`) |
| `quotes.py` | The one verbatim quote check (`find_verbatim`, `check_quote`), shared by the Fact Store verifier and the grounding verifier |
| `normalize.py` | Numbers in words with unit-aware pair readings, spelled ids with I/1 and O/0 candidates, dates; ranges from option texts (`parse_band`, `pick_band`) |
| `gate.py` | Write gate (section 4): topic, kind, entity type, value type and unit, evidence existence. Refused facts are not stored |
| `verify.py` | Fact invariants (section 7): verbatim quote, speaker role, value round-trip from the quote, correction order, confidence cap by photo quality. Failing facts are stored as `rejected` |
| `compare.py` | Compare methods (section 5 table) |
| `resolve.py` | Correction chains, precedence, clusters of agreeing facts, claim statuses and open questions. Pure and deterministic |
| `store.py` | `FactStore`: entities, speakers, `record_fact`, `resolve`/`claim`/`claims`, questions (`ask`, `answer_question`, `mark_unanswerable` with escalation to the consultant), `snapshot`/`save`/`load` |
| `items.py` | `ItemTopicMap` (`data/catalog/item_topic_map.json`: `links` and product `scopes`), `draft(store, item_id)` (a declined product gives a suggested `not_applicable`, else `draft_for_item`) and `draft_for_item` -> part ids, status, fact ids for the Item Answerer |
| `mapping.py` | Builds an `ItemTopicMap` for any checklist: `flatten_checklist`, title hints (`data/catalog/item_topic_hints.json`), option value maps read from the option texts, product scope from block and segment names, an optional proposer whose output is validated |

Behaviour worth knowing:
- **Ids are deterministic**: fact ids hash entity, topic, value, kind and evidence; question ids hash entity, topic, reason and target. Reruns diff cleanly.
- **Within-speaker corrections** are applied automatically only when the later statement disagrees and is at least as strong; agreeing repeats corroborate.
- **Clusters**: eligible facts are sorted by precedence and grouped by agreement. The strongest cluster wins; a tie in precedence between the two strongest clusters is a `conflict`. Confidence combines independent sources in the winning cluster and is lowered when there is opposition.
- **`needs_human`** when: only low-quality photo evidence; digits read from a photo without an agreeing OCR fact or second source (`ResolveSettings.require_ocr_for_photo_digits`); personal data not stated by the customer side.
- **Multi-valued topics** (`cardinality: multi`) resolve to the union of observed values; `absent_observed` values are reported in the explanation. Sources that name values without any overlap set `crossSourceDisagreement`; a planner edit replaces the set (`rule: multi:user`).
- **Questions**: unknown required topics -> `missing` (target inspector if a photo can show it, else transcript, else consultant); ties -> `conflict`; ambiguous spelled ids -> `ambiguous_id`; announced but missing photos -> `announced_photo_missing` (needs `photo_categories`). Asked in the conversation but not given (the date of birth: "I'd rather send it by email") -> `not_given` to the homeowner, written by the date-of-birth reader (`copilot.transcript.personal`); it makes the item `needs_human` with its note instead of `missing` (`items.not_given`) and is answered when the topic resolves (a planner edit). After `max_question_rounds` or `mark_unanswerable`, a consultant follow-up is created and the original is not reopened.
- **Item drafts**: catch-all Freetext items (`partialFill`) fill from their settled parts and list the rest in `unsure`; conditional items (`onlyIf`) are suggested `not_applicable` when the condition is false and never filled while it is unknown. conflict > needs_human > filled (at least one of the item's topics resolved) > missing. A disputed claim (resolved with `crossSourceDisagreement`) gives `conflict` with `suggested=True`, the stronger side in `part_ids` and the other side in `alternatives`; a tie gives `conflict` with no suggestion. A resolved value with no checklist option (e.g. `terraced`, `combi_boiler`) gives `needs_human` with `unmappedValues`, never a forced option. A **Freetext** item with several claims is `filled` when one is resolved even if another is `needs_human`: the unsettled ones leave `claims`/`fact_ids` and are listed in `unsure` (`{topic, entity, value, candidates, confidence, factIds, why}`) to be mentioned only as unconfirmed ("a hundred and sixty litres, I think" on the hot water item); Radio and Checkbox items stay `needs_human`, and a conflict on any part keeps the item a `conflict`. **Conditional items** (`ItemTopicLink.onlyIf` `{topic, equals}`, from the hint): condition resolved to another value -> suggested `not_applicable` with the condition's facts as evidence; not settled -> never `filled` (`needs_human` if the item's topics have values, else `missing`); `required_topics(items, store)` drops the item's topics once the condition is false. `Signature`, `Title`, `Description` and `Image` items are never drafted from facts. Fact evidence of type `ocr` appears as `photo` evidence in the FilledChecklist.
- **Hardening from the review (2026-12-11)**: `user` evidence only through `record_user_correction`; the speaker is taken from the segment that holds the quote (a quote spanning two speakers is rejected); changing the speaker map re-verifies facts; order comes from segment time and quote position, never from an extractor's `time`; `supersedes` must stay on the same entity, topic and speaker, and is undone if the correcting fact is rejected; photo digits need two independent readings (a separate OCR fact, a vision read, talk or user); a resolved claim below `min_confidence` (0.5) becomes `needs_human`; `absent_observed` on number or text topics gives `unknown`; photo files fail closed without a photo list. Regression tests: `backend/tests/test_fact_store.py`, section "review regressions".
- **Schema additions in v0.2** (additive): `Claim.superseded`, `Claim.crossSourceDisagreement`, `Claim.candidates`, `OpenQuestion.rounds`, `OpenQuestion.note`, `Evidence.note`, `ItemTopicLink.path/itemType/title`, snapshot `requiredTopics`.
- **Product scope (2026-12-11)**: `customer.wants_pv` and `customer.wants_heat_pump` (kinds `wish` and `stated` only: the consultant's proposal never counts). When one resolves to `false`, every item the map scopes to that product is drafted `not_applicable` with `suggested=True` and the customer's fact as evidence, and `required_topics(items, store)` leaves those items out, so `store.set_required_topics(...)` drops their `missing` questions. Unknown scope changes nothing. Caveat: scope comes from section names, so the meter cabinet and building sections of the PV block count as PV.
- **Any checklist (2026-12-11)**: `scripts/build_item_topic_map.py` calls `mapping.build_item_topic_map`. Items are matched to hints by normalized title (exact, a 25+ character prefix, or a close ratio of 0.88 or more); short titles must match exactly. Option value maps come from the option texts: Yes/Ja and No/Nein for booleans, ranges such as `< 3 m`, `3-8 m`, `more than 8 m` for numbers (a measured value is placed in the checklist's own ranges at draft time, closed ranges winning at the edges), enum values by their words. A hint's `valueMap` only overrides what the texts cannot say. Items with no hint go to the optional `proposer(item, catalog)`; its topics and value map are validated and dropped if wrong. Without a proposer they stay unmapped and are listed in the report. The model proposer is not wired yet (`copilot.llm` has only `vision_json` so far); `proposal_prompt` already builds its prompt.
- **Photo categories (2026-12-11)**: `contracts/photo_categories.json` is the only category vocabulary. `evidence.photo_announced` uses the same names (all but `other`), the photo catalog uses them, and triage must set them through `ctx.set_photo_categories`.
- **Second review (2026-12-12)**: the kind must fit the evidence (a talk fact labelled `observed` used to outrank every statement); `supersedes` only within one speaker's talk; a consultant's `wish` ranks below the customer's; a planner edit fills personal data; `hedged`/`estimated` confidence caps; free text that adds a negation ("not in the basement") no longer agrees by substring; an announced photo only counts from an eligible speaker (mapped, not `media`); a rejected correction gives the corrected fact back; `reject_fact` followed by a speaker change no longer crashes; a unit word inside a value is read ("seventy centimetres" -> 0.7 m in an m topic); the number round-trip rescales only by a real unit conversion into the topic's unit (a pitch of 4 no longer passes for "forty degrees"); merging entities (`add_entity(id, aliases=[...])`) moves facts recorded under an alias to the merged entity and refuses merges across types or scopes; on multi-valued topics the extractor marks a replacement with `supersedes` (the resolver cannot tell a replacement from an addition); on multi-valued topics each value needs `min_confidence` from independent sources (a lone hedge is a candidate with a question, not an answer); a fact recorded again after an entity merge is a duplicate of the moved fact; text containment is by whole words, and negations include `cannot`, `neither`/`nor` and any `n't` word, so "uninsulated" disagrees with "insulated"; rejecting the middle step of a correction chain keeps the first value taken back (a rejected step passes the correction through); a unit word with no number right before it, or "meters" after a number word, is refused instead of read in the topic's unit (a stray unit at the topic's own scale is kept, "Sixty-six hundred. Kilowatt hours." on a kWh topic, unless another number follows it, as in "a metre twenty" or "Metre. Ninety.", or it is "meter(s)" after a number word, as in "two meters in here"); MWh and Wh convert to kWh, and the round-trip rescales only by units the quote names; one speaker is one source even when a fact also cites a photo; an alias already merged elsewhere is refused and answered questions follow a merge, under the id the merged entity gives them (one question, not two, at its furthest status); "48,213 MWh" reads as 48.213 MWh; fillers, brackets and "point" between a unit and its second number are refused like "a metre twenty"; the noun "meter" does not count as a unit the quote names; watts convert to kWp; a unit abbreviation right before digits ("kWh 48213") is a label; a number said with its own unit verifies only through that unit ("seventy centimetres" no longer verifies 70 m), and the unit binds to its own number, not to the whole clause ("About three from the neighbour and the unit is 9 kW" verifies 3 m; "Seventy. Centimetres." binds across the pause; a range or pair shares the unit after it ("70-80 cm", "3x4 m", "between seventy and eighty centimetres"), a bare "and" does not; numbers with square or cubic metres or percent are never readings, nor numbers with a unit on a year or count topic); a consultant's different note of the customer's wish raises a consultant question; several measurement points of one passage (transcript 3: the beam on the stairs at 185 cm, then the door at 198 cm) resolve to the lowest on topics with `aggregate: "min"` (`hp_indoor.passage_width_cm`, `hp_indoor.passage_height_cm`) instead of the later value replacing the earlier as a correction; among equally strong facts the lowest wins without a conflict and the higher points are in `opposing` without lowering the confidence; weaker facts still lose by precedence (a customer's guess of 60 never beats a measured 71); a real correction on such a topic needs `supersedes`. Regression tests: `backend/tests/test_fact_store_rules.py`.
- **Taken-back numbers (2026-12-12)**: the round-trip ignores a number right after "not" and the numbers before the last correction cue ("no," "sorry", "I mean", "correction") that a number follows: "Thirty-five degrees. Not forty." no longer verifies 40, "two thousand, sorry, ... 2005" no longer 2000.
- **Second objects of one kind (2026-12-12)**: a house can have two meters (transcript 1: the main meter and the attic flat's, #151 and #155; transcript 2: the main meter and the mother's, #118 and #121) or two hot-water tanks (transcript 2, #154: a 300 l solar tank and the boiler's 200 l). Each object is its own entity (`meter:attic`, `hot_water:boiler`; `store.add_entity(id, label=...)`, or just the `entity` of the first fact); `<type>:main` is the main one, which single-entity items read ("Meter number" reads `meter:main`; "If meters are merged: both meter numbers" reads every meter entity via `entitySelector: all meter`). On `objectId` topics (meter and meter cabinet numbers; readings and the fuse keep the correction chain) the correction chain never drops a different id from the same speaker: two meter numbers on `meter:main` are a `conflict` (`rule: exact_id:tie:...`) whose explanation and question say "is there a second meter? If so, record it as its own entity (e.g. meter:attic)" (not for two reads of one photo file, which can only be a misread); the question goes to the consultant when one speaker read both ids at the tied rank (a photo of both meters would tie again), otherwise by the usual tie rule. A misread id is corrected with `supersedes`. Other topics keep the same-speaker correction chain, so a second tank's volume recorded on `hot_water:main` still replaces the first: the extractor has to put it on its own entity (skill `fact-store`). Regression tests: `backend/tests/test_fact_store_second_objects.py`.
- **Open work**: an LLM `text_judge` for `text` topics (via `copilot.llm`); deciding which entities to merge (`add_entity(..., aliases=...)` works, but no extractor proposes merges yet); ranges and lower bounds ("ten, twelve metres", "at least 6"); number agreement uses the topic's buckets from the example checklist instead of the active checklist's ranges.
