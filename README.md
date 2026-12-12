# Reonic Site Visit Copilot

Turns everything from a site visit into a ready-to-plan Reonic checklist.

- **Reads every source:** the conversation, photos, voice notes, WhatsApp and email
- **Shows its proof:** every answer links to the exact quote or photo it came from
- **Follows real talk:** corrections and changes of mind become the final answer
- **Never guesses:** unclear points go to a human, and contradictions are flagged
- **Keeps the planner in control:** edits update the checklist live

**▶ [Watch the demo video: how it works on the laptop](https://drive.google.com/file/d/1-nLpp4d1jkGp7yCtPApPSj0gRi1kABOm/view?usp=sharing)**

CSEE x OpenAI Hackathon Munich 2026, Reonic track.

Installer capacity, not demand, is the bottleneck of the energy transition. Every hour of paperwork after a site
visit, and every second visit, is an hour not spent installing. A missed asbestos roof or an outdated meter cabinet
found on installation day costs money, time and customer trust.

Our copilot takes the unsorted photos and the conversation (meeting transcript or on-site voice note) from a home
visit and fills the Reonic installer checklist. Every answer shows its evidence: the photo, or the verbatim
transcript quote with its timestamp. What is missing, contradictory or easy to overlook becomes a flag for the
planner or a follow-up question. When the evidence is not there, the item stays open. It is never guessed.

- Demo video: [how it works on the laptop](https://drive.google.com/file/d/1-nLpp4d1jkGp7yCtPApPSj0gRi1kABOm/view?usp=sharing)
- Pitch deck: [docs/submission/pitch_deck.pdf](docs/submission/pitch_deck.pdf)
- Video script: [docs/submission/DEMO_VIDEO_SCRIPT.md](docs/submission/DEMO_VIDEO_SCRIPT.md)
- Evaluation report quoted below: [docs/submission/eval_report.md](docs/submission/eval_report.md)

![Filled checklist with evidence and flags in the VisitLens page](docs/submission/img/02-checklist-filled.png)

What the planner sees:

| Evidence: the verbatim quote | Conflict flag with all sides | Planner edit with history |
|---|---|---|
| ![Evidence quote](docs/submission/img/03-evidence-quote.png) | ![Conflict flag](docs/submission/img/06b-conflict-flag.png) | ![Planner edit](docs/submission/img/07-planner-edit.png) |

## What it does

The four minimum requirements of the challenge:

| Requirement | How |
|---|---|
| Fill the checklist from photos and a transcript | Radio, Checkbox and Freetext items from facts; photos sorted into image slots (many-to-many, with a reason per photo). **Signature items always stay empty** (`needs_human`). |
| Evidence for every answer | Each answer points to photo files or transcript segments. Quotes are checked word for word by code; an answer without valid evidence loses its value. |
| Flag gaps and conflicts | Missing photos and information, photo-vs-conversation disagreements (both sides kept), and domain rules: possible asbestos roof, meter cabinet replacement, unknown main fuse, narrow passage, outdoor unit close to the neighbour, listed building, and more. Follow-up questions for the consultant or the homeowner. |
| Let the user refine | In the UI (or the API) the planner corrects a field or adds a photo. The edit becomes evidence of type `user`, the old value goes into the item's history, and flags and dependent items are recomputed. |

Stretch goals:

| Stretch goal | State |
|---|---|
| Photo quality check | Yes. Code gates for blur, glare and darkness (OpenCV), plus a vision-model quality judgement per photo. Unusable photos are flagged with a retake suggestion, and degraded photos get a closer look. |
| Voice notes with speech-to-text | Yes. A recording becomes a transcript in Reonic's format and goes through the same pipeline ([developer guide](docs/DEVELOPER.md#transcribe-a-voice-note)). Scored in test visit v-001 (a 38 s consultant memo next to the meeting: 24 of 26 statuses right). At $0 (the demo) a new recording is uploaded but not transcribed; transcription is a paid speech-to-text call. |
| Any checklist built from the same blocks | Partly. Nothing is hardcoded to the example checklist, but a checklist with reworded titles gets few answers today (see limitations). |
| More sources (emails), asking the homeowner | No email source. Follow-up questions are generated per audience, but not sent. |

## Results

From [docs/submission/eval_report.md](docs/submission/eval_report.md) (main d542e24): 11 test visits (6 development, 5 held out),
333 scored items, run from the LLM cache. **581 of 581 model calls came from the cache; new spend $0.00.** A fresh
run writes its own report under `eval/results/<time>-eval/` (gitignored).

| Metric | Result | What it means |
|---|---|---|
| **Invention** | **0 of 180** | 0 of 180 answered at-risk items (0 of 107 without the 73 signatures, which stay empty by rule). At-risk items are those whose right answer is to leave them open (missing, needs a human, must not fill). Target 0. |
| **Evidence validity** | **837 / 837** | Evidence pieces checked: every transcript quote is found verbatim in its segments, and every photo file exists in the visit. |
| Coverage | 333 / 333 (100%) | Scored items that got an answer at all (every visible item gets a status, also on the other checklist). |
| Status right | 277 / 333 (83%) | Answered items with the right status (`filled`, `missing`, `conflict`, `needs_human`, `not_applicable`). |
| Fully right | 256 / 333 (77%) | Status, choice, text and exact photo slots all right. |
| Choice right | 80 / 108 (74%) | Radio and Checkbox items: chosen options equal the key. |
| Freetext match | 40 / 62 (65%) | Freetext items: every required string (a number, a meter id, a place) appears in the answer. |
| Slot precision / recall | 77% / 88% | Photos placed in the expected image slots (63 right, 19 extra, 9 missed). |
| Conflict recall | 3 / 3 | Planted photo-vs-conversation conflicts that were shown as `conflict`. |
| Flag recall | 37 / 46 (80%) | Expected planner flags that were raised (keyword match). |

Development vs. held out: fully right 132/187 vs. 124/146, flag recall 20/27 vs. 17/19, inventions 0 in both.
Held out scores higher because the development set holds the hardest cases: x-001 (other checklist, 5 of 24
with the right status) and the two Becker visits with the tile misread (see limitations). Held-out photos also overlap with
development photos.

Cached pipeline time for all 11 visits: 4.2 s. A first, uncached (paid) run took 100-230 s per visit in our API work
([docs/DECISIONS.md](docs/DECISIONS.md), A5 API entry); we have not measured it systematically.

Weak spots the same report shows:

- **Freetext** is the weakest item type: status right 46 of 69, text match 40 of 62. Most misses are items left
  `missing` although the conversation states them; the grounding rules prefer an open item to a wrong one.
- **Other checklist (x-001):** every item gets a status, but only 5 of 24 have the right one (3 fully right).
- **Held-out photo items are not independent:** p-002 reuses c-001's 12 photos; c-003 and p-003 share 5 photos with
  c-001. Held-out transcript items are independent.
- 9 expected flags were missed: light well and ceiling (2 Becker visits each), a passage, a balcony, and 3 on the
  other checklist. False flags are not scored: the runs raised 84 flags against 46 expected, including a false asbestos alarm (see limitations).

Reproduce (needs the organizer data and the LLM cache, see [Setup](#setup)):

```bash
cd backend && uv run python ../eval/run_eval.py
```

## Pipeline design

A pipeline of small stages with typed inputs and outputs, not one giant prompt. Models do perception and language
understanding; code does everything that can be checked. This is the real order in
[`backend/src/copilot/pipeline.py`](backend/src/copilot/pipeline.py):

```mermaid
flowchart LR
  A[1 Ingest] --> T[5 Transcript facts]
  T --> B[2 Photo triage]
  B --> C[3 Slot assignment]
  C --> D[4 Photo facts]
  D --> X[6 Fact Store + cross-check]
  X --> I[7 Item answering]
  I --> F[9a Flag rules]
  F --> G[8 Grounding verifier]
  G --> S[9b Checklist assembly]
  S --> U[VisitLens UI]
  U -- edit or new photo --> R[10 Refine]
  R --> I
```

| # | Stage | Kind | What it does |
|---|---|---|---|
| 1 | Ingest | code | Loads photos (checked by content, duplicates once), transcript JSON, voice notes and the checklist. Bad input is listed, not crashed on. Builds the item-topic map for **this** checklist at runtime. |
| 5 | Transcript facts | text model | Infers speaker roles, then extracts facts in overlapping windows. Each fact cites segment indices, keeps hedges and self-corrections. Runs first, because a declined product (e.g. "no PV for now") makes photo slots not applicable. |
| 2 | Photo triage | code + vision | OpenCV hard gates, then category and quality from a cheap vision model, read twice. The strong model is asked only when the two reads disagree or are unsure. |
| 3 | Slot assignment | code + vision | Photos go to image slots by category. A required slot that looks empty is double-checked by the strong model before "photo missing" is reported. |
| 4 | Photo facts | vision | The strong model reads only the topics a photo can show: tile type, cabinet age signs, fuses, meter numbers, nameplates. Digits are read twice by two models and kept only when both agree. |
| 6 | Fact Store + cross-check | code | Facts become claims. Later statements beat earlier ones from the same speaker, measurements beat guesses, and photo-vs-talk disagreements stay visible as conflicts. |
| 7 | Item answering | code | Radio, Checkbox and Freetext answers come from claims, not from model text. Freetext is written by code from claim values, so digits and ids stay exact. |
| 9a | Flag rules | code | Domain rules read the claims: asbestos, meter cabinet, main fuse, passage, neighbour distance, listed building, undocumented system, conflicts. |
| 8 | Grounding verifier | code | Checks every answer and flag against the sources and enforces the status rules (below). |
| 9b | Checklist assembly | code | Applies the checklist's conditions (show/hide), marks required items still missing, counts required tasks per segment. Output: one `FilledChecklist` ([contract](docs/OUTPUT_CONTRACT.md)). |
| 10 | Refine | code | A planner edit or new photo reruns only what changed: edits rerun the code stages (no model call); new photos go through triage and photo facts on their own. |

Stage numbers follow [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (stage 9 there covers flags and assembly, here
9a and 9b); the diagram and the table list them in run order. Every run saves each stage's output under
`out/runs/<visit>/<time>/`, so any stage can be inspected and replayed.

### Why you can trust the answers

- **Fact Store in the middle** ([docs/FACT_STORE.md](docs/FACT_STORE.md)). Extractors only record facts, each with
  its kind (observed, measured, stated, hedged...), speaker role and evidence. Only code turns facts into claims,
  and checklist items are answered only from claims. Facts are append-only: a correction supersedes, it never edits.
- **Verbatim quotes, checked by code.** A quote is kept only if its words are found in the cited segments; the kept
  quote is then rewritten from the source text. Photo files must belong to the visit, option ids to the item.
- **Flag, don't invent.** Filled without evidence becomes `missing`; confidence below 0.5 becomes `needs_human`.
  "Not seen on two photos" is never a filled "No".
- **Conflicts keep all sides.** In s-002 (Brandl) the tile type item is `conflict` with every side as evidence: two
  photos of beaver-tail tiles, the stable's corrugated fibre cement sheets, and the homeowner's hedged quote
  "Frankfurter Pfannen, I think". The item suggests Beaver tail with the reason: "Beaver tail from observed wins over
  corrugated fibre cement (observed:low_quality), frankfurt pan (hedged)." A flag says: "Sources disagree on the tile
  type (roof.tile_type): beaver_tail vs corrugated_fibre_cement vs frankfurt_pan." The planner decides.
- **Signatures and personal data.** Signatures are always `needs_human`. Date of birth, bank details, power of
  attorney and ID fields are filled only from an explicit quote, a user edit or a document photo.
- **Checklist-driven.** Item ids, titles, options and slots are read from the checklist JSON at runtime. Nothing is
  hardcoded to the example checklist.

### Model routing and cost control

- **Two vision models, chosen by measurement** ([docs/DECISIONS.md](docs/DECISIONS.md), 2026-12-11): a cheap model
  (`gpt-5.6-luna`, reasoning low) for sorting photos, a strong model (`gpt-5.6-sol`) for anything that becomes an
  answer, a flag or a retake request. Escalation to
  the strong model or higher reasoning effort is decided by unit-tested code rules, never by the model.
  Sorting all 48 organizer photos cost $0.024 with the cheap model and $0.62 with the strong one.
- **The strong model reads the transcript** (stage 5, `gpt-5.6-sol`), because transcript facts feed every talk-only
  item. Speech-to-text for voice notes uses `gpt-transcribe`.
- **One LLM wrapper** (`backend/src/copilot/llm/`) for every call: structured outputs, a disk cache (the same photo,
  prompt and settings never cost twice), retries, a cost log and a budget guard that refuses uncached calls past
  the limit. Model names and prices live in `.env`, never in code.
- **Cost:** filling the cache for the first 10 test visits cost $3.12 for the photo calls and $6.69 for the transcript
  calls. Every rerun from the cache is $0.
- **Tracing:** with Langfuse keys set, each visit is one trace with a span per stage. Code-only online scores
  (evidence dropped, open items, contract errors, and `answer_corrected` when a planner changes an answer) are
  attached at $0.

## How we tested

There is no answer key: the example checklist is empty and the organizer photos and transcripts come from different
visits. So we built 11 test visits with hand-written expected answers (`data/testcases/<id>/expected.json`,
[schema](contracts/expected_answers.schema.json)). All photos are organizer photos, picked by their catalog labels.

| Kind | Visits | What it tests |
|---|---|---|
| Composed | c-001 Hoffmann, c-002 Becker, c-003 Fischer (held out) | An organizer transcript with matching photos. Traps: 2 collectors on the photo vs. 3 said, a corrected timeline, a testimonial voice that is not the customer, an unreadable nameplate. |
| Perturbed | p-001 (tile correction removed), p-002 (neighbour distance changed, held out), p-003 (meter walk-through removed, held out) | One deliberate change with a known effect: a conflict appears, an answer moves, or items must stay empty. |
| Synthetic | s-001 Sommer, s-002 Brandl (held out) | Our own fact sheets and hand-written transcripts: spelled meter ids, guesses later measured, other people's properties, an asbestos-suspect outbuilding roof. |
| Adversarial | a-001 (held out) | Six deliberately bad photos and a homeowner who hedges everything; numbers that sound like answers belong to someone else. Invention bait: date of birth and meter number asked but never given. |
| Voice memo | v-001 | c-001 plus a 38 s consultant memo recorded after the visit, through speech-to-text: one fact only the memo has, a narrower passage than the meeting, and a correction that must become a conflict with a flag. |
| Other checklist | x-001 | Our own checklist from the same blocks: new ids, reworded titles, different order, three conditions. |

- **Held out:** 5 of 11 visits (`heldOut` in each `visit.json`). Our rule: never tune prompts on held-out visits.
  Three code fixes (spoken timeline, passage width, power-of-attorney status) came from failures seen on held-out
  visits, so held-out numbers are somewhat optimistic.
- **Counting:** an item the pipeline does not output counts as "not answered", never as right. The scored item
  types are Radio, Checkbox, Freetext, Image and Signature.
- **Unit tests:** 1157 backend tests without network or model calls (`uv run pytest -m "not llm"`: 1149 passed,
  8 skipped on main d542e24; one more test is marked `llm`, makes real calls and is off by default), plus
  Node tests for the frontend (`npm test`, run from `frontend/`). Test-case
  integrity is tested too (`backend/tests/test_testcases.py`).
- **Per-stage evals** for triage, slots and the photo inspector: `eval/triage_eval.py`, `eval/slots_eval.py`,
  `eval/inspect_eval.py`. Metric definitions: [docs/EVALUATION.md](docs/EVALUATION.md); history of every run:
  [eval/README.md](eval/README.md).

## Setup

Prerequisites: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js 18+ (the frontend has no npm
dependencies), and the organizer data zip (not in this repository).

```bash
cp .env.example .env                        # add OPENAI_API_KEY, model names and prices; never commit .env
uv run python scripts/setup_data.py         # unpack the organizer zips into data/raw/ (--src <folder> if needed)
cd backend && uv sync && uv run pytest -m "not llm"   # install and run the unit tests
cd .. && uv run python scripts/check_setup.py
cd frontend && npm test                     # frontend tests
```

`scripts/setup_data.py` looks for the organizer folder next to this repo (or `REONIC_DATA_DIR` in `.env`); otherwise
pass `--src <folder with data_reonic_.zip>`.

**Models.** Set the models in `.env` (see `.env.example`): `COPILOT_VISION_MODEL=gpt-5.6-luna` and
`COPILOT_VISION_STRONG_MODEL=gpt-5.6-sol`, both with reasoning effort `low` (escalation rungs raise it in code),
`COPILOT_TEXT_MODEL=gpt-5.6-sol`, `COPILOT_STT_MODEL=gpt-transcribe`, plus their prices. Cache keys depend on the model and its settings, so a cache only hits with the same models and
settings.

**About the LLM cache.** Cached runs cost $0. The cache (`.cache/llm`) is not in the repository, so on a fresh
clone the first run of each visit needs paid model calls. `run_eval.py` and the API never spend by default: uncached
calls are refused and reported. To fill the cache, run a visit once with a spend allowance, and set the prices in
`.env` (the budget guard refuses calls without them):

```bash
cd backend && uv run python -m copilot.pipeline ../data/testcases/c-001-hoffmann-heatpump/visit.json --max-usd 2
```

Filling the cache for the first 10 test visits cost us about $10 in total ($3.12 photo calls, $6.69 transcript calls).

**Run the demo** (two terminals, cache only, $0):

```bash
cd backend && uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000     # terminal 1: the API
cd frontend && npm start                                                       # terminal 2: the VisitLens page
```

Open http://localhost:3000 (use `localhost`, not `127.0.0.1`). Other ports:
`VISITLENS_PORT=3210 VISITLENS_API=http://127.0.0.1:8010 node server.mjs`. The demo video shows two visits:

1. **New visit** with the files of s-002 Brandl: the 5 photos and `transcript.json` from
   `data/testcases/s-002-brandl-farmhouse-pv-wallbox/`. It fills from the cache and raises a true asbestos flag for
   the stable's corrugated fibre cement roof.
2. **Becker residence** on the board, then **Run the copilot**. It shows the meter cabinet flag, the main fuse gap
   and the homeowner-vs-installer tile conflict. A planner edit resolves the conflict, and "Changes" shows the old
   draft. Becker's asbestos flag is the known false alarm (see limitations).

**New visit** needs only the homeowner and the address: photos, a voice note or the transcript can be added later on the
visit page with **Add to this visit** (take a photo with the camera, upload photos, record a voice note, add the
transcript). Each photo is checked right after it is taken or picked, so a blurred or cut-off shot can be retaken on
the spot. Click an item to see its photo or quote. Without the API, the page shows a recorded sample visit. API endpoints,
voice notes and more: [docs/DEVELOPER.md](docs/DEVELOPER.md).

## Known limitations

- **Other checklists are answered, but mostly wrong.** On x-001 every item now gets a status (24 of 24), but only 5
  have the right one. Reworded titles are not matched to topics or photo slots, and we chose no fuzzy matching,
  because it attached wrong slots in review.
- **Freetext is the weakest metric** (40 of 62 match). Date of birth, meter location and passage size are often left
  `missing` although they were said. Our grounding rules are strict on purpose: we prefer an open item to a wrong one.
- **Flag recall is 37 of 46.** Missed flags (by keyword): light well and ceiling (2 visits each), passage, balcony,
  and nameplate, collector and neighbour on the other checklist. And we do not score false flags.
- **False alarms exist; flag precision is not scored.** The 11 visits raised 84 flags against 46 expected. In c-002
  and p-001 (Becker) a close-up of Frankfurt pan tiles is misread as corrugated fibre cement. That raises a high
  "Possible asbestos roof (corrugated fibre cement) (not confirmed: the sources disagree or are unclear)" flag on a
  tile roof, and a wrong tile-type conflict.
- **Held-out photo items reuse development photos**, so held-out Image numbers partly repeat development numbers.
- **One voice-memo test visit only** (v-001, development set); other kinds of recordings are not tested. No email source.
- **Photo triage misses some quality issues:** obstructed or partly blurred photos can be rated `good`, and a
  glare-washed meter photo placed in its slot raises no retake flag.
- **Outbuilding facts land on the main roof** (s-002): the stable's asbestos-suspect roof is shown as a conflict with
  the house roof instead of a clear flag on the outbuilding.
- **New photos cost money once.** Every photo set the cache has not seen needs paid model calls.
- **Eval keys were written by us.** They encode our reading of each transcript and photo; a Reonic planner might
  disagree on some items.

More, from real failures: [eval/README.md](eval/README.md) ("Known weak spots").

## Data, privacy and images

- Organizer data is used only for this hackathon and is not committed (`data/raw/` is gitignored; recreate it with
  `scripts/setup_data.py`).
- The organizer photos are AI-generated; the organizer transcripts are fictional.
- Our own test transcripts and fact sheets are fictional and hand-written. No real names, addresses or numbers.
- **Public images used: none.**
- No real personal data anywhere in this repository.

## Repository map

```
backend/src/copilot/   the pipeline: ingest, photos, transcript, fusion (Fact Store), answering,
                       grounding, flags, checklist, refine, llm (wrapper), api (FastAPI), pipeline.py
frontend/              VisitLens: plain ES-module pages and a small Node server (no build step)
contracts/             JSON Schemas and the topic catalog shared by backend, frontend and eval
data/testcases/        our 11 test visits with expected answers
data/catalog/          derived metadata: photo labels, checklist items, item-topic map
eval/                  eval runner and per-stage evals
docs/                  architecture, Fact Store, evaluation, decisions log, submission material
scripts/               data setup and maintenance
```

Developer guide: [docs/DEVELOPER.md](docs/DEVELOPER.md). Every design decision with the alternatives we rejected:
[docs/DECISIONS.md](docs/DECISIONS.md). Rules for AI coding agents: [AGENTS.md](AGENTS.md).

## Team

Team: 4 people, CSEE x OpenAI Hackathon Munich 2026.
