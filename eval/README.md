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

**Not measurable now (LLM cache lost on 2026-12-12):** the shared `.cache/llm` was deleted by accident, so a
cache-only run gets no model answers (every call refused, every photo item `missing`). The numbers below were
**measured on e36e4ad before the cache loss**, 6 visits (dev: c-001, c-002, p-001; held out: c-003, p-002, p-003),
cache only, $0. The runner now also reports "answered items fully right", "slot items not answered" and "output
items not in the key"; those rows were not measured before the loss.

| Metric | Development | Held-out | All |
|---|---|---|---|
| Invention (target 0) | 0 of 3 answered at-risk items (31 not answered) | 0 of 4 (44 not answered) | 0 of 7 answered at-risk items (75 at risk not answered) |
| Evidence validity | 80/80 | 97/97 | 177/177 |
| Coverage: scored items answered | 22/103 (21%) | 18/84 (21%) | 40/187 (21%) |
| Status right, of answered | 22/22 | 18/18 | 40/40 |
| Choice / freetext answered | 0 (60 not answered) | 0 (44 not answered) | 0 (104 not answered) |
| Slot precision / recall | 75% / 100% | 87% / 100% | 80% / 100% |
| Conflict recall | 0/1 (not answered) | n/a | 0/1 |
| Flag recall | 4/13 | 5/12 | 9/25 |
| Calls (cache) / refused | 143 (143) / 0 | 147 (147) / 2 | 290 (290) / 2 |

Only Image items are answered today; all evidence is photo evidence, so the transcript quote check has nothing to
check yet. Choice, freetext, conflict and most flags wait for C2, C4 and C5. The invention count tests only the 7
at-risk items the pipeline answered; the other 75 (mostly signatures and transcript items) test nothing until C4.

**Held-out photo items are not independent today:** p-002 uses c-001's 12 photos, and c-003 and p-003 share 5
photos with c-001, so held-out numbers for Image items partly repeat development numbers.

## Known weak spots

Fill from real failures only.

- **Under-sink instantaneous heater read as a small storage tank** (`vytndz`, visit `c-001`, 2026-12-12): sol at low and at xhigh effort says `storage_tank` at medium certainty. It goes to a human (0.45 < 0.5), so it is not a wrong filled answer, but the right value is never proposed.
- **Secondary-category photos join a slot** (`c-001`): the outside wall-penetration photo `djus69` (triage secondary `hp_outdoor_location`) is placed in "Heat pump location outdoors" as a secondary match. Shown with `primary: false`; lowers slot precision.
- **Slot double-check needs new calls for every new photo set** (`c-001`): with `--max-usd 0` the strong-model check of the empty nameplate slot is refused (`BudgetExceeded`) and the slot note says it was not double-checked. Run once with a small `--max-usd` to fill the cache (c-001: 4 calls, $0.033; it found the nameplate on the boiler photos, too small to read, so the item is `needs_human` with a retake).
- **A required photo slot for a system the house does not have is flagged as missing** (`c-002`): the checklist makes "Photos of the solar thermal system" required without a condition, slots run before the photo facts, and the house has no solar thermal (`solar_thermal.present` resolves False from a roof photo only after stage 4). The planner sees "Required photo missing: solar thermal". Waits for C2 (the homeowner's "No, nothing here") and C4 assembly; not decided from one roof photo, which may not show every roof face.
- **Secondary matches add extra photos to slots** (`c-002`, `c-003`): the glare meter photo `dojgfx` joins the open-cabinet slot, `pg4729`/`djus69` the outdoor slot, the collector close-up `n1y805` the tile slot. All `primary: false`; statuses stay right.
- **Transcript items, signatures and transcript flags are not answered yet** (`c-001`: 19 of 25 scored items; `c-002`: 31 of 39; `c-003`: 28 of 34; the perturbed visits test only transcript changes, so their main checks wait too): stages C2 transcript facts, C4 item answering and C5 flag rules are not built. Photo items: 6 of 6 statuses right, no must-not-fill item filled.
- **Slot double-check refused from the cache** (`c-003`, `p-003`, eval 2026-12-12): the strong-model check of `o3qo1s` for "Wall penetration, outside" is not cached, so the zero budget refuses it (`BudgetExceeded` in the slot note). The slot stays `needs_human` (not scored in these keys). Fill the cache once with a small `--max-usd` to remove it.
- **Missed flags that need C5** (eval 2026-12-12): collector count 2 on photo vs 3 said (c-001, p-002), neighbour distance < 5 m (c-001), meter cabinet replacement (c-002, p-001), light well and ceiling (c-002, p-001), tile conflict (p-001), balcony kit, solar thermal and passage (c-003, p-003). Flags raised today come from slot assignment and triage only.
