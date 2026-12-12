# Evaluation

How we test: `docs/EVALUATION.md`. Results of each run: `eval/results/<timestamp>/` (gitignored).

## Run it

```bash
cd backend
uv run python ../eval/run_eval.py                      # all visits in data/testcases/, from the LLM cache ($0)
uv run python ../eval/run_eval.py --only c-001,p-002   # some visits (substring of the folder name)
uv run python ../eval/run_eval.py --label after-c4     # name the result folder
```

Needs `data/raw/`, `.env` and the LLM cache `.cache/llm`. It never spends: uncached calls are refused by the budget
guard and counted in the report ("Calls refused by the zero budget"). To fill the cache for a new visit, run the
pipeline once with `--max-usd` (ask first). Output: `eval/results/<time>-eval[-label]/report.md`, `metrics.json` and
the pipeline runs under `runs/`. How items are counted: `docs/DECISIONS.md` ("Eval runner: how answers are counted").
Test-case integrity: `backend/tests/test_testcases.py`.

Per-stage evals: `triage_eval.py` (B1/B2), `slots_eval.py` (B3), `inspect_eval.py` (B4).

## Latest results

**Voice notes end to end (#110, 2026-12-12, on main ceaf340, cache only, $0):** 11 visits with the new
`v-001-hoffmann-voice-memo` (c-001 + a 38 s memo through speech-to-text; first paid run $0.058). inventions 0 of 180;
evidence 790/790 (voice-note quotes checked too); status right 277/333; fully right **256/333**; conflicts 3/3; flags
30/46; voice notes not transcribed 0. v-001: 26/26 answered, 23 fully right, 0/10 invented, flags 5/6; vs c-001 the
memo fills § 14a (Module 1, memo at 8.5 s), the passage (68 cm stair, memo at 22.6 s, "Access too narrow") and turns the
control box into a conflict (memo relay vs meeting EEBUS). The 10 earlier visits score exactly as on main ceaf340; free-
text notes no longer dispute each other, so 3 unscored note items in p-001/p-003 go from conflict to filled. Report:
`eval/results/<time>-eval-voice-v001-rebased/report.md` (local).

**After the passage-width fix (#94, 2026-12-12, main bc36659, cache only, $0):** inventions 0 of 165; evidence 672/672;
answered 287/307; status right 234/287; fully right **209/287**; choice 65/94; Freetext text match **23/52**; conflicts
2/2; flags 25/40. c-003's narrowest passage reads 76 × 185 cm again; c-002 and p-001 also fill the roof pitch of 28
degrees, from the drone reading that corrects "about twenty-five" (right, though not in the key). Report:
`eval/results/<time>-eval-width-fix/report.md` (local).

**After extract prompt v3 and a transcript cache refill (2026-12-12, main b9d0cf1, cache only, $0; the refill cost $6.69):**
inventions 0 of 165 answered at-risk items; evidence 669/669; scored items answered 287/307; status right **234/287**
(82%); fully right 208/287; choice right 65/94; Freetext text match 22/52; conflict recall 2/2; flag recall 25/40. All
five spoken timelines are right (c-002, p-001, s-002: 4-6 months; c-003, p-003: 2-3 months). c-003's passage flag went
off, correctly: the old hit was a "not measured" gap reminder, and 76 × 185 cm is within the limits. The 76 cm width was
read but held back by grounding as an unverified correction until #94. Report: `eval/results/<time>-eval-refill-v3/report.md` (local).

**After the c-003 timeline fix (2026-12-12, `fix/C2-timeline-rest` on main 2677d63, cache only, $0):** inventions 0;
evidence 657/657; status right **230/287** of answered (was 229), 230/307 of all scored (75%); fully right 206/287; choice
right 63/94; Freetext text match 22/52; flag recall 26/40. The corrected timeline is right in c-003, p-003 and s-002;
c-002/p-001 still show "as soon as possible" until the prompt change and a transcript cache refill. Report:
`eval/results/<time>-eval-tl-c003/report.md` (local).

**After the corrected-timeline fix (2026-12-12, `fix/C2-corrected-timeline` on main 48a9669, cache only, $0):** inventions
0; evidence 656/656; status right **229/287** of answered (was 228), 229/307 of all scored (75%); fully right 205/287 (was
203); choice right **62/94** (was 60); conflict recall 2/2; flag recall 26/40; Freetext text match 22/52. The corrected
timeline is right in p-003 and s-002; c-002/p-001 still show the stale "as soon as possible" and c-003 stays missing (the
model did not link those corrections; a prompt change needs a paid cache re-fill). Report:
`eval/results/<time>-eval-timeline4/report.md` (local).

**After the s-002 meter id fix (2026-12-12, `fix/C2-s002-meter-number` on main d44bae7, cache only, $0):** inventions 0;
evidence 655/655; status right **228/287** of answered (was 226), 228/307 of all scored; fully right 203/287; choice right
60/94; conflict recall 2/2; flag recall 26/40; Freetext text match **22/52** (was 20). Every spoken meter number in the
test visits is now filled. Report: `eval/results/<time>-eval-s002b/report.md` (local).

**After the C2 grounding fixes (2026-12-12, `fix/C2-ground-keeps-true-facts` on main 51d1185, cache only, $0; same transcript
cache):** inventions 0 of 165 answered at-risk items; evidence 652/652; scored items answered 287 of 307; status right
**226/287** of answered (79%, was 216), 226/307 of all scored (74%); fully right 201/287 (was 188); choice right 60/94
(was 59); conflict recall 2/2; flag recall 26/40. Freetext status right 23/58 (was 13), text match **20/52** (was 8):
spelled-out meter ids, customer wishes without an object key, and a far context the quote names again are now kept.
Still missing: s-002's meter number (correction check, spelling alphabet), the corrected timeline in c-002/p-001 (its
context is 7 turns back and shares no word with the answer) and the date of birth (no topic for personal data).
Report: `eval/results/<time>-eval-c2-review/report.md` (local).

**With transcript facts (2026-12-12, main 461c65a, cache only, $0; transcript cache filled once with sol for $6.89):**
inventions 0 of 165 answered at-risk items; evidence 634/634; scored items answered 172 -> **287 of 307** (94%); status
right 216/287 of answered (75%), 216/307 of all scored (70%); fully right 188/287; choice right 59/94; conflict recall
**2/2**; flag recall 26/40. Image 62/62 and Signature 66/66 status right. Main gap: Freetext, status right 13/58 and
text match 8/52. Most misses are facts the conversation states but stage 5 refuses (meter numbers spelled out without
"meter number" in the same turn, customer wishes with no object key, values whose context is more than 3 segments away)
or has no topic for (date of birth, personal data). Report: `eval/results/<time>-eval-talk-sol/report.md` (local).

**After C4 item answering (2026-12-12, `feat/C4-item-answerer` after review, cache only, $0):** inventions 0 of 97 answered at-risk
items; evidence 443/443; scored items answered 128 -> 172 of 307; status right 148/172 of answered (86%); conflict recall
1/2 (p-001 tile). The 5 hot water Checkboxes are `needs_human` until transcript facts exist (photos see the tank, not the
instantaneous heater the key adds at c-001, c-002, p-001, p-002). Radio/Checkbox/Freetext answers come only from photo facts in this eval: the LLM cache holds no
transcript (text) calls, so talk-only items are left out and the 19 status misses are all `needs_human` where the key
wants a value said in the conversation (distance, property type, existing PV, hot water volume). The table below is the
earlier photo-only baseline.

Measured on 2026-12-12 after the LLM cache was rebuilt (one-off paid run, $3.12 for all 10 visits), then scored
cache only, $0: 10 visits (dev: c-001, c-002, p-001, s-001, x-001; held out: c-003, p-002, p-003, a-001, s-002).
Report: `eval/results/<time>-eval-rebuilt-cache/report.md` (local, not committed).

| Metric | Development | Held-out | All |
|---|---|---|---|
| Invention (target 0) | 0 of 7 answered at-risk items (49 not answered) | 0 of 20 (94 not answered) | 0 of 27 answered at-risk items (143 not answered) |
| Evidence validity | 93/93 | 112/112 | 205/205 |
| Coverage: scored items answered | 29/161 (18%) | 33/146 (23%) | 62/307 (20%) |
| Status right, of answered | 29/29 | 33/33 | 62/62 |
| Answered items fully right (status + exact slots) | 21/29 | 25/33 | 46/62 (74%) |
| Choice / freetext answered | 0 (93 not answered) | 0 (65 not answered) | 0 (158 not answered) |
| Slot precision / recall | 77% / 75% (6 slot items not answered, x-001) | 73% / 100% | 75% / 86% |
| Conflict recall | 0/1 (not answered) | 0/1 (not answered) | 0/2 |
| Flag recall | 6/21 | 7/19 | 13/40 |
| Output items not in the key (not scored) | 33 (6 filled) | 43 (13 filled) | 76 (19 filled) |
| Calls (cache) / refused | 214 (214) / 0 | 211 (211) / 0 | 425 (425) / 0 |

Rescored after the meter 2.8.0 fix (cache only, $0): inventions went from 6 to 0. Three were the 2.8.0 slot at s-001,
s-002 and a-001 (now emptied when the inspector saw no 2.8.0 register). The other three were a contradiction in the
a-001 key: the meter 1.8.0 and service-box items were listed `needs_human` with their photos and also must-not-fill.
The 6 unanswered slot items are x-001's reworded part titles (accepted limit below).

Only Image items are answered today; all evidence is photo evidence, so the transcript quote check has nothing to
check yet. Choice, freetext, conflict and most flags wait for C2, C4 and C5. The invention count tests only the 27
at-risk items the pipeline answered; the other 143 (mostly signatures and transcript items) test nothing until C4.

**Held-out photo items are not independent today:** p-002 uses c-001's 12 photos, and c-003 and p-003 share 5
photos with c-001, so held-out numbers for Image items partly repeat development numbers.

## Known weak spots

Fill from real failures only.

- **A checklist with reworded titles is listed in full but almost nothing is answered** (`x-001`, 2026-12-12, `fix/A2-every-item-status`, cache only): all 24 scored items are in the output now (they used to be dropped), 0 inventions, status right 5/24. The 14 Radio/Checkbox/Freetext items match no title hint (`build_item_topic_map` has no proposer in the pipeline; hints need an exact title or similarity >= 0.88), so each is `needs_human` with "The copilot cannot read this question ...". 7 of 8 Image items have no category map entry (line below), so each is `needs_human` with an empty slot and "No photo category is known for ...". Required ones get a consultant follow-up. Conditional items whose controller is not answered stay `needs_human` with no guess (the key wants 2 of them `not_applicable`). Answering them needs a topic proposer for unknown titles (a model call, not cached).
- **Primary-placed unreadable meter photo raises no retake flag** (`a-001`): the glare photo `dojgfx` is placed in both 1.8.0 slots as a primary match, so the strong double-check (only for empty or secondary-only slots) never runs, the slot stays `needs_human` with "To confirm on the photo", and no retake flag or follow-up asks for a new photo, although the consultant says "I can't read anything" (#66).
- **Triage calls obstructed or composited photos `good`** (`a-001`): `rmd9u5` (coats in front, lower compartment locked), `y6e1xe` (label and side thirds blurred) and `qonin4` (blurred side thirds) have no quality issue, so the photo quality checklist items get no signal from them.
- **One photo of one house face resolves presence topics to False** (`a-001`, Fact Store): from the front street view `qonin4`, `pv_existing.present` and `solar_thermal.present` resolve `False` (absent_observed beats talk by precedence). In a-001 the homeowner hedges about a balcony panel (#60); once C2 writes that fact, the observed "no PV" would outrank the hedge and fill "No", an invention by the key. Same family as the c-002 solar thermal weak spot.
- **Power of attorney photo items come out `missing`, not `needs_human`** (`a-001`): Image assembly does not apply the personal-data rule (AGENTS.md rule 5) to the power-of-attorney slots.

- **Under-sink instantaneous heater read as a small storage tank** (`vytndz`, visit `c-001`, 2026-12-12): sol at low and at xhigh effort says `storage_tank` at medium certainty. It goes to a human (0.45 < 0.5), so it is not a wrong filled answer, but the right value is never proposed.
- **Secondary-category photos join a slot** (`c-001`): the outside wall-penetration photo `djus69` (triage secondary `hp_outdoor_location`) is placed in "Heat pump location outdoors" as a secondary match. Shown with `primary: false`; lowers slot precision.
- **Slot double-check needs new calls for every new photo set** (`c-001`): with `--max-usd 0` the strong-model check of the empty nameplate slot is refused (`BudgetExceeded`) and the slot note says it was not double-checked. Run once with a small `--max-usd` to fill the cache (c-001: 4 calls, $0.033; it found the nameplate on the boiler photos, too small to read, so the item is `needs_human` with a retake).
- **A required photo slot for a system the house does not have is flagged as missing** (`c-002`): the checklist makes "Photos of the solar thermal system" required without a condition, slots run before the photo facts, and the house has no solar thermal (`solar_thermal.present` resolves False from a roof photo only after stage 4). The planner sees "Required photo missing: solar thermal". **Still flagged, by rule** (C4 slot re-check, `feat/C4-slot-recheck`): photos that did not see a system never make its slot not applicable, so in the cache-only eval the slot stays missing at c-002, p-001, s-002 and a-001 with the note "Not seen on N photos; confirm whether there is a solar thermal system". It becomes `not_applicable` once the planner or a clear statement says there is none (needs transcript facts, not cached yet) and nothing opposes it.
- **Secondary matches add extra photos to slots** (`c-002`, `c-003`): the glare meter photo `dojgfx` joins the open-cabinet slot, `pg4729`/`djus69` the outdoor slot, the collector close-up `n1y805` the tile slot. All `primary: false`; statuses stay right.
- **Heavily reworded part titles are not matched to photo slots** (`x-001`): 8 parts are renamed beyond "same words" or a long-prefix match, so they get no slot (a warning lists them). Accepted limit: a real Reonic checklist built from the same blocks keeps the titles; no fuzzy matching, which attached wrong slots in review.
- **Transcript items, signatures and transcript flags are not answered yet** (`c-001`: 19 of 25 scored items; `c-002`: 31 of 39; `c-003`: 28 of 34; the perturbed visits test only transcript changes, so their main checks wait too): stages C2 transcript facts, C4 item answering and C5 flag rules are not built. Photo items: 6 of 6 statuses right, no must-not-fill item filled.
- **Slot double-check refused from the cache** (`c-003`, `p-003`, eval 2026-12-12): the strong-model check of `o3qo1s` for "Wall penetration, outside" is not cached, so the zero budget refuses it (`BudgetExceeded` in the slot note). The slot stays `needs_human` (not scored in these keys). Fill the cache once with a small `--max-usd` to remove it.
- **Missed flags** (eval 2026-12-12 after `fix/C5-flag-recall`, 31/40): x-001 nameplate, collector and neighbour (the reworded checklist maps to no topics without the paid proposer); c-002/p-001 light well and ceiling (no fact: the boiler-room ceiling "two oh two" is never proposed, there is no light-well topic); c-003 side passage 60 cm (no outdoor-passage topic); p-003 balcony kit (not in its cached transcript facts). Fixed by that branch: collector count (c-001, p-002), balcony kit and solar thermal (c-003, p-003), unreadable 1.8.0 photo (a-001).
- **Outbuilding roof facts are recorded on the main roof** (`s-002`, 2026-12-12): the stable's corrugated fibre cement roof `j2dsl7` gives `roof.tile_type = corrugated_fibre_cement` and `roof.asbestos_suspect = true` on `roof:main`, next to the house's beaver tails (`n3dyrx`, `qonin4`) and `asbestos_suspect = false`. Both claims become photo-vs-photo `conflict`s, so the tile conflict the key expects (hedged talk vs photo) is reached for the wrong reason, and the asbestos claim is a conflict instead of a clear flag on the outbuilding. Cause: `backend/src/copilot/photos/inspect.py:238` (`to_fact_in` sets no entity) and `backend/src/copilot/fusion/gate.py:46` (defaults to `<type>:main`). Needs an entity per photo (e.g. `roof:outbuilding`) from triage or the inspector.
- **Fixed: the meter 2.8.0 slot was offered every meter photo** (`s-001`, `s-002`, `a-001`): a meter photo now leaves the 2.8.0 slot when the inspector reports the 2.8.0 register as not determinable (`slots.drop_unseen_registers`, after stage 4). The slot is then `missing` with no value; the 2.8.0 photo is optional, so no flag. Not yet: `not_applicable` when the house has no PV (needs resolved facts, C4). Still open: the tester reads `z587n9` (a-001, s-001 service box) as a water meter in a dark basement; the key says a closed box, so it stays `needs_human` for a human.
- **Secondary matches again** (`s-001`, `s-002`): `a7y88l` in the open-cabinet slot, `o3qo1s` and `djus69` each in the other's slot (outdoor location / wall penetration outside), `j2dsl7` (stable roof sheets) in the roof-tile slot, `r6syot` in the open-cabinet slot. All `primary: false`; the statuses stay right.
- **Synthetic visits, transcript side** (`s-001`: 21 of 27 scored items need the transcript, `s-002`: 18 of 20): not answered until C2/C4/C5; no item and no must-not-fill item filled. The comparison above is from a cache-only run made before the LLM cache was lost on 2026-12-12; a rerun now needs paid calls.
