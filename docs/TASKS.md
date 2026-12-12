# Tasks

Status: `todo`, `doing (name)`, `done`, `blocked (why)`. Claim a task before starting. Keep tasks small enough to finish in 1 to 2 hours.

## A. Core platform

| Id | Task | Status |
|---|---|---|
| A1 | `llm/` wrapper: structured outputs with Pydantic, disk cache keyed by request hash, retries, token and cost log, budget guard, image downscaling helper | vision, audio and cached `LLM.text_json` implemented; structured text API acceptance still needs a live test |
| A2 | `checklist/`: load checklist JSON into typed models, item index by id, visibility from `conditionalAction`, required-task logic, empty `FilledChecklist` skeleton | done (`copilot.checklist.engine`: conditions incl. block/segment, hidden -> `not_applicable`, Signature -> `needs_human`, follow-ups for required `missing` items, required-task progress per segment in run.json; items stay plain dicts, no typed models) |
| A3 | `pipeline.py`: run stages in order, save every intermediate output under `out/runs/` | partial: stages 1-3 (ingest, triage, slots) + partial assembly, saved per run; CLI `python -m copilot.pipeline` (branch `feat/A3-pipeline-photos`). Stages 4-8 plug in as they are built. Ingest moved to `copilot.ingest` (validation of transcript, checklist, visit.json and voice notes; `create_store`): PR 1 `feat/A3-ingest-module` (#79); PR 2 `feat/A3-ingest-any-photos` (any photos, `load_folder`, `from_uploads`) |
| A4 | `grounding/`: verbatim quote check (normalized whitespace and case), file existence, option id validity, status rules, signature and personal-data rules | done: `copilot.grounding.verify`, stage 8 in `run_visit` (report in run.json `grounding` and grounding.json); design `docs/research/grounding-verifier.md` (branch `feat/A4-grounding-verifier`) |
| A5 | `api/`: FastAPI endpoints: create visit, upload photos/transcript/audio, run, get result, patch item, add photo | done: research `docs/research/api.md`; PR 1 #86 (`copilot.api`: health, create from uploads or a test case, list, status, run on one worker thread with `?wait=true`, result with `costSafety`, photo bytes, spend switch `COPILOT_API_MAX_USD`, rebuild after a restart at $0; `uv run uvicorn copilot.api:app --port 8000`); PR 2 `feat/A5-api-refine` (PATCH item and POST photos via refine with the per-visit lock, byte-identical copies 409, edits.jsonl replayed after every run and after a restart, GET checklist and transcript); frontend wiring is D1/D3 (coordination table in the report) |
| A6 | `eval/`: runner over `data/testcases/`, metrics from `docs/EVALUATION.md`, markdown report | done: `eval/run_eval.py` (cache only, zero new spend; not-answered kept apart from wrong; dev vs held-out), metric tests + `test_testcases.py` integrity test, branch `eval/A6-eval-runner`. Flag precision not computed |

## B. Photos

| Id | Task | Status |
|---|---|---|
| B0 | Photo category list `contracts/photo_categories.json`, shared by triage, slot assignment and the announced-photo check | done (branch `feat/B0-photo-taxonomy`) |
| B1 | Quality metrics in code: blur (Laplacian variance), brightness, glare; calibrate thresholds on the catalog's bad photos | done: `photos/quality.py` hard gates + merge rules, offline `triage.run` (branch `feat/B1-photo-quality`) |
| B2 | Classification prompt: category (only from `contracts/photo_categories.json`; primary + up to two secondary), description, quality judgement; compare against `data/catalog/photos.json` Escalation cascade (luna, second luna read, sol, sol-max, human): 43/48 first choice, 48/48 among answers, $0.20 per 48 photos (DECISIONS 2026-12-12). | done: luna, 96 % category coverage, `eval/triage_eval.py` (branch `feat/B2-photo-triage`) |
| B3 | Slot assignment from checklist Image parts (titles and descriptions read at runtime), many-to-many, with reasons. Use **all** triage categories; before reporting a required slot as missing, double-check candidate photos with the strong model (DECISIONS 2026-12-11). `copilot.photos.slots`: map + assignment + ItemAnswers/flags done (eval: pair recall 0.91, `eval/slots_eval.py`); sol double-check measured: 12/12 required slots not missing, $0.21 per 48-photo eval (DECISIONS) | done |
| B4 | Category-specific photo facts with the strong model (`strong=True`); second digit reading with the default model (incl. readable values such as meter digits and fuse labels): tile type, cabinet age signs, fuse type, meter numbers and readings, nameplate, surroundings, obstacles. `copilot.photos.inspect` + pipeline stage 4 + `eval/inspect_eval.py` built and measured: 39 of 51 clear catalog hints agree, 3 wrong, 1 wrong reading caught by the second read, $1.21 per 48 photos (DECISIONS 2026-12-12). A lone medium-certainty read goes to a human (29 agree, 1 wrong). PV vs solar thermal decided by code from cues. Sol at xhigh as the stronger step for digit photos and unsure or degraded photos in required slots: 29 agree, 0 wrong, readings 3/3, $3.81 per 46 photos (DECISIONS 2026-12-12) | done |

## C. Conversation

| Id | Task | Status |
|---|---|---|
| C1 | Speaker role inference (consultant, homeowner, other people, media) with evidence | partial: implemented with validated anchors and unknown-role fallback; live role accuracy pending |
| C2 | Transcript fact extraction in overlapping time windows; every fact cites segment indices; keep hedges and corrections | partial: model/cache mode writes validated meeting and memo facts; common written locale units/corrections tested, broader locale support, live extraction, and targeted follow-up search pending |
| C0 | Fact Store core per `docs/FACT_STORE.md`: Pydantic models from `contracts/fact_store.schema.json`, `record_fact` gate, normalizer (numbers in words, spelled ids), snapshot to `out/runs/` | done (`copilot.fusion`, branch `feat/C0-fact-store`) |
| C3 | Resolver: correction chains, compare methods, precedence, claim statuses, open questions (`docs/FACT_STORE.md` sections 5 and 6), unit tests from section 9 | done (code part; second-review rule fixes 2026-12-12, `fix/C3-fact-store-rules`); open: an LLM `text_judge` via `copilot.llm` for `text` topics, and the deferred review items in `docs/FACT_STORE.md` section 12 |
| C3b | Item-topic map for the example checklist (`scripts/build_item_topic_map.py`, `data/catalog/item_topic_map.json`) and `draft_for_item` for C4 | done |
| C4 | Item answering (`copilot.answering`, design `docs/research/item-answerer.md`): Radio, Checkbox and Freetext from `draft_for_item` in code; Freetext written by code from the claim values (no model wording); conflicts with both sides (`fusion.items.sides_for`); explicit unknown once every source was analysed; an answer resting only on photos that saw nothing is `needs_human`. Slot re-check (`answering/slots_recheck.py`): a required missing photo slot whose category names a presence topic (`presenceTopic` in `contracts/photo_categories.json`: solar thermal, existing PV) becomes `not_applicable` only when (a) the planner or a clear statement (talk fact `stated`/`measured`/`observed`) says False, (b) every claim of the topic on every entity is resolved False, undisputed and with nothing in `opposing`, and (c) no talk fact on the topic waits for its speaker; photos that saw nothing keep the slot missing with a confirm note. Cut for now: the model hint proposer for reworded checklists (x-001) | review: Y1 `feat/C4-item-answerer`, Y2 `feat/C4-slot-recheck` (stacked on Y1) |
| C5 | Flag rules and follow-up questions (see `docs/DOMAIN.md` flag table) | done: `copilot.flags.rules`, stage 9 in `run_visit` from Fact Store claims (photo facts today, transcript facts once C2 writes them); design `docs/research/flag-rules.md` (branch `feat/C5-flag-rules`) |
| C6 | Voice note: speech-to-text into the transcript format (stretch) | partial: `--voice-note` runs raw audio through C2 into the Fact Store, alongside optional meeting transcripts; offline coverage passes, live recognition-quality check pending |

## D. Product

| Id | Task | Status |
|---|---|---|
| D1 | Scaffold frontend (Vite + React + TypeScript), import types from `checklist.types.ts` and the output contract. Done as VisitLens: plain JS, no build step, Node static server, data from `data/raw/` (DECISIONS 2026-12-12); contract types move to the D2 adapter | done |
| D2 | Checklist view with status chips, evidence pane (photo and transcript highlight), flags panel. Component cards and detail panel with evidence, quotes, photos and conflict sides work on hand-recorded data; FilledChecklist in: `frontend/run-adapter.js` + `npm run load-run -- <run dir>` (tested on a hand-written fixture, not yet on a real run); missing: flags panel, generic layout for other checklists (x-001) | partial |
| D3 | Refine UX: edit a field, add a photo, see updates and history | backend done (`copilot.refine`: validated edits, history, Fact Store corrections, incremental reruns); API endpoint (A5) todo; UI partial ([#78](https://github.com/Jeddou10/Reonic_Copilot/pull/78)): inline edits and photo uploads work. "Add site files" previews simulated answers from photos and text notes, and shows receipts for voice notes pending transcription. Uploads and answers are stored together in sessionStorage. API integration and a history list are pending. |
| D4 | Build test visits: 3 composed, 3 perturbed, 2 synthetic, 1 adversarial, 1 other-checklist (see `build-test-case` skill). Built: 3 composed visits `c-001-hoffmann-heatpump`, `c-002-becker-hp-pv`, `c-003-fischer-pv-battery-hp` (held out); 3 perturbed `p-001-becker-tile-uncorrected`, `p-002-hoffmann-distance-6m20` (held out), `p-003-fischer-no-meter-walkthrough` (held out); adversarial `a-001-hedges-bad-photos` (held out: own fictional transcript full of hedges and third-party numbers + 6 bad photos, 40 must-not-fill items); other checklist `x-001-hoffmann-other-checklist` (own checklist.json with new ids, reworded titles and 3 conditionalActions + transcript 3 + c-001 photos; today the pipeline answers 0 of its items). 2 synthetic `s-001-sommer-gas-to-heatpump`, `s-002-brandl-farmhouse-pv-wallbox` (held out; fact sheet + hand-written transcript + catalog photos). All ten planned visits built | done |
| D5 | Demo video, pitch deck, final README | todo |
| D6 | Project map: `docs/project_map/map.json` + `scripts/build_project_map.py` page with detect checks, skill `code-chart`, Stop hook that keeps it current | done |
| D7 | Shared website and WhatsApp intake: original text, photos and voice notes, analysis, follow-up, and a visit submission feed | partial: website and signed webhook flows implemented and exercised locally with mocked providers. Meta test number, public webhook verification, and live OpenAI smoke test pending. |

## Ideas parking lot (only after M2)

- Ask the homeowner: generate a WhatsApp-style message listing missing photos and answers.
- Live "on-site mode": while the consultant is still at the house, show which required photos are missing.
- Emails as an extra source.
