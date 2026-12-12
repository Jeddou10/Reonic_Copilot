# Architecture

Status: **implemented** (Sat 12 Dec). This was the agreed starting point; the stages below are built. The real run order is in `backend/src/copilot/pipeline.py` and the public README: ingest, transcript facts, photo triage, slots, photo facts, cross-check, item answering, flag rules, grounding verifier, checklist assembly, then refine on planner edits. Change it through `docs/DECISIONS.md`.

## Principles

1. **Stages with typed contracts.** Every stage reads and writes the shapes in `docs/OUTPUT_CONTRACT.md`. Each stage is testable alone, with cached LLM calls.
2. **Facts in the middle** (design: `docs/FACT_STORE.md`). Photos and the transcript are first turned into neutral *facts* with evidence. Only then are facts mapped onto checklist items. This keeps the pipeline independent of one checklist: a new checklist only changes the last mapping step.
3. **Checklist-driven, not hardcoded.** Item ids, titles, option texts and image slots are read from the checklist JSON at runtime and given to the model as context.
4. **Deterministic code wherever possible.** Quote verification, quality metrics, conditions, required-field logic, status rules and the dependency graph are plain code. LLMs do perception and language understanding only.
5. **Everything is explainable.** Every value carries evidence; every flag points to items and evidence.

## Stage diagram

```text
             ┌──────────────┐
 photos ───▶ │ 1 ingest     │ ◀── transcript JSON / voice note audio / checklist JSON / emails (stretch)
             └──────┬───────┘
                    │ VisitInput
      ┌─────────────┴──────────────┐
      ▼                            ▼
┌────────────────┐         ┌──────────────────┐
│ 2 photo triage │         │ 5 transcript     │
│  quality (CV)  │         │  speaker roles   │
│  category (VLM)│         │  fact extraction │
└──────┬─────────┘         │  (per topic,     │
       ▼                   │   with segments) │
┌────────────────┐         └────────┬─────────┘
│ 3 slot assign  │                  │ Fact[] (transcript)
└──────┬─────────┘                  │
       ▼                            │
┌────────────────┐                  │
│ 4 photo facts  │ Fact[] (photo)   │
│  per category  │──────────┐       │
└────────────────┘          ▼       ▼
                     ┌─────────────────────┐
                     │ 6 fusion &          │  latest statement wins within a source,
                     │   cross-check       │  photo vs. speech -> conflict, both kept
                     └─────────┬───────────┘
                               ▼
                     ┌─────────────────────┐
                     │ 7 item answering    │  code: draft_for_item maps claims to option ids;
                     │   (checklist-driven)│  Freetext from claim values, both sides of conflicts
                     └─────────┬───────────┘
                               ▼
                     ┌─────────────────────┐
                     │ 8 grounding verifier│  code: quotes verbatim, files exist, option ids valid,
                     │   + status rules    │  no evidence -> missing; signatures empty
                     └─────────┬───────────┘
                               ▼
                     ┌─────────────────────┐
                     │ 9 checklist assembly│  conditions (show/hide), required tasks,
                     │   + flags           │  domain flag rules, follow-up questions
                     └─────────┬───────────┘
                               ▼ FilledChecklist
                     ┌─────────────────────┐
                     │ 10 UI + refine loop │  user edits / adds photo -> recompute only
                     │                     │  affected stages and items
                     └─────────────────────┘
```

## Stages

| # | Stage | Kind | Input | Output | Notes |
|---|---|---|---|---|---|
| 1 | Ingest | code | files | `VisitInput` | Accept any number of photos, a transcript JSON in Reonic format, optional audio. `copilot.ingest`: loaders never raise; bad input becomes `VisitInput.problems()` and `run_visit` refuses all of it at once before any work; form-only changes (BOM, bare segment list, `start`/`hh:mm:ss` times, slugged visit id) are warnings in `run.json`; `create_store` builds the Fact Store. Photos are checked by content (HEIC refused, at most 200, exact copies once, folders recursive) and get a unique safe evidence name (renamed ones are byte-for-byte copies); `load_folder` and `from_uploads` for one folder or API uploads |
| 2 | Photo triage | code + VLM (default model) | photo | `PhotoAnalysis` | Code hard gates for extreme blur, flare and darkness; category (primary + up to two secondary), description and quality judgement from structured vision calls: two cheap reads, then the strong model only when they disagree or are unsure ([escalation ladders](#model-calls-for-photos-escalation-ladders)). `copilot.photos.triage`, `copilot.photos.vision`. Decision 2026-12-11 |
| 3 | Slot assignment | code + strong VLM double-check | `PhotoAnalysis[]`, checklist Image parts | slot -> files | Many-to-many over **all** triage categories; respects `maxAttachments`; each assignment has a reason; a required slot that looks empty is double-checked with the strong model before it is reported missing ([ladder](#model-calls-for-photos-escalation-ladders)) |
| 4 | Photo facts | strong VLM (+ default VLM second read for digits) | photo + category | `Fact[]` | Category-specific prompts: tile type, cabinet age signs, fuse type, meter numbers and readings, nameplate data, surroundings, obstacles. Low or xhigh reasoning first depending on the photo ([ladder](#model-calls-for-photos-escalation-ladders)) |
| 5 | Transcript facts | LLM | segments | `Fact[]`, speaker roles | Chunk by time windows with overlap; every fact cites segment indices; keep hedges ("I think") and corrections In `run_visit` it runs right after ingest, before triage: the product scope (a declined heat pump or PV) comes only from talk and makes photo slots not applicable in stage 3. |
| 6 | Fusion (Fact Store) | code (+ optional text judge) | facts via `record_fact` | claims, open questions | `copilot.fusion`: write gate, verifier, resolver with precedence and compare methods; later statement beats earlier from the same speaker; photo beats a rough statement but `crossSourceDisagreement` keeps it visible. See `docs/FACT_STORE.md` |
| 7 | Item answering | code | item-topic map + claims | `ItemAnswer[]` | `copilot.answering`: Radio, Checkbox and Freetext items from `draft_for_item` in code (option ids, status, fact ids; a declined product suggests `not_applicable`). Freetext is the claim values written by code (no model wording, DECISIONS 2026-12-12); conflicts list both sides (`fusion.items.sides_for`); `missing` only when every source was analysed. A required photo slot for a system the planner or a clear statement says is not there becomes `not_applicable` (`answering/slots_recheck.py`; photos that saw nothing never do). Reads only the Fact Store |
| 8 | Grounding verifier | code | answers + sources | answers with final status | Rejects unverifiable quotes, invalid option ids, missing evidence; enforces signature and personal-data rules |
| 9 | Assembly + flags | code (+ LLM wording) | answers | `FilledChecklist` | Applies `conditionalAction`; required-but-empty -> `missing`; flag rules from `backend/src/copilot/flags/rules` |
| 10 | Refine | code | user edit | updated `FilledChecklist` | Edits are evidence of type `user` with top priority; dependency graph from conditions and fact usage |

## Model calls for photos (escalation ladders)

Stages 2 to 4 use two vision models, both named in `.env` (never in code):

- **default model** (`COPILOT_VISION_MODEL`, today `gpt-5.6-luna`, low effort): cheap; does most of the sorting.
- **strong model** (`COPILOT_VISION_STRONG_MODEL`, today `gpt-5.6-sol`, low effort unless a rung raises it): used
  when the default model is unsure, or for reading details.

Each component has a **ladder of calls** (`Rung`s run by `copilot.llm.run_cascade`). It climbs one rung only when a
code rule (unit-tested) finds a reason to doubt the last answer. The model never decides when to escalate.

### Stage 2, triage: what is this photo, is it usable? (`photos/vision.py`, `TRIAGE_RUNGS`)

Code first: OpenCV measures blur, brightness and glare (hard gates, no call).

| Rung | Call | Climb to the next rung when |
|---|---|---|
| 1 | default model | always: a second read is required |
| 2 | default model, second read (effort medium) | the two reads disagree on category or quality, either is below high confidence, a retake would be asked, or code measures dark while the model says good |
| 3 | strong model | the strong model is not highly confident |
| 4 | strong model, effort medium, 1536 px high detail | still not confident: confidence set to low, a human checks |

Most photos stop after the two cheap reads. Categories the cheap reads proposed but the strong model overruled stay
as secondary categories, so the slot assigner still sees them.

### Stage 3, slot assignment: which photo goes into which Image part? (`photos/slots.py`)

Mostly code: photos match parts by triage category. No call when a required part already has a primary match.
The **strong double-check** (`double_check_missing`) runs only for a **required** part that is empty or holds only
secondary matches. The strong model checks up to 4 candidate photos: does the photo show the subject, and does it
meet the requirement (e.g. "meter number readable")?

| Rung | Call | Climb to the next rung when |
|---|---|---|
| 1 | strong model | unsure whether the photo shows the subject, or the requirement is not confirmed |
| 2 | strong model, full resolution (original pixels) | the requirement is still unsure |
| 3 | strong model, effort medium, full resolution | still unsure: shown as `needs_human`, never counted as found |

A photo the strong model rejects is removed from the part. If every check call fails, the part is reported "not
double-checked", never `missing`.

### Stage 4, photo inspector: what facts does the photo prove? (`photos/inspect.py`, `rungs_for`)

Strong model only, at two reasoning levels, low and xhigh. The order depends on the photo:

| Photo | Order |
|---|---|
| Printed digits (meter number, fuse rating), 1536 px high detail | xhigh first, low only if xhigh fails |
| In a required slot and degraded by triage (blur, dark, glare) | xhigh first, low only if xhigh fails |
| In a required slot, normal quality | low first, xhigh when `doubts` finds a reason |
| In no required slot | low only |

- **Doubt** (`doubts`): a fact below high certainty, or blur, darkness, reflection, overexposure or a finger on the
  subject. A topic the photo cannot show ("cover closed") is no reason.
- **Merge** (`merge_answers`): xhigh wins on every topic it answered; the low answer fills topics xhigh left open.
- **Digits second read** (`_second_read`): the default model reads a crop of the same digits again. The number is
  trusted only when both reads agree; otherwise it stays `needs_human`.
- **Panel check** (`photos/panels.py`): when panels are seen, the strong model decides PV or solar thermal.
  "Unclear" gives low-certainty facts for both, so a human checks.

### Rules shared by all three

- **Cache first:** the same photo, prompt and settings never cost twice (`.cache/llm`). Eval runs are cache-only, $0.
- **A failed call climbs to the next rung.** A budget refusal (`BudgetExceeded`) stops the ladder and keeps the
  answer already in hand. With no answer at all, the item stays empty, never guessed.
- **No answer goes straight into the checklist.** Facts go through the Fact Store (`record_fact`), which can still
  turn them into `needs_human` or `conflict`.
- **Cost:** rebuilding the cache for all 10 test visits cost $3.12 (2026-12-12).

## Module layout (backend)

```text
backend/src/copilot/
  config.py          settings from .env
  llm/               the only place that talks to OpenAI: structured outputs, cache, cost log, budget guard
  ingest/            loading visits from folders or uploads
  checklist/         parse checklist, item index, conditions, required logic, output assembly
  photos/            quality metrics, classification, slot assignment, photo facts
  transcript/        speaker roles, fact extraction, speech-to-text for voice notes
  fusion/            Fact Store: write gate, normalizer, verifier, resolver, item drafts (skill fact-store)
  grounding/         verify evidence, apply status rules
  flags/             domain flag rules and follow-up question generation
  refine/            user corrections, dependency graph, incremental recompute
  api/               FastAPI app used by the frontend
  pipeline.py        orchestrates the stages, saves every intermediate result per run
```

Every pipeline run writes its intermediate outputs to `out/runs/<visit>/<timestamp>/` so we can inspect and replay any stage.

The standalone C6 voice-note command produces Reonic transcript JSON before ingest. The visit manifest can load
that sidecar alongside the meeting transcript, with indices scoped to its audio file. The command does not run
the Transcript Analyst or the rest of the pipeline. Stage 5 maps meeting roles once; it reads each source with
40-turn windows and a 10-turn overlap (also bounded by character count). Its adapter checks exact source spans
and sends supported assertions to `record_fact`. The stage does not translate quotes or draft checklist answers.
On the CLI, `--voice-note` can instead transcribe raw recordings at ingest and register them in the same context.
The Fact Store preserves meeting and memo evidence separately and surfaces disagreements between recordings
without changing the precedence of spoken facts.

## Frontend (planned)

Three panes for the consultant and planner:
1. **Checklist** with status chips (filled, missing, conflict, needs human) and confidence.
2. **Evidence** for the selected item: the photo with its slot, or the transcript snippet with timestamp, highlighted.
3. **Flags and follow-ups**: what the planner must know and what to ask the homeowner.

Editing a field or dropping in a photo triggers the refine endpoint and visibly updates the affected items.

## Open questions (decide early, log in DECISIONS.md)

- Exact model choice per stage and image resolution; measure cost per visit.
- Do we call the vision model once per photo with all questions, or per category? Start with one triage call plus one category-specific fact call.
- How to present confidence: numbers or three levels?
