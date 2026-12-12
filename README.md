# Reonic Site Visit Copilot

CSEE x OpenAI Hackathon 2026, Reonic track. Turns the unsorted photos and the conversation from a home visit into a filled Reonic installer checklist, with evidence for every answer and flags for what is missing, contradictory or easy to overlook.

> This README is the team quick start. Before submission it becomes the public README: setup, pipeline design, how we tested, results, known limitations, public images used.

## Quick start

```bash
cp .env.example .env                        # add OPENAI_API_KEY and model names
uv run python scripts/setup_data.py         # unpack the organizer zips into data/raw/
cd backend && uv sync && uv run pytest      # install and run setup tests
cd .. && uv run python scripts/check_setup.py
```

`scripts/setup_data.py` looks for the organizer folder next to this repo; pass `--src <folder with data_reonic_.zip>` otherwise.

## Transcribe a voice note

Put a short, single-installer recording with fictional content in `out/voice-notes/`. Set `OPENAI_API_KEY`,
`COPILOT_STT_MODEL` and `COPILOT_STT_PRICE_PER_MIN` using `.env.example`. From `backend/`:

```bash
uv run python -m copilot.transcript.voice_notes ../out/voice-notes/visit.m4a --out ../out/voice-notes/visit.json
```

Language detection is automatic. If you know the expected languages, you can add hints such as `--language de --language en`.
`--cache-only` runs without a new API call. Recordings and results belong in `out/`, not in Git.

Add the following to the visit manifest alongside its existing `transcript` entry. Use unique audio filenames within
a visit. The two paths are repo-relative:

```json
"voiceNotes": [{"audio": "out/voice-notes/visit.m4a", "transcript": "out/voice-notes/visit.json"}]
```

The output is the original-language recognizer text in Reonic's transcript format. The whole note is one consultant
segment starting at `0`; this is the start of the recording, not an exact timestamp for a quote. This tool generates
the transcript only; it does not extract facts or edit the checklist.

## Run the Transcript Analyst

Set `COPILOT_TEXT_MODEL`, `COPILOT_TEXT_PRICE_IN_PER_M`, and `COPILOT_TEXT_PRICE_OUT_PER_M` in `.env` for a text
model that supports Structured Outputs. In model or cascade mode the visit pipeline reads both the meeting and
registered voice notes. See `transcript_analysis.json` for role and extraction diagnostics and `fact_store.json`
for the resulting facts. The default pipeline CLI only replays cache hits; it does not make fresh billable calls.
This first version withholds personal data and known ambiguous numeric formats. Checklist answering is separate.

To test a recording end to end, no checklist or manifest is needed. From `backend/`:

```bash
uv run python -m copilot.pipeline --visit-id recording-test \
  --voice-note ../out/voice-notes/test.m4a --language de --language en
```

Omit the language hints for automatic detection or add `--transcript meeting.json` to compare against an existing
meeting. `--voice-note` is repeatable; it can also be added to a visit-manifest command. A run saves the generated
transcript under `voice_notes/`, the analyst's diagnostics, and the Fact Store snapshot. `run.json` identifies the
original audio and reports any transcription failure. A failed note contributes no facts. Fresh model requests
require a positive `--max-usd` allowance; the default is cache-only.

For recording tests, use the [German scripts and answer keys](docs/TESTAUFNAHMEN_DE.md). The first is a single-person
voice note; the second is a two-person conversation for comparing the recording with a speaker-labelled transcript.

## Run the API

The frontend talks to a FastAPI server (`copilot.api`, endpoint table in its docstring). From `backend/`:

```bash
uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000      # one process; never add --workers
curl -X POST "http://127.0.0.1:8000/api/visits/from-testcase/c-001-hoffmann-heatpump"
curl -X POST "http://127.0.0.1:8000/api/visits/c-001-hoffmann-heatpump/run?wait=true"
curl "http://127.0.0.1:8000/api/visits/c-001-hoffmann-heatpump/result"
```

Runs use cached model answers only (`maxUsd` 0). A request with `{"maxUsd": 1}` gets 403 until the person running
the server sets `COPILOT_API_MAX_USD` in `.env` (ask the team first). Every result has a `costSafety` block saying
what was spent and what was not analysed. Visits are kept under `out/visits/<id>/`; after a restart a visit is rebuilt
from the cache at $0 when it is first requested.

Planner edits: `PATCH /api/visits/<id>/items/<itemId>` with `{"author": "Planner", "value": {"partIds": ["<option id>"]}}`
(or `{"text": ...}`, `{"slots": {"<partId>": ["photo.jpg"]}}`, `"status": "not_applicable"`); added photos:
`POST /api/visits/<id>/photos` (multipart `photos`, optional `itemId` + `partId`). Both return the updated
FilledChecklist; edits are kept in `out/visits/<id>/edits.jsonl` and replayed after every run and restart.

### Demo: the API and the VisitLens page together

Two terminals, both cache only ($0). `data/raw/` must be set up (`scripts/setup_data.py`).

```bash
cd backend && uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000     # terminal 1: the API
cd frontend && npm start                                                       # terminal 2: http://localhost:3000
```

`server.mjs` forwards `/api/health` and `/api/visits*` to the API (another address: `VISITLENS_API=http://host:port`).
Open a visit on the board (Hoffmann for the demo) and press **Run the copilot**: a new API visit is created from its
cached test case, run, and the page fills with answers, evidence and the flags panel; edits and "Add photo" go back
to the API. **New visit** on the board takes the original photos, the transcript JSON and optionally a checklist JSON
and a voice note, sends them to `POST /api/visits` and opens the new visit, which fills the same way. Without the API
the page shows the recorded Becker sample and "Simulate visit" as before, and "New visit" makes a simulated card. After a run the tab keeps showing the API visit
(kept in sessionStorage); close the tab and open the page again for the recorded sample. A photo marked "not needed"
on its own is kept on the page only and is gone after a reload.

## Where to read

| You want | Read |
|---|---|
| What's happening now, who does what | `docs/STATUS.md`, `docs/TASKS.md` |
| The challenge and how it is judged | `docs/CHALLENGE.md` |
| The pipeline | `docs/ARCHITECTURE.md`, `docs/OUTPUT_CONTRACT.md` |
| The data and its traps | `docs/DATA.md`, `docs/data/` |
| Domain knowledge | `docs/DOMAIN.md` |
| How we test | `docs/EVALUATION.md` |
| The demo and submission | `docs/DEMO_AND_SUBMISSION.md` |
| Rules for AI coding agents | `AGENTS.md`, `.claude/skills/` |

## Data

Organizer data is used only for this hackathon and is not committed. Photos are AI-generated; transcripts are fictional. No real personal data is used anywhere in this repository.
