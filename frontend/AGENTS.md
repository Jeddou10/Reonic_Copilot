# frontend/AGENTS.md

VisitLens: the installer's web app. Read the root `AGENTS.md` first.

Plain ES modules, no build step, no npm dependencies. A small Node static server (`server.mjs`) serves the pages and
the organizer data. See `docs/DECISIONS.md` (2026-12-12) for why this is not Vite + React.

## Run

```bash
python scripts/setup_data.py --src <folder with the organizer zips>   # once, from the repo root: fills data/raw/
cd frontend
npm test        # 4 + 5 + 7 + 11 checks, no network
npm start       # http://localhost:3000  (another port: VISITLENS_PORT=3100 node server.mjs)
```

The server reads the checklist, the three transcripts and the 48 photos from `../data/raw/` (gitignored, never
commit it). Pages: `/` is the visits board, `/visits/<id>` a visit (`?detail=roof` opens a panel, `?live` listens
for updates).

## Files

| File | What it does |
|---|---|
| `server.mjs` | Static server; maps `/data/*` and `/photos/<file name>` to `data/raw/` (any image name, no folders); `POST /api/updates` + SSE `/api/stream` for live updates |
| `board.html`, `board.css`, `board.js` | Visits board: stage columns, KPIs, search, "New visit" dialog |
| `board-data.js` | Computes stage, counts and KPIs from each visit's checklist state |
| `visits.js` | The three demo visits (Becker, Fischer, Hoffmann) and their list details |
| `visit-data.js` | Hand-recorded answers for Becker, labelled "Recorded sample" on the board and the page (not copilot output) |
| `visit-store.js` | Visit state shared by board and visit page (sessionStorage for now), including files added on a visit page |
| `index.html`, `styles.css`, `app.js` | Visit page: progress bar, wishes card, component cards, detail panel, inline edits |
| `checklist-model.js` | Reads the checklist JSON into items, options and conditions |
| `checklist-layout.js` | Groups the example checklist's items into components for display |
| `component-summaries.js` | One-line summary per component |
| `house-model.js` | 3D house with hotspots per area |
| `visit-updates.js` | Validates and applies one live update to the page state |
| `simulation.js`, `simulate.mjs` | Recorded pipeline run, and a script that posts it to a running server |
| `pdf-summary.js`, `vendor/jspdf*` | PDF summary (jsPDF, MIT) |
| `run-adapter.js` | FilledChecklist (pipeline output) → live updates: statuses, values, quotes, photos, conflict options, flags and follow-ups in item notes; signatures never sent |
| `fake-extract.js` | **Test stand-in.** "Add site files" makes a FilledChecklist from photos and text notes using option words, title keywords and photo filenames. Voice notes show a receipt pending transcription. Simulated answers keep their label in the PDF, and conflicting notes leave installer and photo-backed answers in place. Uses `run-adapter.js` in merge mode |
| `upload-files.js` | Photo downscaling for both upload dialogs |
| `load-run.mjs` | `npm run load-run -- <run folder>`: posts a pipeline run to the running server, prints which visit page to open |
| `fixtures/filled_checklist.sample.json` | Hand-written FilledChecklist (valid against the schema, verbatim quotes) for the adapter test; not pipeline output |
| `test-simulation.mjs`, `test-visits.mjs`, `test-run-adapter.mjs`, `test-fake-extract.mjs` | `npm test` |
| `UPDATES.md` | Format of the live updates |

## Backend connection

Show a pipeline run on the page (no API needed yet):

```bash
cd backend && uv run python -m copilot.pipeline ../data/testcases/c-002-becker-hp-pv/visit.json --max-usd 0
cd ../frontend && npm start                                       # in another terminal
npm run load-run -- ../out/runs/c-002-becker-hp-pv               # newest run; prints: open /visits/becker?live
```

`run-adapter.js` maps the contract to the page (UPDATES.md). The page opened is the visit whose transcript the run
used, so the quotes match. Still open: a flags panel (flags only appear in item notes), the board does not list test
visits by id, and the component grouping fits the example checklist only (`x-001` items fall under "Other
fields"). Once the API (A5) exists the app talks to the backend only through it; the live-update endpoints in
`server.mjs` and the `TODO(pipeline)` comments in `board.js` and `app.js` ("Add site files") are the places to connect: send the files to the pipeline instead of `fake-extract.js` and show its FilledChecklist the same way.

## What the UI must do (judged as "user fit")

- **Upload**: drop unsorted photos, a transcript JSON, or record a voice note.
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
