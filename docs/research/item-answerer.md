# Stage 7 Item Answerer (task C4): research and plan

Status: research done 2026-12-12 12:15–13:30, no code written. Skill: `seek-for-best`. Implementation is approved; this
document ends with the plan. No paid calls were made. Spike scripts ran in a scratch folder outside the repo, using a
copy of the LLM cache and no API key.

## 1. Target

**One sentence.** From the Fact Store's claims (stage 6), the item-topic map and the slot results (stage 3), produce
one `ItemAnswer` per fillable checklist item: Radio, Checkbox, Freetext and the re-checked Image items. Each answer
carries its value, status, confidence, evidence, conflict alternatives and an explicit unknown. The answers go to the
grounding verifier (stage 8) and then to checklist assembly (stage 9).

- Task: `docs/TASKS.md` C4. Part 1 is choice items from `draft_for_item` in code, with the model only for Freetext
  wording and items without topics. Part 2 is the re-check of required photo slots against resolved facts: a slot for
  a system the house does not have becomes `not_applicable`, with the fact as evidence.
- Contracts touched: `contracts/filled_checklist.schema.json` (`ItemAnswer`, `alternatives`; no change needed),
  `contracts/fact_store.schema.json` (read only), `contracts/photo_categories.json` (one additive field, step 2).
- Pipeline position: today `NOT_IMPLEMENTED` in `backend/src/copilot/pipeline.py` lists `item_answering`.
  `answer_and_check` builds only Image answers from `slots.image_answers`.

**Success criteria (numbers).**

| Criterion | Target |
|---|---|
| Inventions (eval: at-risk item comes back `filled`, or `mustNotFill` with a value) | **0** on all 10 visits |
| Evidence validity (eval) | 100% (today 205/205) |
| Status right, of answered Radio/Checkbox/Freetext items | ≥ 90% |
| Choice right (exact `partIds`), of answered | ≥ 90% |
| Coverage of scored Radio/Checkbox/Freetext items, once the C2 text cache exists | ≥ 60% (today 0 of 158) |
| Conflict recall | 2/2 (p-001 tile, the second conflict key) once C2 facts exist |
| c-002 "Required photo missing: solar thermal" | gone, item `not_applicable` with photo evidence |
| x-001 (other checklist), reworded items mapped to the right topics | ≥ 10 of 14, 0 wrong (step 3) |
| Model cost of C4 per visit (example checklist) | **$0** (no call) |
| Latency | < 0.1 s per visit (code only) |
| Offline | yes; the optional proposer (step 3) is cache-first |

**Constraints.** About 3 hours of agent work before the 20:00 freeze. Shared budget ($75; machine share $15). Windows,
CPU only. AGENTS.md rules 1–9: flag, never invent; evidence for every answer; conflicts shown; signatures empty;
personal data only from an explicit source; answers only from claims (`draft_for_item`); no hardcoded ids.

## 2. What exists (read in full)

- `fusion/items.py`: `ItemTopicMap.draft(store, item_id)` already does the hard logic.
  - A declined product gives a suggested `not_applicable`.
  - `onlyIf` false gives a suggested `not_applicable`. An unsettled `onlyIf` is never `filled`.
  - Status order: conflict > needs_human > filled > missing.
  - Disputed claims give `conflict` + `suggested` + `alternatives` `{topic, entity, source, factIds, value}`.
  - `partialFill` Freetext keeps settled parts and puts the rest in `unsure`.
  - Values with no option go to `unmapped_values`, which gives `needs_human`.
  - Signature, Title, Description and Image items are never drafted.
  - **Gaps C4 must close.** `draft.claims` also holds `unknown` claims with value `None`, so a renderer must skip
    them. A tie (`claim.status == "conflict"`) has **no** alternatives (`alternatives_for` only covers disputed
    resolved claims). The draft has no text and no output evidence.
- `fusion/mapping.py`: `build_item_topic_map(items, proposer=None)`.
  - Title hints (`data/catalog/item_topic_hints.json`): exact title, a 25+ character prefix, or similarity ≥ 0.88.
  - Options read from texts (Yes/No, ranges, enum words).
  - `_link` + `validate` check every link in code.
  - `Proposer = Callable[[item, catalog], dict | None]` exists but is never wired; `proposal_prompt` is ready.
- `flags/rules.py`: `claim_evidence(store, claims)` already turns fact evidence into output evidence (OCR becomes
  photo, a photo note gets `"<label>: <value>"`). C4 reuses the same idea, split into winner vs losing side.
- `photos/slots.py`: `SlotResult.status` is one of filled, missing, needs_human, not_applicable. `image_answers`
  takes evidence only from placements. `flags_and_followups` flags `missing` required parts.
  `drop_unseen_registers` is the precedent for "after stage 4, change a slot".
- `pipeline.answer_and_check` is **code only** and is rerun by `copilot.refine` after every planner edit (with
  corrected store facts). C4's code part therefore belongs inside it; planner corrections then reach items for free.
- `grounding/verifier.py` checks C4 output. What it demands:
  - transcript / voice-note evidence with **contiguous** 0-based `segments` and a quote found as whole words (it is
    rewritten to the exact span and `time`);
  - photo `file` = plain file name of the visit;
  - Radio exactly 1 valid option, Checkbox ≥ 1 (labels rebuilt from the checklist);
  - Freetext non-empty `text`;
  - `filled`/`conflict` with no evidence left → `missing`;
  - personal-data titles without an explicit source on every side → `needs_human`;
  - a `conflict` with an `alternatives` key that ends up empty → `needs_human`;
  - `filled` with confidence < 0.5 → `needs_human`;
  - `missing`/`not_applicable` lose value and confidence (Image keeps its slots).
- `checklist/engine.py`: runs after grounding. A filled Radio can now **hide** items through `conditionalAction`
  (x-001: "Solar thermal collectors on the roof?" → No hides the collector photo item). Signatures are always
  `needs_human`. A required `missing` item gets a follow-up.
- `llm/client.py` (PR #61, merged 12:14): `LLM.text_json(*, stage, prompt, payload, schema, max_output_tokens=None,
  cache_only=False) -> LLMResult[T]`. Order: cache, then `cache_only` refusal (`BudgetExceeded`), then config check
  (`LLMConfigError` when `COPILOT_TEXT_MODEL` is empty), then budget, then OpenAI. A failure raises `LLMTextError`.
- PR #59 (draft, A4b) adds `grounding/graph.py` + `verify_facts(store, item_map)`, run **between extraction and C4**.
  It rejects impossible facts and emits domain-consistency flags. It says "C4 retains ownership of ItemAnswers and
  unsure/partial-fill logic". No overlap: #59 writes flags and fact rejections, C4 writes answers. C4 must run after it.
- Eval (`eval/run_eval.py`, `eval/README.md`): 62 of 307 scored items answered (Image only).
  - **Choice/freetext: 0 of 158 answered.**
  - The LLM cache (main checkout, `.cache/llm`, 483 log lines) has **no text calls**: stages are triage, inspect,
    inspect_digits, panel_check, slot_check.
  - `COPILOT_TEXT_MODEL` and the text prices are **empty** in the main `.env`. So in every cache-only eval today,
    stage 5 transcript facts produce nothing.

**Answer keys (data, 10 visits).** The scored items are:

| Type | Statuses |
|---|---|
| Radio | 86 filled, 2 conflict, 6 missing, 1 needs_human |
| Checkbox | 7 filled |
| Freetext | 52 filled, 4 needs_human, 2 missing |
| Signature | 64 needs_human |

All 52 Freetext keys use `textContains` needles that are **the plain values**: `"71"`, `"300"`, `"1ESY1161204937"`,
`"hall"`, `"stairs"`, `"1946"`, `"wallbox"`, `"45"`. None needs wording beyond the value.

**Example checklist (`data/catalog/item_topic_map.json`).** 37 of 39 Radio/Checkbox/Freetext items have a topic link.
The two without one are the "Photo quality check" checkboxes, which are `mustNotFill` in a-001. **x-001** (reworded
checklist) maps 0 of its 14 fillable items.

## 3. How it can fail on our data

| Failure | Example (our data) | Cost | Guard |
|---|---|---|---|
| Presence resolved `False` from photos only | a-001: one street photo `qonin4` says no PV, no solar thermal | wrong `not_applicable` | Already guarded by the store: a lone photo gives `needs_human` at 0.6 (spike). Re-check only on `resolved`, not disputed. Suggested N/A with a note asking to confirm |
| Wrong "No solar thermal" inferred from a PV answer | TASKS row cites "No, nothing here" (#229), but that answer is about **PV** (#228 asks about PV and balcony modules). c-002's solar thermal `False` comes from 2 roof photos | wrong evidence | Evidence comes only from the facts behind `solar_thermal.present`, never from keyword search |
| Unknown claims rendered as text | `draft.claims` for "More information about the hot water" = `[storage_tank, None, None]` | "None" in text | Render only `resolved` claims with a value |
| Tie conflict with no alternatives | c-002 tile type: `conflict`, value `None` | grounding turns it into `needs_human` silently | C4 builds alternatives for ties from the claim's facts, grouped by source and value |
| Multi-valued topic on a Radio | `hot_water.system = [storage_tank, instantaneous]` on a single-choice item | grounding: "Radio has 2 options" → needs_human | C4 sends it to `needs_human` with a note before grounding |
| Freetext digits changed by a model | "1ESY1161204937" reworded or reformatted | wrong meter number marked `filled`: the worst error | No model wording (section 5). Template text is the claim value itself |
| Fuzzy title match picks a sibling | x-001 "Where is the electricity meter?" → "Apply for a meter?"; "Should a second meter be applied for?" → "Meter number" (spike, section 6) | wrong topic, wrong answer | No fuzzy matching. Model picks from a closed hint list, then code validates |
| Talk not analysed = "missing" | cache-only eval: stage 5 yields nothing; every talk item would become `missing` | eval reads "wrong", and the product claims nobody said it | Items whose topics can only come from an unanalysed source are left out (as today), not `missing` |
| Personal data | DOB stated by the wife, not the caller (c-002 #314) | privacy breach | Facts only from C2 (which today withholds personal topics); grounding re-checks |
| Spelled meter ids | "one E S Y …" | C2 refuses ids not verbatim in the quote (`analyst._locally_supported`) | C4 can only answer what C2 records: risk for 18 meter-number keys (section 8) |
| Second object | two meter numbers on `meter:main` = conflict | conflict on "Meter number" | Shown as conflict with both sides (rule 3) |
| Hidden item answered | x-001 collector photos after Radio "No" | — | Assembly hides it after grounding; nothing to do in C4 |

Error cost: a wrong `filled` (above all a meter number, DOB or option) is worse than `needs_human`. `needs_human`
carries no value. Candidate values go into `note` and `evidence`, never into `value`, so `mustNotFill` keys stay safe.

## 4. Search: tools and approaches

| Candidate | What it does | Reported accuracy (source) | License | Maintained | Windows/CPU | Weight | Known problems | Verdict |
|---|---|---|---|---|---|---|---|---|
| Plain code over `draft_for_item` | Claims → option ids, status, alternatives | Spike: c-001 + c-002, 0 inventions, 7 of 12 non-missing drafts status-right on photo facts only (section 6) | ours | — | yes | none | needs C2 facts for coverage | **use** |
| Code templates for Freetext | Claim values + units as text | Covers all 52 `textContains` keys by construction (needles are values) | ours | — | yes | none | plain wording | **use** |
| OpenAI `text_json` Freetext wording (one call per segment) | Nicer sentences | none measured. Risk: digits or units changed, and the verifier checks quotes, not text | — | — | API | — | cost, nondeterminism | **reject now** (section 5) |
| Title fuzzy matching (difflib / rapidfuzz token-set) | Reworded title → hint | Spike on x-001: right top-1 for 9 of 14, **wrong for 5** | MIT | yes | yes | tiny | confuses sibling meter items | **reject** (wrong answers, and the team rejected fuzzy matching for slots on 2026-12-12) |
| LLM schema/ontology matching, free-form topics | Item → topic keys | Literature: top-1 ≈ 61–68% on hard medical schema matching (Matchmaker, ConStruM); quality depends on how much context the prompt gets | — | — | API | — | hallucinated mappings (OAEI-LLM) | use only in **closed-set** form + code validation |
| **LLM closed-set hint choice** (one call per segment with unmapped items) | Pick a known hint title or `none`; code builds the link | Not measured (needs ~4 paid calls on x-001). Expected higher than free-form, because the 37 hints are near-paraphrases | — | — | API | — | text model not configured yet | **use, step 3** (cut first) |
| Google LangExtract | Grounded LLM extraction with source spans | Thoughtworks Radar "trial"; no benchmark for our task | Apache-2.0 | 2025 | yes | medium | an extractor, not an answerer; C2 already extracts | not needed |
| Instructor / Pydantic AI | Typed LLM outputs with retries | — | MIT | yes | yes | small | `llm/` already does structured outputs | not needed (rule 9) |

Structured outputs: in strict mode every object needs `additionalProperties: false`, so a free-form dict cannot be
expressed. The proposer schema therefore uses a list of `{itemId, hint}` pairs, not a `valueMap` dict.

## 5. Model-call gate

| Sub-problem | Rung | Why |
|---|---|---|
| Radio/Checkbox from claims | 1, code | `draft_for_item` already gives part ids and status; deterministic and unit-tested |
| Freetext text | 1, code | Keys need values, not prose. A model could only add risk: digits, units, "not confirmed" dropped. The verifier cannot check generated text against facts. The `unsure` rule ("mention only as unconfirmed") is easier to enforce in a template |
| Evidence | 1, code | From fact evidence, already verified on entry and checked again by stage 8 |
| Slot re-check | 1, code | Rule on a resolved presence claim |
| Items without topics on another checklist | 3, OpenAI text | Code (fuzzy) picked a wrong sibling item 5 times in 14 (spike); the meaning of "Should a second meter be applied for?" needs language understanding |

**The one model call, written down as the skill asks:**

- **Why code is not enough:** the x-001 spike (section 6). Fuzzy matching gives 5 wrong of 14, and every wrong match
  becomes a wrong answer.
- **Exactly what it does:** one call per checklist segment that has fillable items with no title hint.
  - Input: the segment's unmapped items (id, type, title, description, option texts) and the hint list (title +
    topics + item type, about 37 entries).
  - Output schema: `{"items": [{"itemId": str, "hint": <enum of hint titles> | "none"}]}`.
  - The model never writes topics, values or option maps. Code reuses the chosen hint (topics, `entitySelector`,
    `onlyIf`, `partialFill`, explicit value map) and maps options from their texts (`option_value_map`).
- **Checks by code:**
  - `itemId` must be in the segment;
  - item type must equal the hint's original item type (from `item_topic_map.json` `itemType`);
  - `_link` + `ItemTopicMap.validate` (topics exist; for Radio/Checkbox at least one option maps);
  - an invalid choice is dropped and listed in `run.json` warnings, and the item stays unmapped.
- **Cost:** about 1.5k input + 0.3k output tokens (plus reasoning) per call. The text model is not decided yet
  (STATUS "Text model open").

  | Text model price class | Per call | x-001 (4 segments) | Example checklist |
  |---|---|---|---|
  | luna class ($0.20 / $1.20 per M) | ≈ $0.001 | ≈ $0.005 | 2 calls (the "Photo quality check" segments): ≈ $0.002 |
  | sol class ($5 / $30 per M) | ≈ $0.02–0.04 | ≈ $0.15 | ≈ $0.08 |

  These are **guesses**. Calls are cached per checklist (the payload holds no visit data), so each checklist pays
  once and every rerun and eval run is $0.
- **Fallback:** `cache_only` refusal (`BudgetExceeded`), `LLMConfigError` (no text model), `LLMTextError`, or
  `"none"` all leave the item unmapped. It is then left out, or `missing` when its sources were analysed. Never
  guessed.

**Freetext wording call: recommend not building it.** It would cost one call per segment per visit (≈ 9 × 10 visits
for the eval). It does not change any eval number, and it adds a failure mode the verifier cannot catch. If the team
still wants nicer sentences after the freeze, add it behind a flag that keeps the template text whenever a number or
id in the model text is not in the claim values.

## 6. Spikes on our data ($0)

Setup:
- Worktree code on `main` at `df7df3d`.
- Copy of the main LLM cache, model names from `.env`, **empty API key**.
- `run_visit(mode="cascade", max_usd=0)`, so photo facts come from the cache and transcript facts are skipped.
- Then `item_map.draft(store, id)` for every linked item, compared with `expected.json`.

**Drafts vs keys (photo facts only).** "Non-missing" counts drafts that are not `missing`.

| Visit | Scored choice/freetext | Non-missing drafts | Status right | Choice right | Inventions |
|---|---|---|---|---|---|
| c-002 | 24 | 8 | 5 | 4 | 0 |
| c-001 | 12 | 4 | 3 | 2 | 0 |

Misses and what they show:
- Tile type is a photo-vs-photo **tie** (`conflict`, no alternatives today), where the key expects filled.
- Distance is `needs_human` from a photo estimate (8 m and 3 m); the key expects the measured talk value.
- Property type is `needs_human` in c-002.
- "How is hot water supplied?" gets `storage_tank` only; the key expects talk-side values too.
- So most remaining errors need C2 facts. C4 only renders them.

**Presence claims for the slot re-check.**

| Visit | `solar_thermal.present` | Evidence | Required solar thermal slot today | After re-check |
|---|---|---|---|---|
| c-002 | resolved False, 0.98 | 2 roof photos `absent_observed` | missing + flag | **not_applicable**, 2 photos as evidence, flag dropped (not in key) |
| s-002 | resolved False, 0.97 | 3 photos | missing + flag | not_applicable (not in key) |
| a-001 | needs_human False, 0.6 | 1 street photo | missing (key: missing) | unchanged ✔ |
| c-003 | resolved True | 2 collector photos | filled | unchanged ✔ |
| s-001 | unknown | — | missing | unchanged ✔ |

So the Fact Store's precedence already blocks the a-001 single-photo trap; the re-check needs no extra guard.
`pv_existing.present` behaves the same, which is what the optional 2.8.0 extension in step 2 would use.

**x-001 title matching (difflib ratio + word overlap against the 37 hint titles).** Right for 9 of 14. Wrong:
- "Where is the electricity meter?" → "Apply for a meter?"
- "Does the meter have to be swapped?" → "Meter location"
- "Should a second meter be applied for?" → "Meter number"
- "Notes on the hot water" → "How is hot water supplied?"
- "Narrowest and lowest point …" was right only by luck (0.35).

This is why fuzzy matching is rejected and the closed-set model choice is proposed.

## 7. Design

| Option | Rung | Expected accuracy | Cost per visit | Effort | Deterministic | Risks |
|---|---|---|---|---|---|---|
| A. Code answerer + code Freetext templates + slot re-check | code | Answers exactly what the store resolved (spike: 0 inventions). Coverage bounded by C2 | $0 | ~2 h | yes | x-001 items stay unmapped |
| **B. A + closed-set hint proposer for unmapped items** | code + 1 cached text call per segment of a new checklist | A, plus x-001 coverage (unmeasured until approved) | $0 on known checklists; ≈ $0.005–0.15 once per new checklist | ~2.75 h | yes after cache | text model not configured; a wrong hint choice gives wrong topics (mitigated by type and option validation) |
| C. B + LLM Freetext wording per segment | + up to 9 calls/visit | no eval gain | ≈ $0.01–0.3/visit | +1 h | no | changed digits, nondeterminism |

**Choice: B.** Build A first (steps 1–2), then the proposer (step 3); cut step 3 first if time runs short.

### Data flow

```text
stage 6 done (store resolved, #59 verify_facts done)
        │
answer_and_check(...)                                  # code only, rerun by refine
  ├─ apply_planner_photos(slot_results, user_answers)
  ├─ answering.recheck_slots(slot_results, store)      # NEW: required slot for an absent system -> not_applicable
  ├─ slots.image_answers + flags_and_followups         # now without the false "missing" flag
  ├─ answering.answer_items(items, item_map, store,    # NEW: Radio/Checkbox/Freetext
  │                         analysed={"photo","talk"})   -> (answers, followups)
  ├─ flag_rules, planner answers replace computed ones (unchanged)
  ├─ grounding.verify                                  # stage 8 checks every C4 answer
  └─ checklist_engine.assemble                         # conditions, signatures, follow-ups
```

The ingest stage (step 3 only): `build_item_topic_map(items, proposer=answering.hint_proposer(llm, items,
cache_only=max_usd == 0))` when a text model is set; otherwise `None`, as today.

### Module: `backend/src/copilot/answering/`

- `__init__.py`: exports `answer_items` and `recheck_slots`.
- `answer.py`: `answer_items(items, item_map, store, analysed) -> AnswerResult(answers, followups, report)`.
- `render.py`: Freetext text from claims (pure functions).
- `evidence.py`: `fact_evidence(store, fact_ids, topic)` for the winner side; `alternatives(store, draft, link, item)`.
- `slots_recheck.py`: `recheck_slots(results, store, catalog) -> list[SlotResult]` (returns a copy).
- `proposer.py` (step 3): `hint_proposer(llm, items, hints, cache_only) -> Proposer`, plus
  `prompts/hint_choice.md`.

### Per item type

| Type | Rule |
|---|---|
| **Radio** | `draft = item_map.draft(store, id)`. `filled` → `value {partIds: draft.part_ids}`, labels from the checklist (the verifier rebuilds them anyway). More than one part id → `needs_human`, note "several values (…) for a single-choice item". `conflict` → see *conflicts*. `needs_human` → value `null`, note = draft note + candidate values ("seen: 8 m, an estimate"), evidence of the candidate facts. `missing` → value null, note "No source mentions this" + whom to ask (from the store's open question target). `not_applicable` (scope / `onlyIf`) → value null, evidence = the facts of the deciding claim, note from the draft |
| **Checkbox** | Same, several part ids allowed. Items with no link and no proposal are left out when their item has no topic (e.g. "Photo quality check": `mustNotFill` in a-001, and a self-attestation of the consultant) |
| **Freetext** | `filled` → `text` = `"; ".join(render(claim))` over **resolved** claims with a value, then `" Not confirmed: …"` for each `draft.unsure` entry. Render rules: number + unit (`71 cm`, `45°`, `300 L`), bool → `yes`/`no` with the topic label, enum → words (`storage tank`), list → comma-joined, id and text → verbatim. With several topics, prefix the topic label. With `entitySelector: all <type>`, prefix the entity label (`meter:attic`). Evidence = facts of the resolved claims **and** of the unsure parts (contract: unsure values must cite their facts). Each unsure part adds a consultant follow-up "Please confirm the {label}: {value} (not confirmed)". Confidence = min of the resolved claims' confidence |
| **Image** | Slot answers as today, after `recheck_slots`: a slot whose part categories all carry a `presenceTopic` (new additive field in `contracts/photo_categories.json`: `solar_thermal` → `solar_thermal.present`, `existing_pv` → `pv_existing.present`, `wallbox` → `wallbox_existing.present`), with that claim `resolved`, value `False` and not disputed, and the slot `missing` (never one the planner set or one holding photos) → `not_applicable`, `notes` "Suggested not applicable: the facts say there is no solar thermal system. Confirm." and evidence = the claim's fact evidence (new `SlotResult.evidence` list that `image_answers` appends). The flag and follow-up disappear because `flags_and_followups` only flags `missing`. Optional extension: the 2.8.0 meter part gets `appliesIf {topic: pv_existing.present, equals: true}` in `slot_category_map.json` (generated by `build_slot_category_map.py` from the "2.8.0" verify text), treated the same way |
| **Signature** | Not produced by C4 (assembly always outputs `needs_human`, value null; grounding enforces it too) |
| **Title / Description / PlannedLayout …** | Not output |

### Evidence

`fact_evidence(store, fact_ids, topic)` walks the facts in claim order (winner first) and skips rejected and
superseded ones. It copies each `Evidence.dump()`:

- `ocr` → `photo`;
- photos get `note = "<topic label>: <value>"`, or "not seen" for `absent_observed`;
- `region` is kept;
- transcript and voice-note entries keep `segments` (one turn, contiguous by C2 construction), `quote` and `time`;
- `user` keeps `author`.

Entries are deduplicated and capped at 6. The quote is already verified at `record_fact`; stage 8 checks it again and
rewrites it to the exact span, so evidence validity stays 100% by construction.

### Conflicts

- **Disputed (`suggested=True`):** `status: conflict`; `value` = the stronger side (`partIds` or text);
  `alternatives` = one entry per `draft.alternatives` group, `{source, value: [labels or rendered values], partIds
  (via value_key + link.value_map, when it maps), evidence: fact_evidence(group.factIds)}`; `note` = "Sources
  disagree; the photo usually beats a spoken guess: the stronger side is preselected. Confirm."
- **Tie (`claim.status == "conflict"`):** `value: null`; alternatives built by C4 from `claim.fact_ids + opposing`,
  grouped by (source, value). At least two entries, so the verifier keeps the conflict.
- A user correction resolves it (the claim is won by `user` and loses `crossSourceDisagreement`).

### Explicit unknown

`draft.status == "missing"` → `status: missing`, value null, confidence null, evidence `[]`, and a note naming who
could answer it (the open question's `target`: inspector, transcript, consultant or homeowner). Assembly adds the
follow-up for required items.

**Not output (as today)** when every topic of the item can only come from sources that were not analysed in this run.
`analysed` is taken from the run's stages: `photo` when `photo_facts` is done, `talk` when `transcript_facts` is done
or partial, `user` always. This keeps the A2 rule "do not claim nobody said it when nobody listened" and keeps
cache-only eval numbers honest while the C2 cache is empty.

### Checklist-agnostic

- Nothing in `answering/` reads an item id, part id or option text from the example.
- Item ids come from the flattened checklist. Topics come from the map built at runtime (`build_item_topic_map`).
- Option ids come from `link.value_map`, read from option texts. Labels come from the checklist parts.
- Slot categories come from the slot map's title fallback. Presence topics come from `photo_categories.json`
  (vocabulary, not checklist).
- A test runs `answer_items` on x-001's checklist, and another greps `answering/` for UUID-shaped strings.

### Contracts

- `contracts/photo_categories.json`: optional `presenceTopic` per category (additive). The test in
  `test_photo_taxonomy.py` checks that it names a `presence` topic in `topics.json`.
- `slot_category_map.json`: optional `appliesIf` (extension only).
- No change to `filled_checklist.schema.json`.
- Fact Store: read only. C4 never calls `record_fact`.

### What it outputs when unsure

`needs_human` with value null, candidate values in `note`, their facts in `evidence`, and (Freetext with
`partialFill`) "Not confirmed: …" plus a follow-up.

## 8. Implementation plan

Each step is one small PR (`feat/C4-…`); tests first, offline (`cd backend && uv run pytest`). Build stores like
`tests/test_flag_rules.py` (`VisitContext` with segments and photos, `record_fact` photo and talk helpers) and LLMs
like `tests/test_photo_inspect.py` (`FakeLLM`).

### Step 1. Item answers from drafts (core). About 75 min

- **Branch:** `feat/C4-item-answerer`.
- **Files:**
  - new `backend/src/copilot/answering/{__init__,answer,render,evidence}.py`;
  - `pipeline.py`: call `answer_items` in `answer_and_check` before the planner merge; append its follow-ups;
    remove `item_answering` from `NOT_IMPLEMENTED` and add a timed `item_answering` stage with counts;
  - pass `analysed` from `run_visit` and `refine` (both build it from their stages);
  - `docs/OUTPUT_CONTRACT.md` (one line), `docs/ARCHITECTURE.md` stage 7 note, TASKS, STATUS, `map.json`, DECISIONS.
- **Tests first** (`backend/tests/test_item_answerer.py`):
  1. Radio filled from an observed photo fact: one part id, photo evidence with note, confidence from the claim.
  2. Tile photo vs hedged talk: `conflict`, value = photo option, one talk alternative with partIds and transcript
     evidence (segments, verbatim quote).
  3. Photo-vs-photo tie: `conflict`, value null, ≥ 2 alternatives, survives `grounding.verify` as `conflict`.
  4. Nothing recorded and talk analysed: `missing`, null value, no confidence. Talk **not** analysed and the topic
     is talk-only: item not output.
  5. `partialFill` hot-water Freetext with a lone hedge "a hundred and sixty litres, I think": `filled`, text
     contains `"not confirmed"` and `160`, evidence includes the hedge quote, one follow-up.
  6. `onlyIf` false (meters not merged): `not_applicable` + condition evidence; `onlyIf` unknown with values:
     `needs_human`.
  7. Customer declines PV: PV items `not_applicable` with the customer's quote.
  8. Multi-valued topic on a Radio: `needs_human`, no value.
  9. Unmapped enum value (`terraced`): `needs_human`, note names it.
  10. Freetext renderer: `71 cm`, `45°`, meter id verbatim, two meters with entity prefixes, `unknown` claims skipped.
  11. Every answer validates against `filled_checklist.schema.json` and passes `grounding.verify` with 0 evidence
      dropped.
  12. x-001 checklist: `answer_items` runs with no exception and outputs only x-001 ids.
  13. No UUID literal in `answering/`.
  14. `test_pipeline.py`: the offline run is still contract-valid; with a fake store, Radio items appear.
  15. `test_refine.py`: a planner store correction changes the dependent Radio answer.
- **Done when:**
  - pytest is green;
  - the cache-only eval (`uv run python ../eval/run_eval.py --label c4-core`) shows inventions 0 and evidence 100%;
  - the choice/freetext "answered" count is above 0 (photo-sourced topics: scaffolding, tile, cabinet replacement,
    hot water, existing PV, solar thermal);
  - status-right among answered ≥ 90%.

### Step 2. Slot re-check against resolved presence facts. About 40 min

- **Branch:** `feat/C4-slot-recheck`.
- **Files:**
  - `contracts/photo_categories.json` (`presenceTopic` on `solar_thermal`, `existing_pv`, `wallbox`);
  - `photos/taxonomy.py` if it loads categories;
  - `photos/slots.py` (`SlotResult.evidence: list[dict]`, appended in `image_answers`);
  - new `answering/slots_recheck.py`, called in `answer_and_check` after `apply_planner_photos`;
  - optionally `scripts/build_slot_category_map.py` + `appliesIf` for 2.8.0;
  - `eval/README.md` (remove the c-002 weak spot), DECISIONS (supersedes "rejected: not_applicable from no PV" for
    2.8.0 if the extension is done).
- **Tests first:**
  1. Required solar thermal slot `missing` + `solar_thermal.present` resolved False from 2 photos →
     `not_applicable`, photo evidence, no "Required photo missing" flag, no follow-up; segment progress counts it
     done.
  2. A single photo (`needs_human`) → unchanged `missing` + flag.
  3. Disputed (talk says yes, photos say no) → unchanged.
  4. Resolved True → unchanged.
  5. A slot holding photos or set by the planner → unchanged.
  6. Category without `presenceTopic` (heating) → unchanged.
  7. Taxonomy test: every `presenceTopic` exists and has `compare: presence`.
- **Done when:**
  - c-002 cache-only run has no solar thermal missing flag and the item is `not_applicable` with 2 photos;
  - a-001 solar thermal item is still `missing` (key);
  - eval inventions 0.

### Step 3. Closed-set hint proposer for reworded checklists (cut first). About 45 min + approval

- **Branch:** `feat/C4-hint-proposer`.
- **Files:**
  - new `answering/proposer.py`, `answering/prompts/hint_choice.md`;
  - `pipeline.py` ingest passes `proposer=` when `llm` is set (`cache_only=max_usd == 0`);
  - `run.json` `itemTopicMap` line already reports `proposed: n`.
- **Tests first** (`FakeLLM` with `text_json`):
  1. One call per segment that has unmapped fillable items; zero calls when every item has a hint.
  2. A choice of a hint with a different item type is dropped.
  3. `"none"` leaves the item unmapped.
  4. An unknown `itemId` is ignored.
  5. `BudgetExceeded`, `LLMConfigError` and `LLMTextError` give no links and no crash.
  6. The payload contains no transcript or photo data (cacheable per checklist).
  7. A proposed link passes `ItemTopicMap.validate`.
- **Paid check (needs owner approval):**
  `uv run python -m copilot.pipeline ../data/testcases/x-001-hoffmann-other-checklist/visit.json --max-usd 0.20`.
  That is about 4 text calls, ≈ $0.005 (luna-class) to ≈ $0.15 (sol-class). Score the mapping against the
  original's hint for each reworded item.
- **Done when:** x-001 maps ≥ 10 of 14 items with 0 wrong topics. Otherwise disable the proposer by default and log
  it.

### Step 4. Measure and hand off. About 20 min

- Cache-only eval on all 10 visits; update `eval/README.md` "Latest results" and "Known weak spots"; one STATUS line.
- **Full measurement needs the C2 text cache.** Today no text call is cached and `COPILOT_TEXT_MODEL` is empty.
  - Filling it is C2's paid run, not C4's: about 9 distinct transcripts, roughly 8–12 windows each plus one speaker
    pass. Perturbed copies reuse unchanged windows.
  - **Guess:** ≈ $0.05–0.1 for all visits on a luna-class text model, ≈ $3–10 on a sol-class one.
  - The owner must choose the text model and approve that run. C4's numbers for talk items cannot be measured
    before it.

**Metrics** (run-eval skill), dev vs held-out separately:
- inventions (0);
- evidence validity (100%);
- choice/freetext answered and status-right (≥ 90% of answered);
- choice exact;
- `textContains` hits;
- conflict recall (2/2 after C2);
- flags: "Required photo missing: solar thermal" gone in c-002 and s-002.

**Dependencies:** none new (`uv add` not needed). The text model and prices in `.env` are needed only for step 3.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| C2 coverage, not C4, limits the numbers (DOB withheld by C2 V1: 9 keys; spelled meter ids may be refused by `_locally_supported`: up to 18 keys) | Report the item counts separately; give C2's owner the list |
| Photo-only "absent" can be wrong (a face not photographed) | Only `resolved` and undisputed (≥ 2 photos or talk in practice); always suggested N/A with a confirm note and the evidence |
| Refine reruns: answers must follow store corrections | C4 lives in `answer_and_check`; test 15 |
| A Radio C4 fills can hide items via `conditionalAction` | Wanted (x-001); hiding is decided after grounding, from `filled` only |
| #59 lands between stage 5 and C4 | No overlap: C4 only reads the store; rebase on #59 when it merges |
| Text model not set: step 3 silently does nothing | `run.json` warning "hint proposer off: no text model" |

### Open questions for the team

1. Which text model, and may C2's cache be filled (cost above)? This blocks measurement of every talk item.
2. Should the 2.8.0 slot become N/A when there is no existing PV (pv_existing False)? DECISIONS 2026-12-12 deferred
   it to C4. Recommend yes, suggested only.
3. The "Photo quality check" checkboxes: leave unanswered (recommended; `mustNotFill` in a-001), or a `needs_human`
   summary of photo issues later.

### Time

| Step | Time |
|---|---|
| 1 | 75 min |
| 2 | 40 min |
| 3 | 45 min |
| 4 | 20 min |

That is about 3 h. Cut order if late: step 3, then the 2.8.0 extension of step 2, then the follow-ups for unsure
parts (keep the "not confirmed" text).

### Proposed DECISIONS entry (for the implementer to add)

> **2026-12-12 — Item Answerer: answers from drafts in code, Freetext by template, model only to map reworded items (C4)**
> - **Decided:** `copilot.answering` turns `ItemTopicMap.draft` into ItemAnswers inside `answer_and_check` (code only, rerun by refine).
>   - Freetext text is the claim values rendered by code, with unsure parts marked "not confirmed" and cited.
>   - Conflicts keep both sides: ties get alternatives too.
>   - Items whose sources were not analysed are not output.
>   - A required photo slot for a system whose presence topic resolves False (undisputed) is suggested `not_applicable` with the facts as evidence.
>   - The only model call maps items of an unknown checklist to an existing title hint (closed set, one cached call per segment, validated in code).
> - **Why:** every Freetext key needs the value, not prose. A model wording step could change digits and the verifier cannot check it. Fuzzy title matching mapped 5 of 14 x-001 items to the wrong sibling.
> - **Rejected:**
>   - one LLM call per segment for Freetext wording (TASKS C4's original plan);
>   - free-form topic proposals;
>   - rapidfuzz title matching;
>   - answering items without topics straight from the transcript (bypasses the Fact Store, AGENTS rule 7).

### Proposed TASKS C4 row

> `doing`: steps 1–4 of `docs/research/item-answerer.md` (`copilot.answering`: drafts → ItemAnswers, Freetext
> templates, tie alternatives, slot re-check via `presenceTopic`, optional closed-set hint proposer).

## Interfaces

**From Cross-Check / stage 6 (what C4 relies on):**

1. All writes are finished before C4: `record_fact`, `reject_fact` (#59), entity merges, answered inspector or
   transcript questions. C4 only reads `store.claim / claims / fact`.
2. Disagreements are expressed only in claims (`status: conflict`, `crossSourceDisagreement`, `opposing`). A
   `text_judge` result must change facts or claims, never item answers directly.
3. `store.set_required_topics(item_map.required_topics(items, store))` is called once scope and conditions are known
   (C4 calls it itself if stage 6 does not; it is idempotent).
4. Cross-check findings go to `flags` and `followUps`, not to answers.
5. The stage statuses of `photo_facts` and `transcript_facts` are in `timer.stages`, so C4 knows what was analysed.

**Handed to grounding (stage 8):** `list[ItemAnswer]` per `filled_checklist.schema.json`:

- `itemId`, `type` from the checklist, `status`;
- `value`: `{partIds, labels}`, `{text}`, `{slots}` or null;
- `confidence` (null for missing and N/A);
- `evidence`: fact evidence, with transcript entries carrying contiguous segments and the stored verbatim quote;
- `note`, and `alternatives` (conflicts only, each with `source`, `value`, optional `partIds`, `evidence`);
- `history: []`.

C4 also hands over the C4 follow-ups (unsure parts). Grounding may still downgrade an answer; C4 never re-checks
after it.

## Sources

- OpenAI, [Structured model outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs) and
  [Introducing Structured Outputs](https://openai.com/index/introducing-structured-outputs-in-the-api/):
  `additionalProperties: false` required, so free-form dicts are not expressible.
- [OpenAI community: API rejects valid JSON schema](https://community.openai.com/t/api-rejects-valid-json-schema/906163).
- Thoughtworks Technology Radar, [LangExtract](https://www.thoughtworks.com/radar/languages-and-frameworks/langextract).
- [LangExtract vs LlamaIndex extraction](https://www.nutrient.io/blog/langextract-vs-llamaindex-extraction-comparison/).
- [Pydantic AI vs LangChain vs Instructor](https://dev.to/ayinedjimi-consultants/pydantic-ai-vs-langchain-vs-instructor-structured-llm-outputs-compared-13dg).
- Matchmaker, [Self-improving LLM programs for schema matching](https://arxiv.org/pdf/2410.24105): 62.2% top-1 on
  MIMIC-OMOP.
- ConStruM, [Structure-guided LLM schema matching](https://arxiv.org/pdf/2601.20482): 61.3% and 68.4%
  reconstruction.
- [LLM schema matching with documentation only](https://vldb.org/workshops/2024/proceedings/TaDA/TaDA.8.pdf):
  context amount matters.
- OAEI-LLM, [Hallucinations in ontology matching](https://arxiv.org/pdf/2409.14038).
- Repo: `fusion/items.py`, `fusion/mapping.py`, `grounding/verifier.py`, `checklist/engine.py`, `photos/slots.py`,
  `flags/rules.py`, `pipeline.py`, `refine/__init__.py`, `llm/client.py`, `transcript/analyst.py`, PR #59, PR #61,
  `eval/README.md`, `data/testcases/*/expected.json`, `data/raw/transcripts/transcript-1.json` #23–25, #228–229.

## Decisions after peer review (supervisor, 2026-12-12)

The supervisor fixed these after the peer reviews of this plan and of the Cross-Check plan (`docs/research/cross-check.md`, PR #69). They override the sections above where the two differ.

- **D1. C4 reads only the Fact Store.** It uses `draft_for_item` plus one shared helper, `sides_for(store, claim)` in `fusion/items.py`. The helper groups a claim's facts (`factIds` and `opposing`) into sides by source and value, which also gives ties their alternatives. Cross-Check's report is not an input to C4; Cross-Check may import `sides_for`.
- **D2. Conflicts.**
  - Top-level `evidence` holds the winner's facts plus every alternative's facts.
  - `note` is `claim.explanation`.
  - A tie has value null and at least 2 alternatives.
- **D3. Freetext is written by a code template; no model call words it.**
  - Enum keys are rendered as words.
  - Digits and ids are copied exactly.
  - Unsure parts are marked "not confirmed" and their hedge is cited.
- **D4. Slot re-check.**
  - A required `missing` slot becomes a suggested `not_applicable` only when its presence claim is resolved False and undisputed.
  - When no non-photo fact supports False, C4 also adds a low follow-up: "Confirm there is no <system> (not seen on N photos)".
  - Two fields cover the same three systems: `presenceTopic` in `contracts/photo_categories.json` and Cross-Check's `absenceIsLocal` in `contracts/topics.json`. The docs cross-reference them.
- **D5. The hint proposer (step 3) is cut for now.** The C4 PRs make no paid calls.
- **PR order:** Y1 `feat/C4-item-answerer` (steps 1 and 4), then Y2 `feat/C4-slot-recheck` (step 2).
