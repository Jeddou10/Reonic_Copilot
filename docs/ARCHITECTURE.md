# Architecture (proposed, v0)

Status: **agreed starting point, not implemented yet.** Change it through `docs/DECISIONS.md`.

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
                     │   (checklist-driven)│  LLM only words Freetext and items with no topic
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
| 1 | Ingest | code | files | `VisitInput` | Accept any number of photos, a transcript JSON in Reonic format, optional audio |
| 2 | Photo triage | code + VLM (default model) | photo | `PhotoAnalysis` | Code hard gates for extreme blur, flare and darkness; category (primary + up to two secondary), description and quality judgement from one structured call with the default (cheap) vision model. `copilot.photos.triage`. Decision 2026-12-11 |
| 3 | Slot assignment | code + strong VLM double-check | `PhotoAnalysis[]`, checklist Image parts | slot -> files | Many-to-many over **all** triage categories; respects `maxAttachments`; each assignment has a reason; a required slot that looks empty is double-checked with the strong model before it is reported missing |
| 4 | Photo facts | strong VLM (+ default VLM second read for digits) | photo + category | `Fact[]` | Category-specific prompts: tile type, cabinet age signs, fuse type, meter numbers and readings, nameplate data, surroundings, obstacles |
| 5 | Transcript facts | LLM | segments | `Fact[]`, speaker roles | Chunk by time windows with overlap; every fact cites segment indices; keep hedges ("I think") and corrections |
| 6 | Fusion (Fact Store) | code (+ optional text judge) | facts via `record_fact` | claims, open questions | `copilot.fusion`: write gate, verifier, resolver with precedence and compare methods; later statement beats earlier from the same speaker; photo beats a rough statement but `crossSourceDisagreement` keeps it visible. See `docs/FACT_STORE.md` |
| 7 | Item answering | code + LLM | item-topic map + claims | `ItemAnswer[]` | Radio, Checkbox and Image items come from `draft_for_item` in code (option ids, status, fact ids; a declined product suggests `not_applicable`). The LLM is called once per segment only for what code cannot draft: Freetext wording from the drafted claims, and items the map has no topic for. Structured output from the item types; must allow `unknown` |
| 8 | Grounding verifier | code | answers + sources | answers with final status | Rejects unverifiable quotes, invalid option ids, missing evidence; enforces signature and personal-data rules |
| 9 | Assembly + flags | code (+ LLM wording) | answers | `FilledChecklist` | Applies `conditionalAction`; required-but-empty -> `missing`; flag rules from `backend/src/copilot/flags/rules` |
| 10 | Refine | code | user edit | updated `FilledChecklist` | Edits are evidence of type `user` with top priority; dependency graph from conditions and fact usage |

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
