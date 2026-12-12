# Decision log

One entry per decision. Newest at the top. Format: date, decision, why, alternatives rejected, owner.

## 2026-12-12 — Fact Store rules from the second review (C3)

- **Decided with the user:** fix the eight review findings that give a wrong confident answer or a fake conflict, plus the topic notes. In a second step the user also asked for the four first deferred (unit words, multi-valued replacements, the power-of-ten round-trip, entity merging); the rest stays open work in `docs/FACT_STORE.md` section 12.
- **The kind must fit the evidence** (write gate): `observed`/`absent_observed` need photo or OCR evidence; `stated`, `hedged`, `wish`, `proposal`, `announced` need transcript, voice-note or email evidence; `measured`, `estimated` and `inferred` may come from any source. (`estimated` was first talk-only; it was opened to photos when merging with B4, which records a distance judged by eye on a photo as `estimated`: it ranks below every statement and is capped at 0.6, so it can never outrank what was said. Suggested by the PR #24 review.) Before, a talk fact labelled `observed` outranked every statement and tied with a real photo. Rejected: deriving the kind from the evidence (extractors still need `hedged` vs `stated`), or a soft penalty instead of a refusal (a wrong kind is a bug in the extractor; the reason tells it what to fix).
- **`supersedes` only within one speaker's talk** (verifier): talk can no longer erase a photo fact. A fact is `superseded` exactly while an active fact corrects it, so a correction rejected later gives the corrected fact back. Rejected: keeping photo-to-photo supersedes for re-reads (a re-read is a second observation; precedence and the OCR rule handle it).
- **A consultant's `wish` ranks just below every customer statement** (`wish:consultant`, between `stated:other_present` and `estimated`). Rejected: refusing consultant wishes (a voice note "they want a 15 kWh battery" is legitimate evidence).
- **Confidence caps by kind: `hedged` 0.45, `estimated` 0.6.** The resolver's minimum stays 0.5: a lone hedge is `needs_human`, a lone estimate fills with low confidence, two independent hedges together fill (0.70). Rejected: dropping hedges entirely (they still help as corroboration), a higher hedge cap (the design says a lone hedge must not fill an item).
- **A planner edit fills personal data**; before, a date of birth typed in the UI stayed `needs_human`.
- **Free text that adds a negation does not agree by substring** ("not in the basement" vs "in the basement"); without a negation, containment still agrees ("Vaillant" vs "Vaillant ecoTEC"). Rejected: dropping substring agreement (every brand/model pair would need the model judge, which is not wired yet).
- **Announced photos follow claim eligibility:** only from a mapped speaker that is not `media`, and only active verified facts.
- **Unit words inside a value are read** ("seventy centimetres" -> 0.7 m); the `unit` field still wins; a value with several different units is refused rather than guessed. A unit word counts only right after a number (digit or number word), so "I'm" and "the meter cupboard" are not metres (fast check on PR #24 found "meter cupboard door sixty" stored as 6000 cm). "Meter" and the bare letters m, w, l count only right after a digit: in our transcripts "meter" is the electricity meter even after a count ("one meter for the whole house", "two meters in here", "three meter slots"), while distances are said as "metres" ("two metres wide"). Rejected: a list of device nouns after "meter" (endless; misses "one meter for the house").
- **The number round-trip rescales only by a real unit conversion into the topic's unit** (m: cm and mm factors; deg: none), instead of any power of ten. Rejected: removing rescaling (an extractor that converts "seventy" cm to 0.7 m would be rejected).
- **Merging entities moves the facts recorded under the alias** (ids unchanged, so `supersedes` links survive) and refuses merges across entity types or scopes. Rejected: re-hashing fact ids on merge (breaks references and run diffs).
- **Multi-valued replacements are marked by the extractor with `supersedes`**, not guessed by the resolver: a second value is often an addition ("and also a tank"), and only the sentence tells the difference. Rejected: an automatic per-speaker rule (would delete real values).
- **Fast check majors 3-5 (same day):** on multi-valued topics each value must reach `min_confidence` from independent sources, like a single topic (a lone hedged "chimney" is a `needs_human` candidate with a question, not an answer); a fact recorded again after an entity merge keeps its first id (`_merged_ids`, rebuilt on load), so a rerun cannot double its confidence; text containment is by whole words and the negation list covers `cannot`, `neither`/`nor`, any `n't` word and German `nie`/`nein`/`keinen`, so "uninsulated" and "cannot be in the garage" disagree with their positive form. Rejected: listing un-/in-/non- prefixes (whole-word matching covers them without false hits such as "indoor").
- **Second fast check (same day): a rejected step passes the correction through.** In A <- B <- C, rejecting C gives B back, rejecting B keeps A superseded (C is the speaker's last word). **A unit word that cannot be tied to the number is refused, not guessed** ("Two. Metres.", "a metre twenty", and "two meters", which may be two electricity meters); the extractor resends "2 m" or sets `unit`. Rejected: reading "two meters" as 2 m ("two meters in here" is the device in transcript 2). Except at the topic's own scale: a stray unit that converts with factor 1 cannot be misread and is kept ("Sixty-six hundred. Kilowatt hours." on a kWh topic, transcript 2; "fourteen meters" on an m topic). Minors 6-10: MWh and Wh convert to kWh (they were stored as kWh unchanged); one speaker is one source even when a fact also cites a photo; an alias already merged elsewhere is refused; answered and escalated questions follow a merge; a consultant's different note of the customer's wish keeps the customer's value and asks the consultant. Left refused on purpose: "4500 kw" on a kWh topic (power is not energy) and "one metre ninety" (several numbers).
- **Topic notes no longer quote the three example transcripts** (they go into model prompts through `proposal_prompt`, which would leak the test data). Topics version unchanged: only descriptions changed.
- **Evidence:** each finding was reproduced on `main` (5fdcca4) with an in-memory probe before the fix; `backend/tests/test_fact_store_rules.py` turns them into 21 regression tests. The tests also caught a crash on `main`: `reject_fact` stored a dict as verification, so the next speaker-map change raised `AttributeError`.
- Owner: workstream C (decided with the user, 2026-12-12).
## 2026-12-12 — PV or solar thermal is decided by code from visible cues (B3, B4)

- **The strong model is no longer asked for the kind.** Asked directly, sol called a PV array (blue modules, visible cell grid, no pipes; `1q04fs`) "solar thermal" at high certainty, in the slot double-check and in the inspector. Now a panel check (`copilot.photos.panels`, `prompts/panel_check.md` v1.0, sol at 1536 px, detail high) reports three cues: `cell_grid`, `pipes`, `glass_tubes`, each yes, no or unclear. Code decides: a cell grid without pipes or tubes is PV; pipes or tubes without a cell grid is solar thermal; a cell grid together with pipes or tubes is `both` (shown to a human); everything else is `unclear` (a human). Without a decisive cue, nothing is guessed: an all-black PV module looks like a plain collector.
- **Slots:** photos in a PV or solar thermal slot are checked. The slot's kind confirms the photo (`strong_check`); the other kind, or no panels, removes it with a note; unclear, both, or a failed check keeps it and makes the slot `needs_human` (`SlotResult.doubts`). This runs before the missing-photo double-check.
- **Inspector:** runs only when a photo claims PV or collectors. The verdict's kind is kept or added, and an `absent` reading of it is dropped. The other kind's `present` reading is dropped, together with the collector count. If the verdict is unclear, these readings drop to low certainty, which sends them to a human. Both stages send the same prompt and image, so the second call comes from the cache.
- **Measured (2026-12-12, 3 sol calls, $0.03):** both real collector photos (`7y7qae`, `n1y805`) gave "pipes visible, no cell grid" and are now confirmed. On the PV roof `1q04fs`, sol reported **no** cell grid, so it is `unclear`. Its wrong "solar thermal present" answer dropped to low certainty and goes to a human, and the solar thermal slot is `needs_human` with the reason. It is no longer a wrong filled answer, but it is not yet recognised as PV either.
- **Zoomed retry (decided with the user, same day; prompt v1.1):** when the cues are unclear, sol also returns a box around the panels. The box is cropped, enlarged to 1536 px by plain Lanczos resampling (no sharpening), and asked again with medium reasoning. A "full-resolution" retry was rejected: the catalog photos are 1408 px wide, so it would send the same pixels. Measured on `1q04fs`: still no cell grid on the crop, so the result stays `unclear` and goes to a human. Looking at the crop by eye, the modules show fine vertical streaks, not square cells. The AI-generated photo is genuinely ambiguous (the catalog's "visible cell grid" label is AI-made too), so a human is the right outcome.
- **Inspector eval completed (2026-12-12, run one call at a time, capped at $0.18, spent $0.116):** the dry run counted 6 inspector misses plus the panel checks; all 46 photos are now inspected, 0 failed. With all three changes (medium to a human, panel check, zoomed retry): 28 agree, **0 wrong**, 1 overconfident (the cabinet rule), 1 wrong reading caught by the second read. PV and solar thermal: 7 agree, 3 abstain, 0 wrong. Total spend for this fix: $0.33 ($0.21 + $0.116).
- **Spend note:** the same run re-ran 10 inspector calls ($0.18). PR #24 had changed the wording of some topics in `topics.json`, and that wording is part of the inspector prompt, so those cache entries no longer matched. Four parallel calls also took the run past its $0.15 cap ($0.21 in total). From now on, every paid eval starts with a `--max-usd 0` dry run to count cache misses.
- **Rejected:** a better prompt that asks "PV or solar thermal?" with hints (the model already sees the cues, but still names the wrong kind); a code-only colour or line detector (no evidence it works, and dark PV modules break it).
- Owner: workstream B (asked by the user, 2026-12-12).

## 2026-12-12 — Photo inspector: a lone medium-certainty read goes to a human (B4)

- **Decided with the user:** the inspector maps certainty high / medium / low to confidence 0.85 / **0.45** / 0.2 (was 0.85 / 0.65 / 0.4). A claim below 0.5 is `needs_human`, so one medium read never fills an answer. Independent sources that agree still combine (`1 - prod(1 - c)` per photo or speaker): two photos at medium give 0.70 and fill; a medium photo plus the conversation fills; two low reads (0.36) do not.
- **Why:** "flag, never invent". On the 48 catalog photos, all 7 answers where the catalog says "cannot tell" were medium, and so were 2 of the 3 wrong answers.
- **Measured from the cache ($0), all hints:** 29 agree (was 39), 1 wrong (was 3: only the PV roof read as solar thermal at high certainty remains), 1 overconfident (was 7: a cabinet-replacement rule answer from high-certainty signs), 1 wrong reading caught by the second read; the rest abstain and go to the planner. Lost answers are mostly tile types seen from a distance (12 -> 7) and scaffolding (3 -> 0), which the planner now confirms.
- **Rejected:** keeping medium as an answer (more filled items, but 8 bad answers in 51 + 11 hints); dropping medium facts altogether (two agreeing photos are real evidence).
- Owner: workstream B (user decision, 2026-12-12).

## 2026-12-12 — Photo inspector: one strong call per photo on its own topics, digits read twice (B4)

- **The strong model (sol) is asked only the topics of the photo's triage categories** (`copilot.photos.inspect.CATEGORY_TOPICS`, union over primary and secondary categories; vocabulary only, no checklist ids). One structured call per usable photo (`prompts/inspect.md` v1.0, `InspectVLM`): facts with value, `present`/`absent`, certainty and region, topics it cannot answer with the reason, and the quality issues that spoil the subject. Unusable photos and photos without photo topics are skipped. Rejected: one generic "describe everything" call (answers drift outside the topic vocabulary and are refused by the write gate); luna for facts (DECISIONS 2026-12-11: it missed the hidden main fuse and the blurred labels).
- **Code turns answers into facts** through `store.record_fact`: `observed` / `absent_observed` (an absent number or text gives no fact), `estimated` for the neighbour distance judged by eye (never outranks a tape measure), certainty high/medium/low -> confidence 0.85/0.65/0.4, changed the same day to 0.85/0.45/0.2 (entry above), photo quality = the issues sol saw on the subject plus the code-measured dark/overexposed (luna's issue labels are not copied: low precision). Off-topic answers are dropped and listed.
- **Digits are read twice by different models:** every id or reading (meter number and readings, main fuse label, cabinet number) gets a second read by luna on a lossless crop of sol's region (15 % margin, at least 256 px), without seeing sol's value (`prompts/digit_read.md`). A legible second read is recorded as `ocr` evidence. Agreeing reads resolve; different reads give `conflict` with both shown; an illegible crop leaves the claim `needs_human` (FACT_STORE section 7). Only digit photos are sent at 1536 px with detail high; the rest at 1024 px like triage.
- **Code rules after the calls:** `meter_cabinet.replacement_needed` is inferred from the condition signs (any old sign -> yes; two or more modern signs and no old one -> no; otherwise nothing), kind `inferred`, so the consultant's statement always wins. Inspector questions that a photo said it cannot answer ("cover closed") are closed with `mark_unanswerable` and become consultant follow-ups instead of a guess.
- **Pipeline:** stage 4 `photo_facts` runs after slot assignment (`run_visit(..., inspect=True)`, CLI `--no-inspect`), writes `inspect.json` and `run.json.photoFacts`. Facts reach `fact_store.json`; turning claims into checklist answers is C4.
- **Measured (2026-12-12, 48 catalog photos, `eval/inspect_eval.py`, $1.21 once, then cached; catalog labels are AI-made):** 46 photos inspected, 0 failed, 191 facts, 0 refused by the write gate. Against the 51 catalog hints with a clear answer: 39 agree, 3 wrong, 1 wrong reading caught, 8 abstained. Against the 11 hints the catalog calls unclear: 4 abstained, 7 stated a value anyway, all at medium certainty. By topic: tile type 12/12, heating type 4/4, scaffolding 3/3, main fuse 1/1 (`3 x 35 A`, both reads agree), wallbox 1/1, cabinet replacement 6/7, existing PV 4/6, solar thermal 3/4, hot water 2/4, neighbour distance 1/5 (sol declines without a scale: abstains rather than guesses).
  - **The second read works:** on one meter photo sol read `483127` (decimal point lost) and luna's crop read `48312.7`, so the claim is a conflict, not a wrong filled value. The other two readings agreed.
  - **Wrong:** one PV roof read as solar thermal at high certainty (`1q04fs`, the same confusion as in the slot double-check: still open), and an under-sink water heater called a small storage tank (ambiguous in the image).
  - **Questions closed:** the dark basement photo answered "fuse rating hidden behind the closed cover", so with a required main-fuse topic the question becomes a consultant follow-up.
  - **Open trade-off (free to change, measured from cache):** treating medium certainty as unsure (confidence below 0.5) changes the result on the non-cabinet hints from 31 right / 3 wrong / 5 overconfident to 21 right / 1 wrong / 0 overconfident.
- **Known limits:** all meters share `meter:main` (two different meters in one visit give a conflict, which is shown, not merged); the catalog labels used by `eval/inspect_eval.py` are AI-made; not measured on real photos yet.
- Owner: workstream B (asked by the user, 2026-12-12).

## 2026-12-12 — Pipeline skeleton with the photo stages wired (A3)

- **`copilot.pipeline.run_visit` runs the stages that exist and says which ones do not.** Ingest, triage (cascade by default) and slot assignment run for real; photo facts, transcript facts, item answering, grounding and flag rules are listed as `not_implemented` in `run.json`. The FilledChecklist only holds items this run really answered (today the Image items). Rejected: filling the other items with `missing` (that status means "no evidence found", but nobody looked).
- **The item-topic map is built for the given checklist at runtime** (`build_item_topic_map`), not read from the example checklist's catalog file, so another checklist built from the same blocks works and its product scopes are known. A declined product makes its photo slots `not_applicable` (no double-check spend, no missing-photo flag).
- **Every run saves** `triage.json`, `slots.json`, `fact_store.json`, `filled_checklist.json` and `run.json` (stages, timings, model calls, new spend, contract errors) under `out/runs/<visit>/<local time>/`. The output is validated against `contracts/filled_checklist.schema.json` on every run.
- **The CLI spends nothing by default:** `--max-usd 0` allows cached model answers only; a new call is refused, the photo is degraded and the run continues. Raising it is a paid run (ask first).
- **Photo-level flags:** an unusable photo, and a photo no model could classify, get a low-level quality flag even when other photos fill the slots, so the planner sees them.
- Measured on the 48 catalog photos as one pseudo-visit (cache only, $0, 113 model calls): 9 photos escalated, 1 needs human; 16 Image items answered (9 filled, 5 needs_human, 2 missing: the optional power-of-attorney slots); 3 flags, 1 follow-up; output valid against the contract.
- Owner: workstream A/B (asked by the user, 2026-12-12).

## 2026-12-12 — Vision escalation cascade: cheap first, stronger only on doubt, then a human (B2, B3)

- **Decided with the user:** every vision decision runs on a ladder (`copilot.llm.cascade.run_cascade`). The next rung is asked only when a plain-code judge rejects the answer; when no rung is sure, the result is `needs_human`, never a guess.
  - Triage: luna (low) -> a second luna read (medium, always) -> sol (low) -> sol-max (medium reasoning, 1536 px, detail high) -> human. Escalate when the two luna reads disagree on the category, either is not "high" confidence, they disagree on usability, a retake would be asked that the code gates do not back, or code measures dark while the model says good. Sol is accepted only at "high" confidence. Cheap primaries that sol did not choose stay as secondary categories (slot recall).
  - Slot double-check: sol (1024 px) -> sol on the full-resolution photo (when a requirement such as readable text is not confirmed: a bigger image before a bigger model) -> sol-max -> human. Unsure candidates now give `needs_human`, not `missing`.
- **Why not the model's own confidence alone:** on the 48 catalog photos luna said "high" for 44, including 7 of its 9 wrong first choices; a confidence threshold alone fixed 2 of 9. A second cheap read that disagrees is the better signal (simulated on cached runs, then measured).
- **Measured (48 catalog photos, 2026-12-12, $0.20 per run):** first choice 43/48 (luna alone 39, sol everywhere 45), catalog category among the answers 48/48 (luna 46), unusable recall 1.0 with no false unusable. 9 photos went to sol (5 for category doubt, 3 for quality disagreement, 1 dark); 1 ended `needs_human` (the very dark basement, sol-max still unsure). The 5 remaining first-choice differences are two-subject photos (boiler + free floor, house + scaffolding) with the catalog category among the answers. Cost: $0.20 per 48 photos vs $0.024 luna and $0.62 sol everywhere; about $0.10-0.12 for a 25-photo visit.
- **Low-quality photos:** a stronger model judges a bad photo better but cannot recover lost detail; the cascade ends in a specific retake request (slot flag `photo-retake-*` with the strong model's reason) instead of a guessed value. A slot whose only matching photo is unusable now asks for a retake, not for a "missing" photo. Image enhancement is not used for reading digits (it can invent strokes).
- **Rejected:** a confidence threshold alone (catches 2 of 9 errors), sol everywhere (3x the cost for 2 more first choices), a numeric 0-100 confidence (no evidence it is better calibrated than low/medium/high).
- **Slot-check ladder measured (2026-12-12, $0.044):** the boiler nameplate, the only empty required slot after the cascade triage. Four candidates; sol climbed to the full-resolution photo on three of them and still could not read any nameplate, matching the catalog ("none legible"). Result: `needs_human` with a retake flag and a consultant follow-up instead of a false "photo missing" flag. Full visit: 12/12 required slots not missing. Total spend for this decision: $0.34.
- Owner: workstream B (decided with the user, 2026-12-12).

## 2026-12-11 — Slot assignment rules (B3)

- **Image part → photo categories is a generated, title-keyed map** (`scripts/build_slot_category_map.py` → `data/catalog/slot_category_map.json`), like the item-topic map: no LLM call, part ids read from the checklist, and a part without a map entry is reported, never guessed. Each entry may carry a `verify` condition (e.g. "the 2.8.0 reading is readable") and a note (e.g. personal data for the power of attorney). Rejected: an LLM mapping slots to categories per checklist (non-deterministic for 18 parts that a table covers).
- **Assignment is code over all triage categories.** Primary matches rank first, then good before degraded, then confidence; capped at `maxAttachments`. Unusable photos are never assigned; degraded ones are assigned with the issue in the reason and a quality flag when a slot has only degraded photos.
- **Status rules (flag, don't invent):** a slot filled only by secondary-category matches is `needs_human`, and so is a slot with a `verify` condition (until the inspector or the strong check confirms it). Only a primary match without a `verify` condition, or a strong-model confirmation, gives `filled`.
- **Strong-model double-check (sol, `strong=True`, prompt `slot_check.md`) runs only for required slots that are empty or hold only secondary matches.** Secondary-only slots: the placed photos are checked; rejected ones are removed. Empty slots: up to 4 candidates, chosen by code (same category family, e.g. `wall_penetration_outside` for `wall_penetration_inside`; `other`; low confidence; words shared with the slot text). A failed call leaves the slot as it was, never filled.
- **Evidence (cached luna triage, 48 catalog photos, free):** photo→slot pair recall 0.91 with all categories vs 0.74 with the primary only (12 correct pairs gained, 31 extra pairs); precision 0.59 against the catalog's single "best slot" per photo, which undercounts photos that honestly fit two slots (e.g. the roof "to cover" and "not to cover" parts get the same roof photos, because photos cannot tell the planner's intent). Required slots filled: 10/12; the two empty ones are the boiler nameplate (no nameplate photo in the catalog) and the inside wall penetration (luna called its only photo "outside"), exactly the double-check case. Leave-one-out (remove a slot's catalog photos): 4/11 slots still `filled` by other photos (both roof parts, heating system, outside wall penetration), 4/11 `needs_human`, 3/11 `missing`.
- **Sol double-check measured (2026-12-12, 32 sol calls, $0.21, `eval/slots_eval.py --check`):** full visit 12/12 required slots no longer `missing`. It found the only inside-wall-penetration photo that luna had called "outside" (now `filled`), confirmed the heat-pump indoor location on a secondary-only photo (`filled`), and for the boiler nameplate it saw the nameplate on three photos but said the text is unreadable, so the slot stays `needs_human` (a close-up retake is the right follow-up, not a missing-photo flag). Leave-one-out with the catalog photos removed: the three slots with no plausible photo stay `missing` (no invented fill); in four slots sol confirmed side-subject photos. A look at two of them: one is a real sol error (a roof with **PV** modules confirmed as solar thermal; triage prompt v1.0 predates the new `existing_pv` category), one is defensible (a house wall accepted as scaffolding area). Pruning also dropped one correct heat-pump-indoor photo. Accepted: the double-check removes false missing-photo flags at about $0.01-0.02 per checked photo; the PV/solar-thermal confusion goes to the B4 inspector and the next triage prompt version.
- Owner: workstream B.

## 2026-12-11 — Vision models: cheap model for routine work, strong model for critical decisions (B2, B3, B4)

- **Routine vision work uses `gpt-5.6-luna`, reasoning `low` (`COPILOT_VISION_*`). Critical decisions use `gpt-5.6-sol`, reasoning `low` (`COPILOT_VISION_STRONG_*`, `vision_json(..., strong=True)`).** "Critical" is defined by consequence: anything that becomes a checklist answer, a flag or a follow-up for the planner or the homeowner.
- **Who uses which model:**

  | Step | Model | Why |
  |---|---|---|
  | Photo triage (category + quality of every photo) | luna | Sorting only; the right category is among luna's categories for 46/48 photos |
  | Slot assignment | code | Rules over **all** triage categories (primary and secondary), never the primary alone |
  | Missing-photo double-check (a required slot looks empty) | sol | Luna's misses would become false "photo missing" flags; e.g. the only inside-wall-penetration photo was called "outside" by luna |
  | Inspector / photo facts (tile, cabinet signs, hidden main fuse, nameplate, meter digits) | sol | These become answers; sol caught the hidden main fuse on both covered cabinets and the blurred boiler label, luna rated them "good" |
  | Second independent reading of digits | luna | Two different models make less correlated errors than the same model twice; cheap |
  | Confirming "unusable, please retake" | sol | A retake request bothers the homeowner; rare |

- **Evidence (48 catalog photos, prompt v1.0 frozen before the first run, official OpenAI prices 2026-12-11):**

  | Model, reasoning | Category first choice | Among its categories | Cost / 48 photos |
  |---|---|---|---|
  | gpt-5.6-sol, low | 45/48 (94%) | 100% | $0.62 |
  | gpt-5.6-terra, low | 39/48 (81%) | 98% | $0.23 |
  | gpt-5.6-luna, low | 39/48 (81%) | 96% | $0.024 |
  | gpt-5.6-luna, medium | 38/48 | 98% | $0.028 |
  | gpt-5.6-luna, none | 38/48 | 96% | $0.023 |
  | gpt-5.4-mini, low | 36/48 (75%) | 98% | $0.095 |
  | gpt-5.4-nano, low | 33/48 (69%) | 75% | $0.025 |

  All models mark the finger/flare photo unusable and no good photo unusable. More reasoning did not help (luna none/low/medium: 38-39). Expected cost per 30-photo visit: about $0.35-0.40, paid once (cached).
- **Rejected:** sol everywhere (same cost per visit but spent on sorting); luna everywhere (misses hidden main fuse, blurred labels, would create false missing-photo flags); "escalate to sol when luna is unsure" (simulated on cached results: luna is confidently wrong, only 2 photos gained); terra (10x luna's cost, same accuracy); gpt-5.5 / gpt-5.4 (older, same price as sol / terra).
- **Open:** the inspector and the missing-photo double-check are not measured yet; B3 and B4 each get their own eval like triage. Report: `docs/research/photo-pipeline.md`.
- Owner: workstream B (decided with the user, 2026-12-11).

## 2026-12-11 — Photo triage design: OpenCV hard gates + one structured vision call per photo (B1, B2)

- **Code decides only the extreme cases; the vision model judges the rest.** Spike on all 48 photos: Laplacian variance < 40 (only the finger/flare photo, 16; next lowest 74), blown-out area > 8 % and mean brightness < 75 are safe gates. A sharp meter-display close-up (76) scores lower than a motion-blurred meter (175), so blur is not a code label.
- **Any doubt gives `degraded`, never `good`**; no model answer gives at most `degraded`; a model failure degrades the photo instead of failing the visit.
- **Accuracy is measured as "the catalog category is among the triage categories"**, with first-choice accuracy reported next to it. Many photos honestly show two slot subjects (a boiler and free floor space; a house side and its roof), and the slot assigner uses all categories. The original target of 90 % first-choice was the wrong measure.
- **Prompt v1.0 is frozen**; the 48 photos are our only labelled set, so later prompt versions are reported as "tuned on the same set" until synthetic test photos exist. No few-shot examples from the 48.
- **Quality-issue recall is low for every model** (20-50 % for blur, dark, reflection, obstructed, partial view against the catalog's labels, many of which the catalog calls minor). Accepted for triage; critical quality questions go to the strong model in the inspector.
- **Rejected:** CLIP/SigLIP zero-shot (no evidence on site photos, about 2 GB of PyTorch), pyiqa BRISQUE/NIQE (heavy, measures natural distortions, not fingers or covers), FFT blur (no gain over Laplacian in the spike), skin-colour finger detection (fires on wood and clay tiles).
- Owner: workstream B.

## 2026-12-11 — One photo category list for triage, slots and the Fact Store (B0)

- **`contracts/photo_categories.json` (17 categories) is the single source of photo category ids.** The announced-photo value `roof` was renamed to `roof_overview` (topics 0.2.0) so the announced-photo check matches triage. An announcement is mapped to a category only when it clearly fits; otherwise it is not recorded. Rejected: keeping `roof` and aliasing it in code (two names for one thing).
- Owner: workstream B.

## 2026-12-11 — Langfuse tracing of pipeline model calls (A1)

- **Every model call made through `copilot.llm` becomes a Langfuse generation, and the trace includes the downscaled photo.** It is the same Langfuse project as the Claude Code plugin, so agent sessions and pipeline runs can be read side by side when debugging and shown in the demo. The cost on each trace is our own estimate, so it matches the cost log.
- **Optional and fail-safe.** Tracing is off while `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` are empty, and `COPILOT_TRACING=0` turns it off even when they are set. Any SDK or network error is logged once and the run continues.
- **The tracing calls live in the wrapper**, so no stage has to know about tracing. A stage only wraps a visit in `llm.tracer.run(...)` to group its calls. Rejected: the `langfuse.openai` drop-in client, because it never sees cache hits, our stage and prompt names, or our cost estimate. Rejected for now: OpenTelemetry instrumentation of the OpenAI Agents SDK, because we have no agents yet; add it when the first agent loop lands.
- Owner: workstream A.
## 2026-12-11 — Merged branches stay on GitHub

- **After a merge only the local branch is deleted; the branch on GitHub stays.** Every merged PR keeps its full commit history on a named branch, so anyone (including the jury) can trace how a change was built, not only the squashed commit on `main`. `/fast_check` merged with `--delete-branch`, which had removed seven merged branches; they were restored from their PR head commits. The repository setting "Automatically delete head branches" is off. Rejected: deleting merged branches to keep the branch list short (traceability matters more during the hackathon).
- Owner: team.

## 2026-12-11 — `/check-and-merge`: batch-merge my open PRs

- **A human can type `/check-and-merge` to have an agent take all of their open PRs in order (stacked PRs after their base), solve conflicts with `main`, run the tests and squash-merge each one.** Several sessions open PRs in parallel; merging them one by one by hand was slow and conflicts piled up in the shared boards.
- **Conflicts are solved by merging `main` into the PR branch, never by rebasing**, so pushes are fast-forwards and no session's branch is ever force-pushed. The squash-merge hides the merge commits.
- **All work happens in a separate worktree**, because other sessions share the working folder and switch branches (a commit once landed on another session's branch that way).
- Shared logs keep both sides; the project map merges by point id; generated files are regenerated; code conflicts are solved only when both behaviours can be kept, otherwise the PR is skipped with a comment.
- Rejected: GitHub auto-merge (does not solve conflicts or run our tests; we have no CI), rebasing PR branches (needs force-push on branches other sessions may hold).
- Owner: team.

## 2026-12-11 — Product scope, any checklist, one photo vocabulary (C3b, review gaps 5-8)

- **A declined product suggests `not_applicable` for its sections.** In transcript 3 the customer postpones PV; without a notion of scope, every PV item would show as `missing` with follow-up questions. New topics `customer.wants_pv` and `customer.wants_heat_pump` take only `wish` and `stated` facts (a consultant's proposal is not the customer's decision). The item map links each item to a product from its block and segment names (code, at runtime). It is a suggestion the planner confirms, because section names are coarse: the meter cabinet and building sections of the PV block count as PV. Rejected: hiding the items (a wrong guess would silently drop required data); asking the model per item (cost, and no better evidence).
- **The item-topic map is built by code for any checklist.** Title hints (`data/catalog/item_topic_hints.json`, the former hand list) are matched by normalized title; option value maps are read from the option texts (Yes/Ja, No/Nein, ranges like `< 3 m` or `more than 8 m`, enum words), so a number lands in the checklist's own ranges instead of ranges copied into `topics.json`. Items without a hint go to an optional proposer whose topics and value map are validated in code and dropped when wrong. Short titles must match exactly ("Meter type" never borrows "Meter number"). Rejected: a model-only mapping (unverifiable at demo time); keeping ids or option texts in pipeline logic (breaks the "any checklist" requirement). The model proposer is not wired yet: `copilot.llm` (A1) has only `vision_json` so far and needs a text JSON call.
- **`contracts/photo_categories.json` is the only photo category vocabulary**, shared by triage, `evidence.photo_announced` and the catalog; `ctx.set_photo_categories` rejects other names. The fact store used `roof`, the catalog `roof_overview`, so announced-photo checks could never match.
- **Talk facts from a speaker with no role yet do not count** (fail closed). Before, an unmapped speaker counted as a present person, so a TV testimonial could answer items until someone mapped it.
- **Architecture stage 7 corrected**: choice items are drafted from claims in code; the LLM writes Freetext wording and handles items without topics.
- Owner: team (C3).

## 2026-12-11 — LLM wrapper budget: prices in .env, fail closed, per-machine share (A1)

- **Model prices live in `.env` next to the model names; an uncached call without prices is refused.** Without a price the spend is unknown and the guard cannot work. Rejected: a price table in code (model names would be hardcoded, AGENTS.md rule 9).
- **Each laptop has its own limit (`COPILOT_MACHINE_BUDGET_USD`, default 15).** The cost log is a local file, so a guard can only see local spend; four machines x 15 USD stays inside the 60 USD team limit. Rejected: a shared cost log service (setup time).
- **Cache key uses the original image hash plus downscale settings**, not the re-encoded bytes, so a Pillow upgrade does not invalidate the cache.
- Owner: workstream B (built for photo triage), reusable by everyone.

## 2026-12-11 — Fact Store: disputes are visible conflicts, voice notes are verified (C3 fixes)

- **A claim won by precedence against a different source becomes a `conflict` item with a suggestion.** The kickoff deck shows "Hot water supply: Conflict" as expected output, so a silent "filled" plus a side flag was too easy to miss. The claim stays `resolved` (code and history unchanged); `draft_for_item` maps `crossSourceDisagreement` to `conflict`, preselects the stronger side (`suggested`) and lists the other side in `alternatives` (new optional field in `filled_checklist.schema.json`). Rejected: a new claim status (would ripple through resolver, schema and every consumer for no extra information); keeping `filled` (fails demo step 3).
- **Multi-valued topics flag sources that share no value.** "A small heater under the sink" vs. a tank photo was ticked as both without any signal. Both can be true (transcripts 1 and 3 have tank and heater), so the union stays the suggestion and the planner confirms. Rejected: letting the photo win (would drop a real second system).
- **Planner edits settle disputes**: the latest edit wins (two edits no longer tie into a conflict), a claim won by `user` has no `crossSourceDisagreement`, and on multi-valued topics an edit replaces the set.
- **Same-speaker corrections only when the later statement is at least as strong.** A later guess must not erase an earlier measurement; precedence decides instead.
- **Voice notes are verified like transcripts.** Speech-to-text segments live in `VisitContext.voice_notes[file]`, are cited by (file, segments) and checked verbatim; the speaker is the consultant. Rejected: merging voice notes into the transcript segment list (indices would shift and collide).
- Owner: team (C3).

## 2026-12-11 — Project map: one JSON file, a generated page, checks against the code (D6)

- **`docs/project_map/map.json` is the source of truth; `scripts/build_project_map.py` renders one self-contained HTML page** with every area, component and point coloured by status. Standard library only, so it runs on every machine and inside a hook in well under a second.
- **Every done point carries a `detect` rule** (file exists, grep, code lines, test count). The build flags "done but the check fails" and code, skills or tasks that are not on the map, so the map cannot drift into wishful thinking.
- **A project Stop hook rebuilds the page after every turn** and asks the agent once per change set to update the map when 15+ lines of code changed without a map edit. Rejected: a hook on every file edit (noisy, slows agents), and a prompt-type LLM hook (costs tokens on every turn).
- **`index.html` is gitignored.** It changes on every build (timestamp, branch), so committing it would cause constant diffs and merge conflicts. Rejected: committing it so it opens without Python (every teammate has Python).
- Rejected: GitHub Projects or a Kanban board (not tied to the code, nobody updates it under time pressure), Mermaid in Markdown (no filtering, no drill-down, no checks).
- Owner: team.

## 2026-12-11 — Fact Store implementation choices (C0, C3)

- **Own number and id normalizer, no new dependency.** We tested `text2num` (alpha2digit) on 16 phrases from our transcripts: it handles plain cardinals but returns "7 40" for "seven forty", ignores "two oh two" and mangles spelled meter ids ("2 04 9 3 7"). Our normalizer (`fusion/normalize.py`) reads colloquial pairs by unit, keeps alternative readings as candidates, and is tested on every phrase in the transcript digests. Rejected: text2num, word2number (cardinals only).
- **Deterministic precedence, not truth discovery.** Libraries like `truthdiscovery` (TruthFinder) learn source trust from many sources per variable; we have 1-3 sources per topic and a known trust order, and the jury needs a rule it can read (`claim.rule`). Rejected: TruthFinder-style iteration.
- **Digits read from a photo need OCR agreement or a second source**, otherwise `needs_human` (`ResolveSettings.require_ocr_for_photo_digits`). A wrong meter number is worse than an empty one.
- **Same-speaker corrections are automatic only on disagreement**; agreeing repeats corroborate. Cross-speaker corrections go through precedence.
- **Item-topic map is generated** from titles and option texts (not ids) and validated against the checklist; a value without a checklist option becomes `needs_human`, never a forced option.
- Owner: team (C0/C3).

## 2026-12-11 — All work through branches and pull requests

- **Every change goes through a task branch and a pull request; a human squash-merges.** Four people plus several coding agents work in parallel against shared contracts; PRs keep `main` runnable, make every change reviewable, and give the jury a readable history. Rejected: committing to `main` directly (too risky with agents), long-lived personal branches (painful merges under time pressure).
- Owner: team.

## 2026-12-11 — Setup decisions (initial, change freely with a new entry)

- **Python backend, React + TypeScript frontend.** Python is the fastest path for vision, image metrics and evaluation; React + TypeScript matches Reonic's own stack and lets us reuse `checklist.types.ts` directly. Rejected: all-TypeScript (weaker image and eval tooling), Streamlit (too limited for the evidence UI that "user fit" needs).
- **uv for Python, npm for the frontend.** Both are installed on the team machines. Rejected: conda, pnpm.
- **Facts as the intermediate layer** between sources and checklist items, so a different checklist only changes the final mapping step. Rejected: asking the model to fill the checklist directly from raw inputs (one giant prompt, explicitly penalized).
- **Deterministic grounding verifier in code.** Quotes must match the transcript verbatim. Rejected: trusting model-provided quotes.
- **Raw organizer data stays out of git**, recreated with `scripts/setup_data.py`. The repository may become public for submission; derived catalogs and our own test data are committed. Rejected: committing the 40 MB of images.
- **Plan for Saturday 23:59 submission** because the kickoff deck says so, although CONTEXT.md says Sunday. Confirm on site.
- **Model names live in `.env`**, chosen at kickoff by measuring quality and cost on two test visits. Record the choice here.
