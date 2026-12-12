---
name: fact-store
description: How every pipeline stage writes to and reads from the Fact Store (copilot.fusion). The write gate, entities, fact kinds, evidence rules, claims, open questions, the item-topic map and snapshots. Use before writing extractor output, answering checklist items, raising flags, verifying evidence, or changing topics.json or the fact store schema.
---

# Fact Store

The Fact Store is the shared memory of one visit. **Extractors write facts; only code writes claims.**
Design and reasons: `docs/FACT_STORE.md`. Code: `backend/src/copilot/fusion/`. Contracts: `contracts/topics.json`,
`contracts/fact_store.schema.json`, `contracts/photo_categories.json`. Item map: `data/catalog/item_topic_map.json` (built from `data/catalog/item_topic_hints.json` by `copilot.fusion.mapping`).

## Rules for every stage

1. **Write only through `store.record_fact(...)`.** Never build `Fact` or `Claim` objects yourself, and never answer a checklist item from raw model output: answer from claims.
2. **Read `WriteResult`.** `ok=False` comes with `reasons`. Refused facts (wrong topic, value, kind or evidence) are not stored; fix and retry once. Rejected facts (quote not verbatim, number not derivable from the quote, speaker mismatch) are stored as `rejected`, so do not "fix" them by changing the quote: the quote must be copied from the segment.
3. **Topics come from `contracts/topics.json`.** Unknown observations go to `other.<label>`; they are kept for review and never answer anything. To add a topic, see "Changing topics" below.
4. **Say how you know it**, using `kind`: `observed`, `absent_observed` (looked and it is not there), `measured`, `stated`, `estimated`, `hedged` ("I think", "roughly"), `wish`, `proposal` (the consultant's suggestion, never eligible), `inferred`, `announced` ("I'll take a photo of ..."). Not mentioned or not visible is **not** a fact: write nothing.
   - The kind must fit the evidence, or the gate refuses the fact: `observed` and `absent_observed` only with photo or OCR evidence; `stated`, `hedged`, `wish`, `proposal` and `announced` only with transcript, voice-note or email evidence (or a user correction). `measured`, `estimated` and `inferred` may come from any source (a distance judged by eye on a photo is `estimated`).
   - `hedged` facts are capped at confidence 0.45 and `estimated` at 0.6: a lone hedge becomes `needs_human`.
   - A `wish` is the customer's. Record it from the customer's words when they exist; a consultant's `wish` counts, but always ranks below the customer's.
5. **Evidence is required.**
   - Transcript: `segments` (0-based) plus a `quote` copied verbatim from those segments.
   - Voice note: `file` (the audio), `segments` of its speech-to-text (registered with `ctx.add_voice_note(file, stt_json)`) and a verbatim `quote`. The speaker is the consultant. Voice-note indices never mix with transcript indices.
   - Photo: `file`, plus an optional `region` given as fractions (0..1) and an optional `note`.
   - OCR: type `ocr`, with the same file.
   - User correction: only through `store.record_user_correction(topic, value, author=...)`. It beats everything. Extractors that pass `user` evidence are refused.
   - A transcript quote must come from one speaker. The speaker is read from the segment that holds the quote.
   - Time and order come from the segments. Any `time` you pass is not used for ordering.
6. **Values may be words.** The store normalizes them using the topic's unit, for example "seven forty" in m becomes 7.4 and "one ninety-two" in cm becomes 192. Give the spoken unit in `unit` when it differs from the topic's ("seventy" with `unit: "cm"` -> 0.7 m); a unit word inside the value ("seventy centimetres") is read too, but only right after a number, so "the meter cupboard" is not metres. "Meter" counts as a unit only right after a digit ("7.4 meter"), because "one meter for the house" is the device. A value whose unit word is not right after a number ("Two. Metres.", "a metre twenty") or that says "meters" after a number word ("two meters") is refused: send "2 m" or set `unit`. On length and power topics, a unit followed by a number under 100 ("a metre twenty", "One metre twenty", "1 m 20", "a meter and twenty", "Metre. Ninety.", "a metre, uh, twenty", "a metre point two") is one value and is always refused, also with `unit` set: leave it to a human (1.2 cannot be checked against those words either). The round-trip only rescales by units the quote names, so a value must match the quote's own unit: a number said with a unit ("seventy centimetres", "Seventy. Centimetres.") verifies only in that unit (0.7 m, never 70 m), a number said without one ("about three, and the unit is 9 kW") keeps its value, and a number in square or cubic metres or percent is never a value. A unit abbreviation right before the digits is a label and is fine at the topic's own scale ("kWh 48213"). A kWp wish may be given in watts ("eight thousand watts" -> 8). MWh and Wh are converted to kWh; "48,213 MWh" is read as 48.213 MWh (48,213 kWh), with 48,213 MWh kept as a candidate. Several different units in one value are refused. Spelled-out ids become `1ITR...`, and the alternative readings are kept as candidates. Give one value per fact. If you are unsure, put the alternatives in `candidates`.
7. **Entities**: ids look like `type:name`. If you omit `entity`, it defaults to `<topic entity>:main`.
   - Use other names for a second instance, for example `meter:attic` or `roof:dormer`.
   - **A second object of the same kind always goes on its own entity**: the attic flat's meter ("And the attic one. One E M H...") on `meter:attic`, the mother's meter on `meter:mother`, the boiler's own tank ("the boiler has another two hundred") on `hot_water:boiler`. Keep `<type>:main` for the main one: single-entity items such as "Meter number" read only `meter:main`, and "both meter numbers" reads every meter entity. On one entity, the second object's value is taken as a correction of the first (tank volume: the 200 l would replace the 300 l) or, for ids, ends as a conflict.
   - Facts about another house, such as the neighbour's or a rented property, need `store.add_entity("heating_system:rented_house", scope="other_property")` before you record them. They are stored but never used.
8. **Corrections**: put the earlier fact's id in `supersedes`. It must be on the same entity and topic, and said by the same speaker. Across speakers, or between talk and a photo, record both facts and precedence decides. If the correction is rejected later, the earlier fact counts again.
   - **Multi-valued topics** (hot water system, roof obstacles, notes): the resolver never drops a value on its own, because a second value is often an addition ("and there is also a tank in the attic"). When the speaker clearly replaces a value ("a gas boiler... no, sorry, an instantaneous heater"), you must set `supersedes` to the earlier fact's id; otherwise both values end up in the answer. When the same speaker later contradicts themself, the resolver supersedes the earlier statement on its own, but only if the later one is at least as strong (a later guess never erases an earlier measurement).
   - **Meter and meter cabinet numbers** (`objectId` in topics.json; readings and the main fuse keep the normal correction chain): a later different id from the same speaker is never taken as a correction, because it is usually a second meter. A misread id ("one E S Y one one six one... sorry, six seven") MUST set `supersedes` to the earlier fact's id; otherwise both ids stay and the claim is a `conflict` asking whether there is a second meter.
   - **`aggregate: min` topics** (passage width and height of the indoor unit's delivery path): each value is a measurement point (the beam on the stairs, a door), and the lowest of the strongest facts wins; a later different value from the same speaker is not taken as a correction. So a real correction ("one eighty-five... sorry, one ninety") MUST set `supersedes` to the earlier fact's id; otherwise both values count as points and the lower one wins.
9. **Speakers**: the Transcript Analyst calls `store.set_speaker("Speaker 4", "media")` before writing facts. If you omit `speakerRole`, it is filled from this map. Facts from the `media` role (testimonial videos and similar) never count. Talk facts from a speaker with no role yet do not count either until the speaker is mapped.
10. **No model inside the store.** Resolution, precedence, buckets and verification are code. The only optional model hook is `text_judge`, for `text` topics. Pass it in from `copilot.llm`.

## Who calls what

| Stage | Calls |
|---|---|
| Ingest / orchestrator | `VisitContext.from_files(transcript, photos, visit_id)` or `.from_visit_json(path)`, then `FactStore(ctx, required_topics=ItemTopicMap.load().required_topics(items))`. After extraction, `store.set_required_topics(item_map.required_topics(items, store))` drops the questions of declined products. For a checklist other than the example, build the map with `mapping.build_item_topic_map(flatten_checklist(checklist))` |
| Photo triage (B2) | `ctx.set_photo_categories({file: [category, ...]})`, names from `contracts/photo_categories.json` only, so announced-but-missing photos are detected |
| Photo Inspector, OCR (B4) | `record_fact` with photo/ocr evidence and `photoQuality`; then `open_questions("inspector")`, followed by `answer_question(qid, fact)` or `mark_unanswerable(qid, "cover closed")` |
| Transcript Analyst (C1, C2) | `set_speaker`, `record_fact` with segments and verbatim quotes; `open_questions("transcript")` for targeted searches |
| Cross-Check / resolver (C3) | `store.resolve()`, `store.claims()`, `store.ask(...)` for its own questions |
| Item Answerer (C4) | `item_map.draft(store, item_id)` gives part ids, status and fact ids (a declined product or a false `onlyIf` condition gives a suggested `not_applicable`). Write the Freetext wording from the drafted claims and cite their facts' evidence. `draft.unsure` lists parts that are not settled (a lone hedge): mention them only as unconfirmed ("160 L, not confirmed"), never as a fact |
| Flags (C5) | `claims()` where `cross_source_disagreement`, `status in {conflict, needs_human}`, the topic's `flags`, and `open_questions("consultant")` as follow-ups |
| Grounding (A4) | `fact(fid)`, `facts_for_segment(i)`, `facts_for_photo(file)`; `reject_fact(fid, reason)` when an answer's evidence fails |
| Refine (D3) | `record_user_correction(topic, value, author=...)`, then `claims()` (only changed pairs recompute) |
| UI, eval, debugging | `store.save()` writes `out/runs/<visit>/<time>/fact_store.json`; `FactStore.load(path)` rebuilds |

## Minimal example

```python
from copilot.fusion import FactStore, VisitContext, ItemTopicMap, draft_for_item

store = FactStore(VisitContext.from_files(transcript_path, photo_paths, visit_id="t2"),
                  required_topics=item_map.required_topics(checklist_items))
store.set_speaker("Speaker 1", "consultant")
r = store.record_fact({
    "topic": "hp_outdoor.distance_to_neighbour_m", "value": "seven forty", "kind": "measured",
    "evidence": [{"type": "transcript", "segments": [202], "quote": "Seven forty."}],
    "extractedBy": {"stage": "transcript_analyst", "promptVersion": "v1"},
})
claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")  # 7.4, bucket 5-10
draft = draft_for_item(store, item_map.get(item_id))                              # part id of "5-10 m"
```

## Claim statuses and what they mean downstream

| Claim | Item status | Meaning |
|---|---|---|
| `resolved` | `filled` | Precedence decided. `opposing` lists the losing facts |
| `resolved` with `cross_source_disagreement=True` | `conflict`, suggested | A different source lost (photo vs talk), or a multi-valued topic's sources share no value. `draft_for_item` preselects the stronger side (`suggested=True`) and lists the other side in `alternatives`. Show both and a flag; a planner edit settles it |
| `conflict` | `conflict` | Equally strong sources disagree. An open question exists |
| `needs_human` | `needs_human` | There is only low-quality photo evidence, confidence is below 0.5, photo digits lack two independent readings, or personal data was not stated by the customer side |
| `unknown` | `missing` | No eligible fact (talk facts from an unmapped speaker are not eligible yet). If a required item needs it, an open question exists |
| `customer.wants_pv` / `wants_heat_pump` resolved `false` | `not_applicable`, suggested | The customer declined or postponed the product. Every item of its sections is suggested not applicable with the customer's quote as evidence; the planner confirms |

A resolved value that has no checklist option (for example `terraced`) becomes `needs_human` in `draft_for_item`. It is never forced into a wrong option.

A catch-all Freetext item (hint `partialFill`: "More information about the hot water", building, other wishes, anything else noticeable) is `filled` from its resolved claims even when one is `needs_human`; that one goes to `draft.unsure` (not to `claims` or `fact_ids`): mention it only as unconfirmed, cite its `factIds` and add a follow-up to confirm it. Other items (the passage dimensions, "both meter numbers") stay `needs_human` when any part is unsure. Radio and Checkbox items stay `needs_human`; a conflict on any part keeps the item a `conflict`. An item with `onlyIf` (`{"topic": "meters.merge_needed", "equals": true}`, set in the hint) is suggested `not_applicable` when the condition resolves to another value and is never `filled` while the condition is not settled.

## Changing topics or shapes

1. Edit `contracts/topics.json`: the key, entity type, value type, compare method, eligible kinds, and unit, values, buckets, tolerance or `aggregate` as needed. `aggregate: "min"` (single-valued number topics only; checked when the catalog loads) makes the lowest of the strongest values win instead of the latest.
2. If the topic answers checklist items, add or edit the item's hint in `data/catalog/item_topic_hints.json` (title, topics, and a `valueMap` only for what the option texts cannot say). Then run `uv run python scripts/build_item_topic_map.py`, which validates against the checklist and fails on unused hints. Photo categories live in `contracts/photo_categories.json`; keep `evidence.photo_announced` in step.
3. A schema change must update `contracts/fact_store.schema.json` and `backend/src/copilot/fusion/models.py` together. The parity test in `backend/tests/test_fact_store.py` fails if they drift.
4. `cd backend && uv run pytest`, then run the `contract-keeper` reviewer.
