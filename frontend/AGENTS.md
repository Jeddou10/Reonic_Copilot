# frontend/AGENTS.md

VisitLens: the installer's web app. Read the root `AGENTS.md` first.

Plain ES modules, no build step, no npm dependencies. A small Node static server (`server.mjs`) serves the pages and
the organizer data. See `docs/DECISIONS.md` (2026-12-12) for why this is not Vite + React.

## Run

```bash
python scripts/setup_data.py --src <folder with the organizer zips>   # once, from the repo root: fills data/raw/
cd frontend
npm test        # 4 + 5 + 11 + 11 + 22 checks and a loopback proxy test, no network
npm start       # http://localhost:3000  (another port: VISITLENS_PORT=3100 node server.mjs)
```

The server reads the checklist, the three transcripts and the 48 photos from `../data/raw/` (gitignored, never
commit it). Pages: `/` is the visits board, `/visits/<id>` a visit (`?detail=roof` opens a panel, `?live` listens
for updates).

## Files

| File | What it does |
|---|---|
| `server.mjs` | Static server; maps `/data/*` and `/photos/<file name>` to `data/raw/` (any image name, no folders); `POST /api/updates` + SSE `/api/stream` for live updates; forwards `/api/health` and `/api/visits*` to the copilot API (`VISITLENS_API`, default `http://127.0.0.1:8000`), 502 with one sentence when it is down; loopback proxy for private site submissions (`/api/input/*`) and an optional webhook-only listener (`VISITLENS_WEBHOOK_PORT`) |
| `api-client.js` | The copilot API as the page uses it (no DOM): create from a test case, run, wait for the result (polls through queued/running, also past a previous result while a re-run is queued), PATCH an item, POST photos (original files), POST inputs (photos, transcript, voice notes added later), the photo check (`/photos/check`, badge state, camera toast, send label); edit bodies (part texts → option ids, author Installer) and one readable sentence per error |
| `board.html`, `board.css`, `board.js` | Visits board: stage columns, KPIs, search, "New visit" dialog (with the API: only name and address required; optional original photos, transcript JSON, checklist JSON and voice note to `POST /api/visits`, run only when files were given, then the visit page; lists the API's uploaded visits; without it: the simulated card). A "⋯" menu per card (popover, bottom sheet on phones): open, mark ready for planner despite open issues (confirmed, kept as `readyAt`, the card says "marked ready · N open"), send to planner, move back, delete (API visits: `DELETE /api/visits/{id}`, permanent; samples: hidden in this tab with Undo) |
| `board-data.js` | Computes stage, counts and KPIs from each visit's checklist state |
| `visits.js` | The three demo visits (Becker, Fischer, Hoffmann) and their list details |
| `visit-data.js` | Hand-recorded answers for Becker, labelled "Recorded sample" on the board and the page (not copilot output) |
| `visit-store.js` | Visit state shared by board and visit page (sessionStorage for now), including files added on a visit page, the "marked ready" override (`readyAt`), `sentAt`, and deleted or removed visits (the visit page then says "This visit was deleted") |
| `index.html`, `styles.css`, `app.js` | Visit page: progress bar, wishes card, component cards, detail panel, inline edits; on API visits the "Add to this visit" group (camera, photos, voice note, transcript dialog with the photo check) and the empty state of a visit with nothing yet |
| `theme.js`, `theme.css` | Light, dark and Christmas themes: a small icon button at the top of both pages cycles them (kept in localStorage; `?theme=dark` in the URL). theme.css overrides the colour variables; Christmas adds a Santa-red header, hats, bows, glowing lights, snow, a sleigh, a snowy landscape and a banner (motion off with reduced motion) |
| `visitlens-logo.svg` | VisitLens logo (lens with a house in it) used as favicon; the same mark is inline SVG in the brand of both pages so themes recolour it. `reonic_logo*.png` stay for the PDF summary |
| `checklist-model.js` | Reads the checklist JSON into items, options and conditions |
| `checklist-layout.js` | Groups the example checklist's items into components for display |
| `component-summaries.js` | One-line summary per component |
| `house-model.js` | 3D house with hotspots per area |
| `visit-updates.js` | Validates and applies one live update to the page state |
| `simulation.js`, `simulate.mjs` | Recorded pipeline run, and a script that posts it to a running server |
| `pdf-summary.js`, `vendor/jspdf*` | PDF summary (jsPDF, MIT) |
| `run-adapter.js` | FilledChecklist (pipeline output) → live updates: statuses, values, quotes, photos, conflict options, flags and follow-ups in item notes, installer edits marked; signatures never sent. `fieldsFromRun` + `changedKeys` swap an API result in without a reset; `flagsView` for the flags panel |
| `fake-extract.js` | **Test stand-in.** "Add site files" makes a FilledChecklist from photos and text notes using option words, title keywords and photo filenames. Voice notes show a receipt pending transcription. Simulated answers keep their label in the PDF, and conflicting notes leave installer and photo-backed answers in place. Uses `run-adapter.js` in merge mode |
| `upload-files.js` | Photo downscaling for the thumbnails; names and formats for photos and voice notes captured in the browser |
| `text-summary.js`, `summary-disclosure.js` | Summary-first text, display only: cleans a note (internal tags, model names, raw keys, repeated item names, duplicates) into one short line plus details (pure, `test-text-summary.mjs`), and the shared "More" / "Less" block that shows them |
| `site-inputs.js` | Sends original files and typed notes to the shared input API, lists website and WhatsApp submissions, and opens the WhatsApp link |
| `load-run.mjs` | `npm run load-run -- <run folder>`: posts a pipeline run to the running server, prints which visit page to open |
| `fixtures/filled_checklist.sample.json` | Hand-written FilledChecklist (valid against the schema, verbatim quotes) for the adapter test; not pipeline output |
| `test-simulation.mjs`, `test-visits.mjs`, `test-run-adapter.mjs`, `test-fake-extract.mjs`, `test-api-client.mjs`, `test-site-input-proxy.mjs` | `npm test` |
| `UPDATES.md` | Format of the live updates |

## Backend connection

With the copilot API (A5), the demo path:

```bash
cd backend && uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000   # terminal 1, cache only ($0)
cd frontend && npm start                                                     # terminal 2
```

The API reads the model names from `.env` (the cache key contains them). In a worktree without `.env`, pass the
non-secret model settings as environment variables (copy the values from the shared `.env`, no key): otherwise every
photo and the transcript are "not analysed" at $0 and the page stays nearly empty (the costSafety message names the
empty settings).

After a reload, "Changes" is rebuilt from the API result (an edited item's `history[0]` is the copilot's draft). An
uploaded visit whose run never finished (`/result` answers 409 `created` or `failed`) is started once more when its
page opens; the board loads the result of visits the API lists as `stored` (after an API restart).

On `/visits/hoffmann` (also Becker, Fischer) **Run the copilot** creates a new API visit from the cached test case
with the same transcript (`testcase` in `visits.js`), runs it, and fills the page through `run-adapter.js`; photos come
from `/api/visits/<id>/photos/<name>`. The flags panel lists the run's flags and follow-up questions. Edits and
"Add photo" go to the API (PATCH / POST with the original file) and the page swaps in the result, keeping "Changes".
On API visits "Add site files" is replaced by **Add to this visit** (in the heading, a bottom bar on phones): Take photo
(live camera via getUserMedia, full-resolution JPEG `photo-<time>.jpg`, the device camera app as fallback), Upload photos
(picker or drag and drop), Voice note (MediaRecorder, `voice-note-<time>.webm|.ogg`, or an audio file) and Transcript
(Reonic JSON, hidden once the visit has one). They post the original files to `POST /api/visits/{id}/inputs`, which
starts a re-run; the replay bar follows it and the page fills as after a run, keeping "Changes". Each photo is checked
as soon as it is taken or picked (`POST /photos/check`, `mode=code` then `mode=full`): a badge (Looks good / Check this
photo / Not usable), what it shows, problems, tips and Retake / Remove / Keep anyway; a missing check never blocks
sending. A visit created without files shows an empty state with the same four buttons. The group shows only when
`/api/health` answers; without the API everything below works as before. The page never sends `maxUsd`; texts about
"$0 / cached answers only" show only when health says `spendAllowedUsd` is 0. The API visit id is kept in
sessionStorage, so a reload loads its result again. **New visit** on the board (API up) needs only the homeowner and
the address; it sends any original photos, the transcript JSON (Reonic format), an optional checklist JSON and an optional
voice note to `POST /api/visits`, starts the run when there are files, and opens `/visits/<id>`, which waits for the
result like a test-case run (or shows the empty state). A refused upload lists every problem and
warning under the form. The board lists uploaded visits from `GET /api/visits`, so they survive a new tab or a restart.
The House page's **Site Assistant** (D8) records or uploads a completed installer memo after a run, lists saved notes,
and shows grounded changes and actionable questions. Mic capture requires localhost or HTTPS.
With spending off (`spendAllowedUsd` 0) a voice note the copilot has not transcribed before is uploaded but reported as not analysed.

Start FastAPI on loopback alongside the website to enable **Site submissions**. The Node server proxies the
submission routes to `127.0.0.1:8000`. Set `VISITLENS_API_PORT` when FastAPI runs on a different port.
**Add site files** sends original files to the API while the preview thumbnails stay in the browser. The
standalone frontend still uses the simulated checklist preview when FastAPI is offline.

Set `VISITLENS_WEBHOOK_PORT` to enable a separate loopback listener for the Meta callback. That listener only
accepts `GET` and `POST` on `/api/whatsapp/webhook`. Expose the webhook listener through the HTTPS tunnel.

Show a pipeline run on the page without the API:

```bash
cd backend && uv run python -m copilot.pipeline ../data/testcases/c-002-becker-hp-pv/visit.json --max-usd 0
cd ../frontend && npm start                                       # in another terminal
npm run load-run -- ../out/runs/c-002-becker-hp-pv               # newest run; prints: open /visits/becker?live
```

`run-adapter.js` maps the contract to the page (UPDATES.md). The page opened is the visit whose transcript the run
used, so the quotes match. Still open: the board does not list test visits by id, and the component grouping fits the example checklist only (`x-001` items fall under "Other
fields"). The app talks to the backend only through the API (`api-client.js`).

## What the UI must do (judged as "user fit")

- **Upload**: drop unsorted photos, a transcript JSON, or record a voice note, at creation or any time later.
- **Checklist pane**: blocks, segments and items in checklist order; status chip per item (filled, missing, conflict, needs human, not applicable); confidence.
- **Evidence pane**: clicking an item shows its photo(s) with slot name, or the transcript snippet with timestamp and the quote highlighted. Conflicts show both sides side by side.
- **Flags pane**: flags by level, each linked to items and evidence; follow-up questions for the homeowner.
- **Refine**: edit any field, add a photo to a slot, mark not applicable; the result updates and keeps history.
- Signatures are visible but always empty.

## Rules

- Talk to the backend only through the API in `backend/src/copilot/api/`.
- Keep it simple and fast; polish the three panes rather than adding pages.
- Use fictional data only.
- Git: work on a task branch and open a pull request; never commit to `main` (root `AGENTS.md`, section 7).
