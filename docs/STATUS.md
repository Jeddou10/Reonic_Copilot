# STATUS — the team's shared memory

**Every agent and every teammate reads this first and updates it last** (see `.claude/skills/session-handoff/SKILL.md`).
Keep it short. Replace stale lines instead of appending forever. Times are Munich time.

## Now

- Phase: **building** (Sat 12 Dec, 00:30). On `main`: Fact Store, LLM wrapper (two vision tiers) + Langfuse tracing, photo quality gates, B2 photo triage, B3 slot assignment. **No open PRs.** Still stubs: ingest, transcript, grounding, checklist assembly, flags, refine, API, orchestration, frontend.
- Next milestone: **M1 walking skeleton** — one test visit goes through every stage end to end, even with naive stages.
- Submission: **Sat 12 Dec 23:59** per kickoff deck (CONTEXT.md says Sunday). **Confirm with Reonic on site, then fix this line.**

## Milestones

| Id | Target time | Definition of done | State |
|---|---|---|---|
| M0 | Fri 19:00 | Repo, docs, data catalogs, skills ready | done |
| M1 | Fri 23:59 | Walking skeleton end to end on one composed test visit; UI shows the checklist | todo |
| M2 | Sat 12:00 | Minimum requirements: filled checklist, evidence, flags, refine loop | todo |
| M3 | Sat 18:00 | Eval numbers on all test visits; photo quality check; voice note | todo |
| Freeze | Sat 20:00 | Feature freeze: only fixes, numbers, video, deck | todo |
| Submit | Sat 23:59 | Video, repo with README, deck submitted | todo |

## Owners (fill in names)

| Workstream | Owner | Scope |
|---|---|---|
| A. Core platform | _name_ | LLM wrapper, checklist engine, pipeline orchestration, grounding verifier, API, eval runner |
| B. Photos | _name_ | Quality metrics, classification, slot assignment, photo facts |
| C. Conversation | _name_ | Speaker roles, transcript facts, fusion and conflicts, flags, voice notes |
| D. Product | _name_ | Frontend, refine loop UX, test visits, demo video and deck |

## Blockers and open questions

- Models: **vision decided** (luna for routine work, sol for critical decisions, see DECISIONS.md 2026-12-11). Text and speech-to-text models still open.
- Confirm the submission deadline and channel with Reonic.
- Ask Reonic: is there a preferred output format for importing into Reonic? Any real-world flag list they care most about?

## Handoff log (newest first, keep at most 10 lines)

- Sat 12 Dec — Synthetic visits (`data/D-synthetic-visits`): `s-001-sommer-gas-to-heatpump` (semi-detached, gas -> heat pump; 27 scored + 7 signatures, 15 must-not-fill) and `s-002-brandl-farmhouse-pv-wallbox` (farmhouse PV + battery + wallbox, **held out**; 20 scored + 7 signatures, 20 must-not-fill): fact_sheet.md, hand-written transcript (no LLM), catalog photos. Held-out set now c-003, p-002, p-003, a-001, s-002. Pipeline run from the cache ($0, before the cache was lost): photo statuses right except extra secondary photos in slots; transcript items wait for C2/C4/C5. **Pipeline weak spots found (not fixed, testing team):** photo facts from an outbuilding roof land on `roof:main` (`photos/inspect.py:238` `to_fact_in` sets no entity, `fusion/gate.py:46` defaults to `<type>:main`), so s-002's asbestos stable roof turns tile type and asbestos into photo-vs-photo conflicts; the meter 2.8.0 slot is offered every meter photo (`photos/slots.py:113`, `needs_human` at :144) even for a Ferraris meter at a house without feed-in.
- Sat 12 Dec — Adversarial + other-checklist visits (`data/D-adversarial-other-checklist`): `a-001-hedges-bad-photos` (held out; own fictional transcript + 6 bad photos; from the cache, $0: nothing invented, 8 of 35 statuses right, all photo items right except power of attorney `missing` vs `needs_human`; meter-glare retake and main-fuse flags not raised). `x-001-hoffmann-other-checklist` (own checklist, new ids, 3 conditionalActions): **the pipeline answers 0 of 25 items on it**: Image parts get no slot (`photos/slots.py:84-91` looks parts up only by id in `data/catalog/slot_category_map.json`; unmatched Image items are then left out of the output, not even `missing`, `slots.py:361`), 0 of 14 other items get topics (`pipeline.py:147` calls `build_item_topic_map` without a proposer; title hints need >= 0.88 similarity, `fusion/mapping.py:36,125-140`), and no code reads the checklist's `conditionalAction` (`checklist/__init__.py` is a docstring; #43's `onlyIf` comes from title hints, not from the checklist). The slot fix is in progress in another session; x-001 is its regression test. Details: `eval/README.md`.
- Sat 12 Dec — Photo slots for any checklist (`fix/B3-slots-any-checklist`): a checklist with other part ids got no photo slots (map keyed by the example's ids). Parts are now found by title when the id is unknown (same words, or a long title the part title extends; never a near match, so indoor/outdoor and 1.8.0/2.8.0 stay apart).
- Sat 12 Dec — Fact Store item drafts (#43): **contract (additive):** `ItemTopicLink.onlyIf {topic, equals}` and `ItemTopicLink.partialFill` in `contracts/fact_store.schema.json`. "If meters are merged: both meter numbers" is suggested `not_applicable` when `meters.merge_needed` is false (c-001 mustNotFill) and never filled while unknown. The four catch-all Freetext items fill from their settled parts; unsure parts go to `draft.unsure`. **C4:** mention an unsure value only as unconfirmed, cite its factIds, add a follow-up.
- Sat 12 Dec — Fact Store, lowest passage point (#41, `fix/C3-passage-lowest-point`): `aggregate: min` on `hp_indoor.passage_height_cm`/`passage_width_cm`; transcript 3 now gives 185 (the beam), not 198. **C2 extractor authors:** on these two topics a self-correction MUST carry `supersedes`, else the lower value wins silently. Points from different observers set `crossSourceDisagreement`. Next in C3: same-speaker second meter id / second tank read as a correction; retracted numbers ("Thirty-five degrees. Not forty.") still verify; Freetext items downgraded by one unsure part; conditional item "If meters are merged" filled.
- Sat 12 Dec — Perturbed visits (`data/D-perturbed-visits`): p-001 (T1 without the tile correction: expected `conflict`), p-002 (T3 distance 3.60 -> 6.20 m, held out), p-003 (T2 without the meter walk-through: 23 must-not-fill items, held out). Held-out set now c-003, p-002, p-003. From the cache ($0): photo items right, nothing invented. Their transcript checks wait for C2/C4/C5.
- Sat 12 Dec — Composed visits done (`data/D-composed-visits-2-3`): `c-002-becker-hp-pv` (transcript 1) and `c-003-fischer-pv-battery-hp` (transcript 2, **held out**). From the cache ($0): every scored photo item right except c-002 heating (key aligned: no nameplate visible -> `missing`), nothing invented in all three visits. Weak spot: c-002 gets "Required photo missing: solar thermal" at a house without one (needs C2/C4). Transcript items wait for C2/C4.
- Sat 12 Dec — First test visit `data/testcases/c-001-hoffmann-heatpump` (composed: transcript 3 + 12 catalog photos that fit the house; traps: 2 collectors on the photo vs 3 said, no nameplate photo, one unusable photo). Pipeline from the cache ($0): 6 of 6 photo items right, nothing invented, nameplate and unusable flags raised; 19 transcript items, signatures and 2 flags wait for C2/C4/C5. Weak spots in `eval/README.md`. Slot double-check run ($0.033): the nameplate is on the boiler photos but unreadable, so the heating photo item is `needs_human` with a retake (answer key corrected from `missing`).
- Sat 12 Dec — Full pipeline run on the 48 photos + transcript 1 (cache only, $0, 190 calls, 0 contract errors): 16 of 62 items answered (photo items only; stages 5-8 not built), 14 resolved claims, 7 conflicts (photos from several houses). Found and fixed (`fix/B4-unclear-pv-blocks-absent`): the unclear PV roof was outvoted into a confident "no PV"; an unclear panel photo now gives a conflict / needs_human instead. No real test visit exists yet in `data/testcases/`.
- Sat 12 Dec — Inspector fallback to sol at xhigh effort (`feat/B4-xhigh-fallback`): digit photos go to xhigh first; photos in required slots go there when degraded, unsure, blurry/dark/glare, or when the low call fails; xhigh wins per topic, low fills the topics xhigh left open. Eval: 29 agree, 0 wrong, readings 3/3, $3.81 per 46 photos uncached (was $1.21). gpt-5.5-pro rejected (no gain at 25x). `inspect.json` photos have `steps[]`. 323 tests pass.
- Sat 12 Dec — PV vs solar thermal (branch `fix/B4-pv-vs-solar-thermal`): `copilot.photos.panels`. Sol reports the cues (cell grid, pipes, glass tubes), and code decides the kind; used by the slots and the inspector. The real collectors are confirmed. The PV roof stays `unclear` even on a zoomed crop; the image is ambiguous, so it goes to a human. Inspector eval complete: 28 agree, 0 wrong. Note: #24's topics.json wording invalidated 6+ cached inspector prompts (hot water, outdoor unit). Do a `--max-usd 0` dry run before any paid eval.
- Sat 12 Dec — Fact Store: #24, #28-#31, #33 and #36 are on `main`. #36 fixed #33's open items: fillers/brackets/"point" after a length or power unit ("a metre, uh, twenty" was 20 m) are refused; "Seventy from the meter box" with `unit: cm` is read again (the noun "meter" no longer hides the declared unit); a kWp wish in watts and a label before digits ("kWh 48213") are read. Branch `fix/C3-roundtrip-own-unit` (#39): a number said with its own unit verifies only through that unit (8000 for a kWp wish no longer passes against "Eight thousand watts", nor 70 m against "seventy centimetres"). Nothing open from #33 after this.
