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

## Site submissions from the website and WhatsApp

Start the backend from `backend/` and VisitLens in another PowerShell terminal from `frontend/`.

```powershell
# Backend
uv sync
uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000 --no-access-log

# Frontend
$env:VISITLENS_WEBHOOK_PORT = '8001'  # optional, only for the public WhatsApp callback
npm start
```

Open `http://localhost:3000`, choose a visit, then select **Add site files**. Typed notes, UTF-8 .txt files, JPEG,
PNG or WebP photos, and supported audio including Ogg/Opus appear in **Site submissions**. With the API running,
the original upload is saved before analysis. The browser session owns its visit feeds, so use the same browser
and address when checking WhatsApp submissions. With the API unavailable, the existing simulated upload preview
is available for the recorded demo.

### Enable OpenAI analysis

Add your key to the repo-root `.env` as `OPENAI_API_KEY`. For an input-only model, set `OPENAI_MODEL` to a
Responses model that supports images and structured outputs, and set its rates in `COPILOT_INPUT_PRICE_IN_PER_M`
and `COPILOT_INPUT_PRICE_OUT_PER_M`. Otherwise the configured `COPILOT_TEXT_*` and `COPILOT_VISION_STRONG_*`
models and prices apply. Set `OPENAI_TRANSCRIPTION_MODEL=gpt-transcribe` and its rate in
`COPILOT_STT_PRICE_PER_MIN`. See [current OpenAI pricing](https://developers.openai.com/api/docs/pricing) and
the [OpenAI transcription reference](https://developers.openai.com/api/docs/guides/transcription).
For a small smoke test, the current rates for the following models are shown below.

```dotenv
OPENAI_MODEL=gpt-5.4-mini
COPILOT_INPUT_PRICE_IN_PER_M=0.75
COPILOT_INPUT_PRICE_OUT_PER_M=4.50
OPENAI_TRANSCRIPTION_MODEL=gpt-transcribe
COPILOT_STT_PRICE_PER_MIN=0.0045
```

Once the team approves a small paid smoke test, set `COPILOT_INPUT_MAX_USD` to a positive per-submission
allowance and restart the backend. The default is cache-only. The machine budget also applies.

### Connect a Meta test number

1. In [Meta for Developers](https://developers.facebook.com/apps/), create an app and add the WhatsApp use case.
   In **WhatsApp → API Setup**, select the provided test number and add and verify your own WhatsApp number as
   a test recipient. Use the dashboard's built-in test message to check your recipient.
2. Set `WHATSAPP_BUSINESS_NUMBER` to the test number with country code and digits only, and
   `WHATSAPP_PHONE_NUMBER_ID` to the separate Phone Number ID. Copy the dashboard token into
   `WHATSAPP_ACCESS_TOKEN`, the Graph API version from its example request into `WHATSAPP_API_VERSION`, and the
   secret from **App settings → Basic** into `WHATSAPP_APP_SECRET`. Generate your own random
   `WHATSAPP_VERIFY_TOKEN` for the callback. Keep all of these in `.env` and restart FastAPI.
3. With the webhook proxy running on port 8001, run
   `cloudflared tunnel --url http://127.0.0.1:8001`. Copy the temporary HTTPS origin into `PUBLIC_BASE_URL` in
   `.env` for reference. Tunnel port 8001 only. Its proxy exposes the webhook path and rejects access to the
   website, visit feeds and uploads. See [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
4. In **WhatsApp → Configuration**, enter your public origin followed by `/api/whatsapp/webhook` as the callback
   URL and enter the same verify token. Select **Verify and save**. Subscribe to the `messages` field for
   `whatsapp_business_account`, and confirm the app is subscribed to the test WhatsApp Business Account.
   See [Meta's webhook setup](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/) and
   [Meta's WhatsApp Cloud API collection](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api).
5. On the local visit page, select **Continue on WhatsApp** and send the prefilled message from your verified
   phone. The link can be redeemed once within 30 minutes. Send a fictional text note, photo and voice note.
   Both channels appear under **Site submissions**, and WhatsApp sends a text reply after processing.
   If a Quick Tunnel restarts, update the callback URL in Meta. Renew an expired dashboard token before retrying.

Uploads and state are stored in `out/submissions/`. Media is scoped to the website session. Failed analysis
leaves the original available, and a voice transcript remains available if later summary generation fails.
An interrupted background job is marked failed on restart. This demo uses one local server and one browser
session, and the per-submission analysis appears in the feed rather than editing the checklist.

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
