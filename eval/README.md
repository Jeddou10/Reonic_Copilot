# Evaluation

How we test: `docs/EVALUATION.md`. Results of each run: `eval/results/<timestamp>/`.

## Latest results

_No runs yet._

## Known weak spots

Fill from real failures only.

- **Under-sink instantaneous heater read as a small storage tank** (`vytndz`, visit `c-001`, 2026-12-12): sol at low and at xhigh effort says `storage_tank` at medium certainty. It goes to a human (0.45 < 0.5), so it is not a wrong filled answer, but the right value is never proposed.
- **Secondary-category photos join a slot** (`c-001`): the outside wall-penetration photo `djus69` (triage secondary `hp_outdoor_location`) is placed in "Heat pump location outdoors" as a secondary match. Shown with `primary: false`; lowers slot precision.
- **Slot double-check needs new calls for every new photo set** (`c-001`): with `--max-usd 0` the strong-model check of the empty nameplate slot is refused (`BudgetExceeded`) and the slot note says it was not double-checked. Run once with a small `--max-usd` to fill the cache (c-001: 4 calls, $0.033; it found the nameplate on the boiler photos, too small to read, so the item is `needs_human` with a retake).
- **A required photo slot for a system the house does not have is flagged as missing** (`c-002`): the checklist makes "Photos of the solar thermal system" required without a condition, slots run before the photo facts, and the house has no solar thermal (`solar_thermal.present` resolves False from a roof photo only after stage 4). The planner sees "Required photo missing: solar thermal". Waits for C2 (the homeowner's "No, nothing here") and C4 assembly; not decided from one roof photo, which may not show every roof face.
- **Secondary matches add extra photos to slots** (`c-002`, `c-003`): the glare meter photo `dojgfx` joins the open-cabinet slot, `pg4729`/`djus69` the outdoor slot, the collector close-up `n1y805` the tile slot. All `primary: false`; statuses stay right.
- **Heavily reworded part titles are not matched to photo slots** (`x-001`): 8 parts are renamed beyond "same words" or a long-prefix match, so they get no slot (a warning lists them). Accepted limit: a real Reonic checklist built from the same blocks keeps the titles; no fuzzy matching, which attached wrong slots in review.
- **Transcript items, signatures and transcript flags are not answered yet** (`c-001`: 19 of 25 scored items; `c-002`: 31 of 39; `c-003`: 28 of 34; the perturbed visits test only transcript changes, so their main checks wait too): stages C2 transcript facts, C4 item answering and C5 flag rules are not built. Photo items: 6 of 6 statuses right, no must-not-fill item filled.
