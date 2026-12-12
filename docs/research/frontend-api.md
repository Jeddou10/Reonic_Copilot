# Research: wire the VisitLens frontend to the A5 API

Target: the visit page and the board in `frontend/` get their checklist answers, evidence, flags and refine results
from the A5 API (`backend/src/copilot/api`, merged #86 and #91) instead of recorded fixtures, `fake-extract.js` and
sessionStorage. Input: the installer's clicks (run, upload, edit, add photo). Output: the same page, drawn by
`run-adapter.js` from a real FilledChecklist. Pipeline place: the UI on top of stages 1-8 and refine
(`docs/ARCHITECTURE.md`); tasks D2/D3 with A5.

Written 12 Dec 2026 ~17:00 against `origin/main` 3b4d44e. Spike code: `%TEMP%/fe-spike/` (not in the repo). Spend:
**$0.00** (every run, edit and photo used the LLM cache; the API ran with `COPILOT_API_MAX_USD=0`).

## 1. Success criteria (demo-focused)

| # | Criterion | Target |
|---|---|---|
| S1 | Challenge minimum 1-2: the checklist fills, every answer shows its evidence | a cached test-case visit renders through the API with 0 page-check problems, 0 out-of-range quotes, photos load |
| S2 | Minimum 3: flags for gaps and conflicts | every `filled.flags[]` and `followUps[]` is visible, by level, linked to its items and evidence (today: only inside item notes, item-less flags are lost) |
| S3 | Minimum 4: refine | an edit or an added photo goes to the API and the page re-renders from the returned FilledChecklist, history kept |
| S4 | Cost | $0 in the demo: cached test cases, original photo bytes, `maxUsd` never sent above 0 |
| S5 | Robust demo | the recorded Becker sample, `simulate.mjs` and `load-run.mjs` keep working with the API down; every API error shows one readable sentence |
| S6 | Time | PR 1 about 2.5 h, PR 2 about 1.5 h, inside tonight's deadline with the video still to record |

## 2. What the frontend does today (read in full)

- **Server** `server.mjs`: static files from a whitelist, `/data/checklist.json` (example checklist),
  `/data/transcript-{1,2,3}.json`, `/photos/<name>` **only from `data/raw/images`**, `/visits/<id>` -> `index.html`.
  It owns `POST/GET /api/updates` and `GET /api/stream` (SSE, in-memory log, one shared stream for all pages).
  Any other method than GET/HEAD on other paths gets 405.
- **Visit identity** `visit-store.js` + `visits.js`: three fixed visits (Becker = recorded hand-written sample with
  `simulation: true`, Fischer and Hoffmann `pipeline: 'waiting'`, `fields: null`) plus visits created on the board,
  all merged with per-tab changes in sessionStorage (`fields`, `pipeline`, `draftedAt`, `sentAt`, `uploads`).
  `app.js` takes the id from `/visits/<id>` and shows "Visit not found" for an id the store does not know.
- **Visit page data** `app.js`: always the example checklist from `/data/checklist.json` and the visit's
  `/data/transcript-N.json` (or a typed transcript). Without `?live`: `loadSample()` copies `visit.fields`. With
  `?live`: starts empty, `connectLive()` listens to `/api/stream`; `arrive(update)` -> `receive()` ->
  `checkUpdate` + `applyUpdate` -> `rebuild()`. A `reset` update **clears `aiDrafts` and `changeLog`** (the history).
- **Pipeline output** `run-adapter.js` `updatesFromRun(filled, template, {merge, stage, from, photoSrc})`: reset,
  one update per block, complete. Status map filled/missing/conflict/needs_human/not_applicable -> none/Missing/
  Conflicting/Needs review/Not applicable; Radio/Checkbox values become **part texts**; Image -> one field per part
  with the first photo; transcript evidence -> `excerpts`; alternatives -> conflict `options`; **flags and follow-ups
  only appended to the notes of the items they name** (a flag with no `itemIds` disappears); signatures never sent.
  Evidence of type `user` (an installer edit) is not mapped, so a refined answer is not shown as "Entered by the
  installer".
- **Edits** `commitEdit(entry, patch)`: optimistic local update with part **texts** (`{value: part.text}`, a list of
  texts for Checkbox, free text, `{status: 'Not applicable'}`), `entry.id8` and `entry.slot` (index), pushes the
  `changeLog` (the "Changes" history in the detail panel), saves `fields` to sessionStorage. Twins (the same question
  in both registration forms) are edited together. Nothing goes to a backend. The full item (`entry.item.id`,
  `entry.item.parts[].id`) is available, so the API's ids can be built.
- **Added photos**: `pickPhoto(entry)` -> `commitEdit` with `URL.createObjectURL(file)` (the **original File** is in
  hand here). "Add site files" (`runUploads`) downscales photos with `upload-files.js` (960 px, JPEG q0.78 data URLs),
  reads `.txt` notes and typed notes, and sends everything through `fake-extract.js` (labelled "Simulated").
  Voice notes only get a receipt.
- **Board** `board.js` "New visit": name, address, systems, photos (**downscaled data URLs only, the File is
  dropped**), a free-text transcript textarea, one voice note; stores the visit in sessionStorage under Processing;
  `TODO(pipeline)` at submit.
- **Flags in the UI**: no flags panel (`ui.flags` todo). Issues per component come from item statuses only.
- **Tests**: `npm test` = 4 + 5 + 7 + 11 node checks, no network (`test-run-adapter.mjs` uses the hand-written
  `fixtures/filled_checklist.sample.json`).
- **Rules** (`frontend/AGENTS.md`): plain ES modules, no build, no npm dependencies, talk to the backend only through
  `backend/src/copilot/api/`, polish the panes rather than adding pages, task branch + PR.

## 3. The API as the frontend sees it

Endpoints, status codes and error shapes as in the `copilot.api` docstring (README "Run the API",
`docs/research/api.md`). What matters for the wiring, all confirmed in the spike:

- `POST /api/visits/from-testcase/{caseId}?visitId=<id>` -> 201 summary (`status: created`). Same id again: 409.
  There is **no delete**: a visit id, and its `edits.jsonl`, live on in `out/visits/<id>/` and edits are replayed
  after every run. A rehearsal's edits come back in the demo unless the demo uses a fresh id.
- `POST /api/visits` multipart: `visitId`, `meta` (JSON text, echoed in summaries), `photos`, `transcript` (file) or
  `transcriptText` (must be JSON), `checklist` (optional: example checklist + warning), `voiceNotes`.
- `POST /api/visits/{id}/run` -> 202 `{visitId, status: "queued"}`; again while queued/running -> 409.
- `GET /api/visits/{id}` -> summary `{status: created|queued|running|done|failed|stored, error, photos, meta,
  warnings, edits, run: {answeredItems, costSafety, ...} | null}`: the polling answer.
- `GET /api/visits/{id}/result` -> `{visitId, status, filled, run, costSafety}`; **409 `{detail: {message, status,
  error}}` before a result, also for ~2-4 s after an API restart while the $0 rebuild is `queued`/`running`**.
- `PATCH /api/visits/{id}/items/{fullItemId}` body `{author, value: {partIds}|{text}|{slots: {partId: [files]}},
  status, note}` -> 200 `{filled, run, costSafety, item, refine: {summary: {changedItems, flagsAdded, flagsRemoved,
  followUpsBefore, followUpsAfter, reran, ...}, applied, rejected, changedItems: [{itemId, from, to}],
  flagsAdded: [ids], flagsRemoved: [ids]}}`. The status is **item level**, not per photo part.
- `POST /api/visits/{id}/photos` multipart `photos`, optional `itemId` + `partId` (both or neither) -> same as PATCH
  plus `files` (the evidence names the API gave them).
- `GET /api/visits/{id}/photos/{name}`, `/checklist`, `/transcript`.
- Each refined item carries `history: [{status, value, evidence, note, replacedAt}]` and evidence
  `{type: "user", author, at}`.

## 4. Decision 1: connection — proxy in `server.mjs` (recommended)

| | Proxy `/api/visits*` + `/api/health` in `server.mjs` | Browser calls :8000 with CORS |
|---|---|---|
| Origin | one (`localhost:3000`): relative URLs `/api/visits/...` everywhere, also in `<img src>` | two; every URL needs the API base, a config global in each page |
| Config | `VISITLENS_API` env var for `server.mjs` (default `http://127.0.0.1:8000`) | a JS constant or a query param; CORS list `COPILOT_API_CORS_ORIGINS` must include the page origin, so `VISITLENS_PORT=3100` breaks it silently |
| API down | proxy answers **502 with one sentence** ("The copilot API is not running at ... Start it: ...") | `fetch` throws `TypeError: Failed to fetch`, no reason |
| Multipart, large files | streamed with `request.pipe(upstream)`; no Node size limit on that path (FastAPI's 300 MB / 25 MB caps apply) | direct |
| Collision | none: `/api/updates` and `/api/stream` stay in Node; only `/api/health`, `/api/visits`, `/api/visits/*` are forwarded; `/visits/<id>` pages are untouched | none |
| Cost | ~25 lines in `server.mjs`, `node:http` only (no dependency) | 0 lines in Node, more in pages |

**Recommend the proxy.** Spike (`fe-spike/proxy-server.mjs`, a copy of `server.mjs` plus the block below): health,
from-testcase, run, polling, result, checklist, transcript, photo GET, PATCH JSON, multipart photo POST and a 9.3 MB
multipart create all passed through unchanged; with the API stopped, every proxied path returned the 502 sentence while
the static pages and `/api/updates` kept working.

```js
// server.mjs, before the GET/HEAD-only check
const API = new URL(process.env.VISITLENS_API ?? 'http://127.0.0.1:8000');
const isApiPath = (path) => path === '/api/health' || path === '/api/visits' || path.startsWith('/api/visits/');
function proxy(request, response) {
  const headers = { ...request.headers, host: API.host };
  delete headers.connection;
  const upstream = httpRequest({ protocol: API.protocol, hostname: API.hostname, port: API.port,
    method: request.method, path: request.url, headers }, (reply) => {
    response.writeHead(reply.statusCode, reply.headers);
    reply.pipe(response);
  });
  upstream.on('error', () => {
    if (response.headersSent) return response.destroy();
    json(response, 502, { detail: `The copilot API is not running at ${API.origin}. Start it: cd backend && uv run uvicorn copilot.api:app --port 8000` });
  });
  request.pipe(upstream);
}
// in the handler, after the /api/stream line:  if (isApiPath(path)) return proxy(request, response);
```

No web sweep was needed: Node's `http.request` + `pipe` streams multipart bodies and binary replies as is; SSE is not
proxied (it stays in Node).

## 5. Decision 2: the demo flow, end to end (minimal)

The three board visits map to cached test cases with the **same transcript**, so quotes and 3D areas match:
Hoffmann = `c-001-hoffmann-heatpump` (transcript-3), Becker = `c-002-becker-hp-pv` (transcript-1), Fischer =
`c-003-fischer-pv-battery-hp` (transcript-2). Add `testcase: '<caseId>'` to each entry in `visits.js`.

1. **Board -> Hoffmann (Processing / "copilot has not run")** -> visit page shows a **"Run the copilot"** button
   (only for a visit with `testcase` or an API id, and only when `GET /api/health` answers 200).
2. **Create**: `POST /api/visits/from-testcase/c-001-hoffmann-heatpump?visitId=hoffmann-<base36 time>` — a fresh
   API id per run, so a rehearsal's edits are never replayed in the demo. Keep `{apiId}` for this visit in
   sessionStorage (`visit-store.js` `saveApi`), so a reload reuses it.
3. **Run**: `POST /api/visits/{apiId}/run` with body `{}` (never send `maxUsd`). The replay bar says
   "Copilot · queued / running · 2 s" from polling `GET /api/visits/{apiId}` every 700 ms (spike: 6 polls at 500 ms,
   3.5 s from create to done for c-001; 1.0 s for an uploaded c-002).
4. **Load the result**: `GET /result` -> `updatesFromRun(filled, checklist, {photoSrc, stage: 'Copilot run'})` with
   `photoSrc = (file) => '/api/visits/' + encodeURIComponent(apiId) + '/photos/' + encodeURIComponent(basename(file))`
   -> `arrive()` each update with ~450 ms between blocks, so the page fills block by block (the API has no
   per-stage stream; the status line is honest about it). Checklist from `GET /api/visits/{apiId}/checklist`,
   transcript from `/transcript` (both identical to `/data/...` for the test cases, checked). Save the fields with
   `savePipeline(id, fields, 'done', draftedAt)` so the board card moves to Needs review. The visit note says
   "Copilot run · cached model answers, $0" plus `costSafety.message` when `complete` is false.
5. **Evidence**: unchanged UI: photos through the API photo URL (200 `image/jpeg`), quotes with speaker and
   timestamp from the API transcript.
6. **Flags panel** (new, `ui.flags`): `filled.flags` grouped high / medium / low, each with its category, text,
   suggested action, links to its items (existing `a[data-detail][data-field]` handler opens the detail panel on the
   row) and evidence (photo thumbs -> `openEvidence`, quotes -> `openTranscript(segment)`); flags without `itemIds`
   (c-001: "Photo ... is unusable") still shown; follow-up questions by audience below. c-001 shows 6 flags and 3
   follow-ups (meter cabinet replacement likely, outdoor unit 3.6 m from the neighbour, meter reading conflict
   48213 vs 27519.4, nameplate retake, unusable photo, passage not measured).
7. **Edit a field**: `commitEdit` keeps its optimistic local update and history, then (API visits only)
   `PATCH /api/visits/{apiId}/items/{entry.item.id}` per target (twins too), body built from the page patch:
   Radio/Checkbox texts -> `partIds` via `item.parts.find(p => p.text === t).id`, free text -> `{text}`,
   "Not needed" -> `{status: 'not_applicable'}`, `author: 'Installer'`. On 200, re-render from the returned
   `filled` **without a reset** (see 7.3), keep `changeLog`, announce `refine.summary` ("1 answer changed, follow-ups
   3 -> 2"). On error, put the previous field back and show the reason.
   Demo pick for c-001: "What are the dimensions of the narrowest passage" (missing) -> type "80 cm wide, 190 cm
   high": the item turns filled, `Entered by the installer`, and the follow-up question about the passage disappears
   (3 -> 2). Or "Option for reduced grid fees" (missing) -> "Module 1".
8. **Add a photo into a slot**: `pickPhoto(entry)` -> show the object URL at once, then
   `POST /api/visits/{apiId}/photos` with the **original File**, `itemId = entry.item.id`,
   `partId = entry.item.parts[entry.slot ?? 0].id`; on 200 re-render from `filled` and announce
   `refine.flagsAdded` (spike: adding a roof close-up to c-001 added "Possible asbestos roof" and a solar-thermal
   conflict: the flags panel visibly changes).
9. **Board upload (PR 2)**: "New visit" sends `POST /api/visits` (FormData: `visitId` from the name,
   `meta` {name, address, systems, installer}, the **original `File`s**, the transcript **JSON file**, the voice note)
   -> run -> open `/visits/<id>`, which polls and loads like step 3-4. Demo input: the 12 c-001 photo files plus
   `transcript-3.json`; original bytes hit the cache even when renamed (spike: `IMG_0001.jpeg`... 53/53 cache hits,
   $0, 60 answered).

## 6. Decision 3: what stays simulated or hidden, and degrading without the API

- **Stays as today**: the Becker recorded sample (`visit-data.js`, "Simulate visit"), `simulate.mjs`, `load-run.mjs`,
  `?live` + SSE. Non-API visits keep local edits in sessionStorage only.
- **Text notes** (`.txt`, typed notes in "Add site files"): the backend has no notes input (api.md F18). For API
  visits, keep them going through `fake-extract.js` with the "Simulated" label, or hide the notes field on API
  visits (simpler, recommended for the demo). Never send them as if analysed.
- **Voice notes after the run**: refine takes photos only. Hide them in "Add site files" on API visits. At create
  time the API accepts them, but at $0 an uncached note is refused and `costSafety` says "1 voice note(s) not
  analysed": show that sentence, do not pretend.
- **Photos in "Add site files" on API visits**: send the original files without a slot
  (`POST /photos`, no itemId); the pipeline places them. Thumbnails can stay downscaled.
- **API down** (`GET /api/health` fails or 502): no "Run the copilot" button, the visit note says "The copilot API
  is not running: showing Reonic's transcript only" (Hoffmann, Fischer) or the recorded sample (Becker). An API
  visit already in the tab shows its last saved fields (sessionStorage) with "Not connected: edits are not saved to
  the copilot", and edits revert with that message.

## 7. Decision 4: failure modes (spike-confirmed unless marked "code")

| # | Failure | Example | What the UI does |
|---|---|---|---|
| U1 | API not running | proxy 502 `{detail: "The copilot API is not running at http://127.0.0.1:8000. Start it: ..."}` | hide Run, show the sentence, keep recorded/sample paths |
| U2 | Second run or edit while running | run twice: 409 "a run or an edit of visit ... is already in progress"; PATCH during a run: 409 "a run of visit ... is in progress; edit when it is done" | disable Run while polling; edits wait for `done` (button disabled with "The copilot is still running") |
| U3 | Result not there yet, also right after an API restart | `GET /result` 409 `{detail: {message: "no result yet: run the visit first", status: "queued"}}`; 4 s later 200 with `run.rebuilt: true`, edits replayed | treat 409 with status queued/running as "keep polling"; created/failed -> show Run / `error` |
| U4 | 422 refused upload, every problem at once | free-text transcript: `problems: ["transcriptText is not JSON: ...", "nothing to analyse: ..."]`, warnings: slugged id, no checklist | list `problems` under the form; show `warnings` as a note after create |
| U5 | 422 rejected edit | bad option: `rejected: [{reason: "option ids not in this item: ['nope']"}]`; signature: "Signature items are signed on the device"; missing author: "an edit needs an author" | revert the local edit, show `reason`; never send signatures; always send `author` |
| U6 | Item id 8 characters | `PATCH .../items/493519fa` -> 404 "no item 493519fa" | always `entry.item.id` (full UUID) |
| U7 | costSafety incomplete | `"Partial: 1 photo(s) not analysed because spending is off (maxUsd 0)."`, `refused.photos: ["meter-960.jpeg"]` | show `costSafety.message` in the replay bar and the visit note when `complete` is false |
| U8 | **Re-encoded photo misses the cache** | the 960 px q0.78 copy of a cached meter photo: refused at $0, `usable: degraded`, no description; the original bytes of the same photo, renamed `IMG_2041.jpeg`: cached, triaged, placed | upload `entry.file` (the original `File`) always; downscaled data URLs for thumbnails only (board and "Add site files") |
| U9 | Same photo twice | 409 "again.jpeg is already in this visit as IMG_2041.jpeg" | show it, drop the optimistic thumbnail |
| U10 | Large upload | 12 originals, 9.3 MB, create 338 ms through the proxy; caps 25 MB/file, 300 MB/request -> 413 naming the file | show the 413 sentence; no sessionStorage for API photos (today's board stores data URLs and fails "too large to keep in this tab") |
| U11 | "Not needed" on one part of a multi-part photo item | API status is item level: PATCH `not_applicable` would mark every part (code) | for multi-part Image items keep "Not needed" local only, or send it only for single-part items |
| U12 | A `reset` wipes history | `receive()` clears `aiDrafts` and `changeLog` on reset (code) | after an edit, rebuild fields from the result into a fresh object and swap, no reset update |
| U13 | Rehearsal edits replayed in the demo | no delete endpoint; `edits.jsonl` is replayed after every run (code + spike: 6 edits replayed after a rerun) | fresh API id per "Run the copilot" (`<page id>-<base36 time>`) |
| U14 | A photo from another house changes facts | adding Becker's meter photo to Hoffmann changed the meter-cabinet flag text; a roof photo made solar thermal a conflict | in the demo add a photo that fits the visit (or show this on purpose as "a new photo re-checks everything") |
| U15 | Stale flag after an answer (backend, not UI) | after typing the passage size, the follow-up went away but flag "Passage to the boiler room not measured" stayed | report to the flags owner; the UI shows what the API returns |
| U16 | Checkbox saved with nothing ticked | `partIds: []` (code, not tried) | if refine rejects it, U5 handles it |

## 8. Spike results (`%TEMP%/fe-spike/spike1.mjs`, `spike2.mjs`, `spike3.mjs`)

Setup: worktree at `origin/main`, `data/raw` copied in (deleted afterwards), `uv sync`, API
`uvicorn copilot.api:app --port 8000` with the shared `.env` loaded in a subshell, the shared LLM cache,
`COPILOT_API_MAX_USD=0`; `proxy-server.mjs` on port 3100. Both servers stopped by PID at the end.

| Hop | Result |
|---|---|
| from-testcase c-001 + run + poll via proxy | 201, 202 `queued`, second run 409, `done` after 3.5 s; `costSafety`: "Complete: 65 model calls, 65 from the cache, new spend $0.00." |
| result -> `run-adapter.js` -> page model | 61 items (14 filled, 10 needs_human incl. 7 signatures, 4 missing, 33 not_applicable), 6 flags, 3 follow-ups; 5 updates, adapter warnings `[]`, `checkUpdate` problems `[]`, excerpts out of range `[]`, `buildModel` layout warnings 0, page shows 14 of 23 answered, 8 issues; API checklist and transcript byte-equal to `/data/checklist.json` and `/data/transcript-3.json` |
| photo through proxy | 9 distinct photo URLs; `GET /api/visits/c-001.../photos/<name>` 200 `image/jpeg`; unknown name 404 |
| PATCH (ids built the way `commitEdit` would) | Radio missing -> "Module 1": 200 in 54 ms, item filled, evidence `user`; free text: 200, follow-ups 3 -> 2; not applicable: 200; bad option, signature, no author: 422 with reasons; id8: 404 |
| photo POST | original bytes into an empty slot (`itemId` + `partId`): 200 in 254 ms, slot filled, `files: ["IMG_2041.jpeg"]`, served through the proxy; same bytes again 409; browser-style 960 px copy: 200 but "Partial: 1 photo(s) not analysed ..."; another original without slot: 200, 2 flags added |
| re-render from the PATCH/photo response | `updatesFromRun` on the returned `filled`: 5 updates, no warnings, 16 filled, 4 to check |
| rerun after edits | PATCH during the run 409; after `done` all 6 accepted edits were replayed |
| multipart create via proxy | free-text transcript 422 with both problems; 11 original c-002 photos + transcript file (9.3 MB): 201 in 338 ms, run 1.0 s, 53/53 cache hits, $0, 60 answered; the same with photos renamed `IMG_0001.jpeg`...: also 53/53 cached |
| API restart | visits listed `stored`; first `GET /result` 409 status `queued`; 4 s later 200, `rebuilt: true`, edits and added photos back |
| API down | every proxied path 502 with the start command; `/`, `/api/updates` still 200 |

What broke or needs code: nothing in the API. On the frontend side, all of U6, U8, U11, U12 and U13 are real code
issues the wiring must handle; the `user` evidence is not mapped to "Entered by the installer" yet; flags without
items are not shown anywhere.

## 9. Plan: two small PRs (frontend only, no backend change needed)

Branch from `main`; never commit `data/raw`; follow `frontend/AGENTS.md`; update the file table there, `UPDATES.md`
(proxy section) and `docs/DECISIONS.md` (proxy, fresh API id per run, notes/voice hidden on API visits).

### PR 1 — `feat/D2-api-visit-page` (about 2.5 h): run, show, flags, edit, slot photo

Tests first, in a new `frontend/test-api-client.mjs` (added to `npm test`; no network; uses the example checklist and
`fixtures/filled_checklist.sample.json`):

1. **Edit bodies** (`api-client.js`, no DOM): `editBody(item, patch)` -> Radio text -> `{partIds:[id]}`, Checkbox
   texts -> `{partIds:[...]}`, Freetext -> `{text}`, `{status:'Not applicable'}` -> `{status:'not_applicable'}`,
   always `author: 'Installer'`; Signature -> `null` (never sent); an unknown text -> `null` plus a reason.
   `slotTarget(entry)` -> `{itemId: item.id, partId: item.parts[slot ?? 0].id}`.
2. **Errors**: `problemText(status, body)` for 502 `detail` string, 422 `{problems}`, 422 `{rejected:[{reason}]}`,
   409 `{detail:{message,status}}`, 413 -> one sentence; `keepPolling(409 body)` true for queued/running.
3. **Photo URLs**: `photoSrcFor(apiId)('a/b/IMG 1.jpeg')` -> `/api/visits/<apiId>/photos/IMG%201.jpeg`.
4. **Adapter**: evidence `{type:'user'}` -> patch `by: 'installer'` (run-adapter, small change; `fieldState` already
   keeps it); a new `flagsView(filled, template)` (in `run-adapter.js` or `flags-view.js`) groups flags by level
   high -> low, resolves `itemIds` to `{id8, slot keys, title}`, keeps item-less flags, lists photo files and
   transcript segments, and follow-ups by audience.
5. **Swap without reset**: `fieldsFromRun(filled, template, opts)` returns a fresh fields object (apply the updates
   to `{}`), and `changedKeys(old, next)`; test that an edit result changes exactly the edited keys.

Then the code:

- `server.mjs`: the proxy block (section 4), `VISITLENS_API`; add `/api-client.js` (and `/flags-view.js`) to
  `publicFiles`.
- `visits.js`: `testcase` per visit. `visit-store.js`: `saveApi(id, {apiId})`, merged in `allVisits()`.
- `app.js`:
  - on load, `GET /api/health`; an API visit (stored `apiId`) loads its checklist, transcript and result (polling
    U3) instead of the sample;
  - "Run the copilot" in the replay bar for `testcase` visits (create with a fresh id, run, poll, arrive block by
    block, `savePipeline`);
  - `commitEdit` -> PATCH per target after the optimistic update; on 200 swap fields from the result (no reset),
    keep `changeLog`, announce `refine.summary`; on error revert and announce;
  - `pickPhoto` -> POST photo with the original file and slot ids;
  - "Not needed" on a multi-part photo item stays local (U11);
  - the visit note shows the run source and `costSafety.message` when incomplete.
- `index.html` + `styles.css` + `app.js` `renderFlags()`: a "Flags" section between the house and the checklist (nav
  link "Flags"), drawn from `flagsView` on every result.

Done when:
- `npm test` passes, including the new file.
- With the API and `npm start` running (`COPILOT_API_MAX_USD=0`), `/visits/hoffmann` -> "Run the copilot" fills the
  page in under 6 s. It shows "Complete ... new spend $0.00", 6 flags by level and 3 follow-ups; clicking a flag's
  item opens its row, and clicking a photo or quote opens the evidence.
- Typing the passage size turns it filled ("Entered by the installer"), the follow-ups drop to 2, and the Changes
  list shows the old value.
- Adding a photo to an empty slot fills it with the photo served from the API.
- With the API stopped, Becker's recorded sample and "Simulate visit" work and Hoffmann shows the "not running"
  note.

Map points: `ui.flags` todo -> done; `ui.refine` partial -> done (edit + photo through the API, history kept);
`ui.types` partial -> done (edits back into contract shape, `user` evidence); `ui.live` stays partial (status polling
+ block-by-block fill; no per-stage stream); `ui.photo` stays partial (no region box).

### PR 2 — `feat/D3-api-upload` (about 1.5 h): create visits from files

Test first, in `test-api-client.mjs`:

- `visitForm({name, address, systems, photos: File[], transcript: File|null, voice: File|null})` builds FormData with
  the original files, `meta` JSON and a slug id.
- A transcript file that is not JSON is refused client-side with the API's own wording.

Code:

- `board.js` / `board.html`: keep `{file, thumb}` per photo (the thumb from `downscale`, the upload from `file`).
  Replace the textarea with "Transcript (JSON file)", or send the text only when it parses as JSON.
  On submit with the API up: `POST /api/visits`, `saveApi`, run, go to `/visits/<id>`. With the API down: today's
  local card plus "The copilot API is not running".
  Show 422 `problems` and 413 under the form. No photos in sessionStorage for API visits.
- `app.js` "Add site files" on API visits: photos -> `POST /photos` (no slot, original files); hide notes and voice
  notes there (section 6).

Done when:
- Dropping the 12 c-001 photo files and `transcript-3.json` into "New visit" gives a filled visit with
  "Complete ... $0.00".
- A pasted free-text transcript shows the API's two problems.
- A photo added via "Add site files" appears in its slot or in the flags.

Map points: `ui.upload` partial -> done (photos, transcript JSON, voice note upload to the pipeline; notes still not
analysed, labelled).

### Cut order if time runs short

1. Board polling or KPIs for API visits (the card updates when the visit page saves).
2. Photo region boxes (`evidence.region`) in the evidence dialog.
3. "Add site files" wiring (per-slot "Add photo" in PR 1 already covers "add a photo").
4. Board "New visit" upload (PR 2). The demo uses "Run the copilot" on Hoffmann and states that `POST /api/visits`
   takes the same files (spike-proven).
5. Never cut: the proxy, the result render, the flags panel, PATCH edit, original-file photo POST.

## 10. Risks

| Risk | Mitigation |
|---|---|
| Someone sets `COPILOT_API_MAX_USD` > 0 on the demo laptop | the UI never sends `maxUsd`; the API defaults to 0 |
| A rehearsal leaves edits that replay in the demo | a fresh API id per run (U13); or delete `out/visits/<id>` before recording |
| Photo re-encoding slips back in (U8) | the test checks that FormData carries the original `File`; `costSafety.message` shows it at once |
| An API restart during the demo | U3 polling; the rebuild takes about 4 s at $0 |
| The backend flag stays stale after an answer (U15) | demo the grid-fee Radio or the photo slot instead; report U15 |
| Layout fits only the example checklist (`x-001` -> "Other fields") | the demo uses example-checklist test cases |
| Time | PR 1 alone meets all four minimum requirements; PR 2 is optional |

## 11. Sources read

- `frontend/`: AGENTS.md, UPDATES.md, package.json, server.mjs, index.html, app.js (load, receive/commitEdit, issue
  actions, editor, detail, replay/live, upload), board.html, board.js, visits.js, visit-store.js, visit-data.js,
  visit-updates.js, run-adapter.js, load-run.mjs, simulate.mjs, simulation.js, fake-extract.js, upload-files.js,
  checklist-model.js, test-run-adapter.mjs, test-visits.mjs.
- `backend/src/copilot/api/{__init__,state,schemas}.py`.
- README "Run the API", `docs/research/api.md` (frontend coordination table, F1-F18), DECISIONS A5 entries (#86, #91)
  and D3.
- `docs/project_map/map.json` `ui.*`, `docs/DEMO_AND_SUBMISSION.md`, `docs/CHALLENGE.md` minimum requirements.
- `data/testcases/c-00{1,2,3}/visit.json`, `contracts/filled_checklist.schema.json` (Flag).
