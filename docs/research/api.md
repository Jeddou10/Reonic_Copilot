# A5 API: research and plan

Target: **FastAPI endpoints used by the frontend**: create a visit and upload photos, transcript, audio and
checklist; run the pipeline and get the result; patch an item and add a photo (refine).

Status: research only, nothing implemented. Spike code lived outside the repo
(`%TEMP%/api-spike/`, a throwaway prototype of the endpoints below, driven with `TestClient`). No paid calls: every
run used `max_usd=0` against the shared LLM cache.

## 1. The target

**One sentence:** an HTTP layer over code that already exists: `copilot.ingest.from_uploads` (stage 1),
`copilot.pipeline.run_visit` (stages 1-9) and `copilot.refine.refine` (stage 10), plus a per-visit state holder, so
that `frontend/` can stop simulating the backend.

- Task **A5** in `docs/TASKS.md` (todo). Map component `api` in `docs/project_map/map.json`, all four points `todo`:
  `api.module` (detect: module `backend/src/copilot/api` not a stub), `api.visit`, `api.run`, `api.patch` (no
  detect rules yet).
- Contracts: no change. The API returns `contracts/filled_checklist.schema.json` as is (the UI's `run-adapter.js`
  already consumes it) plus the `run.json` dict `run_visit` builds. Refine edits use the `Edit` shape that
  `copilot.refine` already defines.
- `backend/src/copilot/api/__init__.py` today: one docstring line.
- Dependencies are **already in** `backend/pyproject.toml`: `fastapi>=0.115`, `uvicorn[standard]>=0.30`,
  `python-multipart>=0.0.9`. Locked: fastapi 0.167.0, starlette 1.10.0, python-multipart 0.0.34, uvicorn 0.56.0,
  httpx 0.29.0 (transitive, via `openai`). `FastAPI(max_body_size=..., form_limits=...)` exists in 0.167 (checked).

**Success criteria**

| Criterion | Target | Spike result |
|---|---|---|
| Create + run + result on `c-001-hoffmann-heatpump`, cache only | 0 USD, contract-valid, identical to the CLI run | 0 USD, 65/65 cache hits, 61/61 items identical (status + value) to CLI run `20261212-142427-700980`, `contractErrors: []` |
| Latency, cached run | a few seconds | upload 12 photos (12 MB) 0.34 s; run 2.15 s; refine edit 0.05 s; add photo 0.18 s |
| Latency, paid run (for the job design) | minutes, never blocks the server | earlier CLI runs of c-001: 99.5 s (photos) and 227.9 s (transcript) |
| No money spent by accident | default `maxUsd=0`; spending needs an operator switch and a per-request amount | default 0 refuses uncached calls (spike: `BudgetExceeded` on a new photo, run still done) |
| Bad input | 422 with **every** problem at once | 422 with 3 problems + 1 warning in one response (spike) |
| Restart | a visit's result comes back without paying | rebuilt from a manifest in 1.3 s, 65/65 cache hits, 61/61 identical |
| Tests | offline, no network, no `llm` marker | design below (`mode="offline"`, injected runner) |

Constraints: tonight's deadline (23:59), Windows laptops, the shared OpenAI budget (`COPILOT_BUDGET_USD=60`, per
machine `COPILOT_MACHINE_BUDGET_USD`), the team rule "ask before paid LLM calls", frontend has its own owner.

## 2. What exists (read in full)

### Backend entry points

- **Ingest** `copilot.ingest.from_uploads(visit_id, photos=[(name, bytes)], transcript=(name, bytes)|None,
  checklist=(name, bytes)|None, voice_notes=[(name, bytes)], dest=None) -> VisitInput`. Writes everything under
  `dest` (default `out/visits/<slug>/inputs/<load time>/`) using base names only (`../../x` and `C:\x` are dropped),
  checks photos by content (Pillow + OpenCV, HEIC refused with an export hint, `MAX_PHOTOS = 200`, byte-identical
  copies dropped), gives each photo a unique safe evidence name (`SAFE_NAME` is the UI's own rule from
  `server.mjs`), normalises the transcript form (BOM, bare list, `start`/`hh:mm:ss`) into `normalised/`. **Never
  raises**: refused input is in `visit.problems()`, accepted-with-change in `visit.warnings`. Without a checklist it
  uses a transcript-only placeholder (`TRANSCRIPT_ONLY`). The visit id is slugged to `[a-z0-9-]` (the UI's
  `/visits/<id>` route regex).
- **Pipeline** `copilot.pipeline.run_visit(visit, *, mode="cascade", max_usd=None, out_root=OUT_RUNS, llm=None,
  double_check=True, inspect=True, workers=4) -> PipelineResult`. Raises `ValueError` listing all problems before any
  work. `max_usd=0` = cache only: `make_llm` lowers the machine budget to `spent + 0`, so `check_budget` refuses
  every uncached call, and `cache_only=True` is passed to transcript analysis and voice notes. A refused call
  never fails the run: the photo is degraded (`run.photos.modelFailed`), the transcript stage becomes `partial` or
  `skipped` with errors (plus a `run.warnings` line), a voice note row becomes `failed`. Saves
  `out/runs/<slug>/<time>/{filled_checklist,run,slots,fact_store,triage,inspect,transcript_analysis,grounding}.json`.
  `PipelineResult` holds `filled`, `run`, `analyses`, `slots`, `store`, `run_dir`, `inspect`, `visit`, `items`,
  `item_map`, `user_answers`, `analysed`: **refine needs all of these in memory**; only part of them is on disk.
- **Refine** `copilot.refine.refine(prev, edits=[Edit], new_photos=[Path], *, mode="cascade", llm=None,
  max_usd=0.0, out_root=None, ...) -> (PipelineResult, RefineReport)`.
  - `Edit(item_id, author, value=None, status="filled"|"not_applicable", note=None)`; `Edit.from_dict` reads
    `{"itemId", "author", "value", "status", "note"}`. Values: Radio `{"partIds": [one]}`, Checkbox
    `{"partIds": [...]}`, Freetext `{"text"}`, Image `{"slots": {partId: [files]}}` (only the named slots change,
    `[]` empties one, files must be photos of this visit, `maxAttachments` enforced). Signature and display items are
    rejected. An edit without an author is rejected.
  - A bad edit is **rejected with a reason and changes nothing** (`report.rejected = [{itemId, reason}]`); other
    edits in the same call still apply.
  - New photos: rejected when not found, not an image suffix or **same name as a visit photo** (`rejected_photos`).
    Accepted ones are triaged and inspected alone (model calls, so cache only at `max_usd=0`), then slots rerun.
    New photo names are known to the edits of the same call, so "add a photo and put it in slot X" is one call.
  - Returns a new `PipelineResult` (the previous one is not changed: the store is deep-copied), `user_answers`
    carry over, the latest edit per item wins. Saves `<time>-refine/` with `refine.json` only when `out_root` is set
    (default `None`). `report.dump()` gives `summary`, `applied`, `rejected`, `storeCorrections`, `newPhotos`,
    `rejectedPhotos`, `hiddenEdits`, `changedItems` (`from`/`to` status+value), `flagsAdded`, `flagsRemoved`.
- **Budget** (`copilot/config.py`, `llm/client.py`, `llm/cost.py`): every uncached call checks
  `spent >= min(COPILOT_BUDGET_USD, COPILOT_MACHINE_BUDGET_USD)` (plus the estimate for audio). The cost log is per
  machine (`.cache/llm/cost_log.jsonl`). Cache hits are free and logged with `usd: 0`.

### Frontend (merged #63, open #78)

- `server.mjs` (Node, port `VISITLENS_PORT` or 3000) serves the pages, `/data/checklist.json` (the example
  checklist), `/data/transcript-{1,2,3}.json`, and `/photos/<name>` **only from `data/raw/images`**. It already owns
  `POST/GET /api/updates` and `GET /api/stream` (SSE of "updates", format in `frontend/UPDATES.md`).
- `run-adapter.js` `updatesFromRun(filled, template, {merge, stage, from, photoSrc})` (the options arrive with #78)
  turns a **FilledChecklist** into page updates. No DOM code, so the browser can import it directly. Photos go to
  `photoUrl(file) = /photos/<basename>`, or to `photoSrc(file)` in #78. This is the place that has to point at API
  photo URLs for uploaded photos.
- `load-run.mjs` reads `out/runs/<visit>/<time>/filled_checklist.json` and the checklist, then posts the updates to
  `/api/updates`. This is today's "backend connection" (manual, CLI).
- `board.js` "New visit" dialog: homeowner, address, systems checkboxes, photos (**downscaled in the browser to
  960 px JPEG quality 0.78**, kept as data URLs), a **pasted transcript textarea** (free text), one voice-note file.
  `TODO(pipeline)` at the submit handler suggests `POST /api/visits/<id>/run` and a per-visit stream. Ids are
  `new-<base36 time>`.
- `app.js` (visit page): inline edits through `commitEdit(entry, patch)` with **part texts, not part ids**
  (`{value: part.text}`, or a list of texts for Checkbox, free text, `{status: 'Not applicable'}`), photo slots by
  **index** (`entry.slot`), items by `id8` (the first 8 chars of the item id). The full checklist item, with
  `item.id` and `item.parts[].id`, is in `entry.item`, so the UI can send ids.
- `visit-store.js`: all state in `sessionStorage` (`TODO(backend)`).
- **PR #78 (open, D3)** "Add site files" on a visit page: photos, `.txt` notes, typed notes and voice notes go to
  `fake-extract.js`, a labelled stand-in that writes a FilledChecklist through `updatesFromRun(..., {merge: true,
  photoSrc})`. `TODO(pipeline)`: "send the files to the pipeline instead". Photo downscaling moves to
  `upload-files.js` (same 960 px JPEG).

## 3. Failure modes (on our data), with what the API does

| # | Failure | Example (spike or code) | API behaviour |
|---|---|---|---|
| F1 | Unusable upload | `notes.jpg` holding text; a HEIC; `{"text": ...}` instead of segments | **422** `{"problems": [...all...], "warnings": [...]}` from `visit.problems()`. Spike: 3 problems in one response, plus the slug warning `'Bad Visit' -> 'bad-visit'` |
| F2 | **Browser re-encodes photos** | `board.js` / `upload-files.js` send a 960 px JPEG q0.78 canvas copy | a new sha256, so **every LLM cache key misses**: a "cached" demo visit would need paid calls, and meter digits lose resolution. Coordination: upload the original `File`, keep the downscaled copy only as a thumbnail. The API cannot repair this |
| F3 | Pasted free-text transcript | board textarea "Paste the conversation" | ingest accepts only Reonic JSON and never invents segments or speakers. The API takes `transcriptText` only when it parses as JSON. Otherwise **422** "paste the transcript JSON (Reonic format) or add a voice note" |
| F4 | No checklist uploaded | the UI never uploads one | default to `data/raw/checklist/checklist.example.en.json` (what the UI renders from `/data/checklist.json`), with a warning in the response; the upload is optional |
| F5 | Run while a run is in progress | double click on "Start processing" | **409** `a run is already in progress` (spike: 202 then 409) |
| F6 | Refine while a run is in progress, or two refines at once | edit during the 2 s run; two quick edits | per-visit lock. Run in progress: **409**. Two refines are serialised by the lock, so the second builds on the first and no edit is lost |
| F7 | Refine before any result | edit on a new visit | **409** `run the visit first` |
| F8 | Bad edit | wrong part id, Signature item, no author, Radio with 2 options, photo not in the visit | **422** `{"rejected": [{itemId, reason}]}` (spike: `option ids not in this item: ['nope']`, `Signature items are signed on the device`). Nothing changes |
| F9 | Unknown visit / item / photo | stale tab after a restart | **404** (after trying the on-disk rebuild, S3) |
| F10 | Added photo has the name of a visit photo | the second `IMG_0001.JPG` from another phone | the API renames it with `evidence_names([...existing, new])` (spike: `..._2.jpeg`), because refine would reject the name |
| F11 | **Added photo is a byte-identical copy** of a visit photo | the same file dropped twice | spike: accepted as `_2` and triaged again. Refine does not check content, so the API compares sha256 with the visit's photos: **409** `already in this visit as <name>` |
| F12 | Uncached call at `maxUsd=0` | a new photo, a new transcript, any voice note | the run is still `done` but partial. Spike: new photo `modelFailed`, note `triage model failed: BudgetExceeded ...`. New transcript: `transcript_facts` `skipped` with 2 errors, 0 talk answers. The API adds a `costSafety` block (S4) so the UI can say "partial: spending is off" |
| F13 | Too large a request | 200 phone photos at 5 MB | `FastAPI(max_body_size=...)` gives **413** before parsing (spike: 413 with a 1 kB limit). Per file: `UploadFile.size` above the cap gives **413** naming the file |
| F14 | Path traversal on photo GET | `/photos/..%5C..%5C.env` | serve only names in the visit's photo list (spike: 404). No path is built from user input |
| F15 | Server restart | `--reload`, a crash, a laptop reboot | in-memory results are lost. Rebuild from the manifest plus the edits log at $0 (S3). The spike rebuilt c-001 identically in 1.3 s |
| F16 | Pipeline crashes inside the job | an unexpected exception | job `status: "failed"`, `error: "<Type>: <message>"`, traceback in the server log. Never a hanging `running` (`try/finally`) |
| F17 | Paid runs in parallel overspend | two visits each run with `maxUsd=2` | `make_llm` caps each at `spent_at_start + max_usd`, so two parallel runs can spend about twice that. **One worker thread for all runs** keeps runs serial (a cached run is 2 s, so queueing costs nothing). The global cap stays `min(COPILOT_BUDGET_USD, machine)` |
| F18 | Voice notes or `.txt` notes added after the run (#78) | "Add site files" with audio or text | refine takes photos only. Voice notes are accepted only at create time. `.txt` notes have no pipeline input (no notes contract), so **422** "notes are not analysed yet" rather than pretending |
| F19 | Uploaded photo is not under `data/raw/images` | any upload or renamed photo | the Node server's `/photos/<name>` 404s. The API serves bytes at `GET /api/visits/{id}/photos/{name}`, and the UI's `photoSrc` points there |
| F20 | Planner puts an unusable photo in a slot | spike: a grey 640x480 picture made the item `filled`, confidence 1 | by design: the planner's choice wins. The response still carries the photo's quality (`filled.photos[]`), so the UI can warn |

## 4. Web sweep (short; generic queries only)

| Topic | Finding | Source |
|---|---|---|
| Upload limits | `FastAPI(max_body_size=...)` on the app, a router or a path operation: the whole body including files; **413** when exceeded; unlimited by default. `form_limits`: `max_files` (1000), `max_fields` (1000), `max_part_size` (1 MiB, **text fields only**); breaking a form limit gives **400**. Verified in the locked 0.167.0 (`inspect.signature`) and by the spike (413) | [FastAPI: request body limits](https://fastapi.tiangolo.com/advanced/request-body-limits/) |
| python-multipart | needed for `Form`/`File`/`UploadFile`; already a dependency (0.0.34) | [FastAPI: request files](https://fastapi.tiangolo.com/tutorial/request-files/) |
| BackgroundTasks vs. a thread pool | FastAPI's docs: BackgroundTasks suits small tasks that share the app's memory; heavy work that needs no shared memory goes to Celery and the like. Community guides agree: BackgroundTasks has no status, no persistence and no retry, so the usual pattern is 202 + a job id + a status endpoint. We need shared memory (the `PipelineResult` for refine), a status and one-at-a-time control, so **a module-level `ThreadPoolExecutor(max_workers=1)` plus a status dict** fits. No Celery or Redis tonight | [FastAPI: background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/), [202 is not a completed job](https://www.c-sharpcorner.com/article/a-202-accepted-response-is-not-a-completed-job-building-durable-background-workflows-in-fastapi), [Leapcell: long-running operations](https://leapcell.io/blog/managing-background-tasks-and-long-running-operations-in-fastapi) |
| CORS | `CORSMiddleware(allow_origins=[...])`. With credentials no wildcard is allowed. We send no cookies, so list the Node origin(s) explicitly and keep `allow_credentials=False` | [FastAPI: CORS](https://fastapi.tiangolo.com/tutorial/cors/) |
| Testing | `TestClient` needs `httpx` (present via `openai`; add it to the dev group explicitly so a future `openai` change cannot drop it). Multipart with `files=` and `data=` (HTTPX). Lifespan events run only with `with TestClient(app)` | [FastAPI: testing](https://fastapi.tiangolo.com/tutorial/testing/) |

Licences: FastAPI MIT, Starlette BSD-3-Clause, Uvicorn BSD-3-Clause, python-multipart Apache-2.0, HTTPX
BSD-3-Clause. All permissive.

## 5. Model-call gate

Rung 1, plain code. The API makes no model calls of its own. It only passes `max_usd` to code that already guards
every call. The only cost decision is **who may raise `max_usd` above 0** (S4).

## 6. Spike (throwaway prototype, `TestClient`, cache only)

Setup: the worktree's `backend` venv; settings from the shared `.env` loaded into the process environment (never
printed); `COPILOT_CACHE_DIR` = the shared cache; `COPILOT_TRACING=0`; outputs in a temp folder.

| Step | Result |
|---|---|
| `POST /api/visits` multipart: the 12 c-001 photos, transcript-3, the example checklist | 201 in 0.34 s; all 12 names kept (safe names, used as uploaded, so cache keys unchanged) |
| Bad upload (text as `.jpg`, a HEIC header, `{"text": ...}` transcript, id `Bad Visit`) | 422 with all three problems, plus the slug warning |
| `POST /run {"maxUsd": 0}` twice | 202, then **409** |
| Poll `GET /api/visits/{id}` | `done` after **2.15 s**; `llm: 65 calls, 65 cache hits, 0 USD`; `contractErrors: []` |
| `GET /result` | 61 items, 6 flags, 3 follow-ups, 47 kB JSON; **61/61 items equal** (status and value) to the CLI cached run |
| `PATCH` Radio "Is the building listed" = Yes | 200 in **0.05 s**; reran cross_check, item_answering, flag_rules, grounding, assembly; 1 store correction, 1 flag added |
| `PATCH` bad part id / Signature item | 422 with refine's reason |
| `POST /photos` (new JPEG + `item_id` + `part_id`) | 200 in **0.18 s**; triage, slots and photo_facts reran for the new photo only; the item became `filled` from the planner |
| `POST /photos` with an existing photo's bytes and name | 200 as `<name>_2.jpeg`: **F11, must be refused** |
| A new, sharp, uncached photo in a run at maxUsd 0 | run `done` in 0.45 s; `run.photos.modelFailed: ["new-sharp.jpg"]`, quality `degraded`, note says `BudgetExceeded ... Cached calls still work.` |
| A new uncached transcript at maxUsd 0 | run `done`; `transcript_facts` `skipped`, `errors: 2`; warning "Transcript analysis was incomplete"; 0 items |
| `GET /photos/<name>` / `..%5C..%5C.env` | 200 `image/jpeg` / 404 |
| `FastAPI(max_body_size=1000)` + 5 kB upload | **413** |
| Restart: `load_visit_json(manifest with absolute paths of the staged uploads)` then `run_visit(max_usd=0)` | no problems, no copies; **1.3 s**, 65/65 cache hits, 61/61 identical |

Limits of the spike: not run under uvicorn (TestClient only); no paid run; no browser call (CORS not exercised).

## 7. Design

### Options

| Option | How | Effort | Determinism / risk |
|---|---|---|---|
| **A. In-process API with one worker thread, manifest + edit log on disk (recommended)** | FastAPI in `copilot.api`, `ThreadPoolExecutor(1)`, in-memory `PipelineResult` per visit, `out/visits/<id>/visit.json` + `edits.jsonl`; after a restart a visit is rebuilt by a cache-only rerun and replay | about 3 h | rebuild is deterministic through the cache (spike: identical). Single process only (`--workers 1`) |
| B. Synchronous run in the request | `POST /run` returns the result | 1.5 h | fine for cached runs (2 s); a paid run (100-230 s) holds the request and the browser may time out; no status, no 409 |
| C. Restore `PipelineResult` from the run dir files | `FactStore.load`, `triage.json`, `slots.json`, `inspect.json` | +2 h | fragile: `PhotoAnalysis`, `SlotResult`, the item map and `user_answers` have no loaders; easy to drift from the pipeline |
| D. Celery/RQ + Redis | separate worker processes | far too much for tonight | refine needs the in-memory result anyway |

**Choice: A**, with `?wait=true` on run (B's simplicity for tests, the CLI and a cached demo).

### State model

- `copilot.api.state.Visits`: `dict[visit_id, VisitState]`, guarded by a module lock. `VisitState`:
  `visit: VisitInput`, `meta: dict` (homeowner, address, systems: passed through for the board, never sent to the
  pipeline), `status: "created" | "running" | "done" | "failed"`, `error`, `result: PipelineResult | None`,
  `lock: threading.Lock` (serialises refine), `job: Future | None`, timestamps.
- On disk, under `out/visits/<id>/` (gitignored): the uploads (`from_uploads` stage folder), **`visit.json`**
  (manifest: visitId, absolute paths of the checklist, transcript, photos **in upload order**, voice notes, plus
  `meta`), **`edits.jsonl`** (one line per accepted refine call: the edit dicts, the added photo paths, `maxUsd`).
  Run outputs stay in `out/runs/<id>/<time>[-refine]/` as today.
- **Restart**: `GET /api/visits` lists `out/visits/*/visit.json`. Touching a visit that is not in memory rebuilds it:
  `load_visit_json(manifest)`, then `run_visit(max_usd=0)`, then `refine` for each `edits.jsonl` line with
  `max_usd=0`. Status `done` if it had a result before (a `latestRun` pointer in the manifest). This costs $0 and
  about 1-2 s. Limit: an answer the cache never stored (a cut-off answer, a call refused at the time) is still
  missing after the rebuild, the same as before. Edit timestamps in `history` get the replay time (minor). Say both in
  the docs.
- **Concurrency**: one global run executor (`max_workers=1`). Runs queue (status `queued` then `running`) and are
  never parallel (protects the budget, F17). Per visit: a run while `queued`/`running` gives 409; refine takes the
  visit lock and refuses while a run is active (409). Refine runs inside the request (sync `def` endpoint, so
  FastAPI uses its thread pool): 0.05-0.2 s cached. With spending on, a refine with new photos takes about 10-20 s,
  which is acceptable.
- Single process: start uvicorn **without `--workers`** (each worker would have its own memory).

### Endpoints (minimal set; all JSON unless noted; prefix `/api`)

`VisitSummary` = `{visitId, status, error, meta, createdAt, photos: [names], hasTranscript, voiceNotes: [names],
warnings, run: RunSummary | null}`.
`RunSummary` = `{runDir, startedAt, durationS, answeredItems, checklistItems, photos (run.photos), llm (run.llm),
warnings (run.warnings), contractErrors, costSafety}`.
`costSafety` = `{maxUsd, newSpendUsd, cacheHits, calls, complete: bool, refused: {photos: run.photos.modelFailed,
transcript: transcript_facts status if not "done"/"skipped: no transcript", voiceNotes: [failed rows]},
budget: {spentUsd, limitUsd}, message}`. When something was refused, `message` reads like "Partial: 1 photo and the
transcript were not analysed because spending is off (maxUsd 0)".

| # | Method, path | Request | Response | Errors | Map point |
|---|---|---|---|---|---|
| 1 | `GET /api/health` | none | `{ok, pipelineVersion, cacheDir: bool exists, spendAllowedUsd}` | none | `api.module` |
| 2 | `POST /api/visits` | **multipart**: `visitId` (form, optional; default `visit-<time>`), `meta` (form, JSON text, optional), `photos` (files, 0..200), `transcript` (file, optional) or `transcriptText` (form, must be JSON), `checklist` (file, optional; default the example checklist), `voiceNotes` (files, optional) | **201** `VisitSummary` (`status: "created"`) | **422** `{problems, warnings}`; **409** id exists; **413** body or file too large | `api.visit` |
| 3 | `GET /api/visits` | none | `[VisitSummary]` (memory + manifests on disk) | none | `api.visit` |
| 4 | `GET /api/visits/{id}` | none | `VisitSummary` (the polling endpoint) | **404** | `api.visit`, `api.run` |
| 5 | `POST /api/visits/{id}/run` | JSON `{maxUsd?: 0, mode?: "cascade"}`; query `wait=true` to block until done | **202** `{visitId, status: "queued"}`; with `wait`: **200** `VisitSummary` | **404**; **409** already queued or running; **403** `maxUsd > 0` while the server's spend switch is 0; **422** `maxUsd` above the server cap or `< 0` | `api.run` |
| 6 | `GET /api/visits/{id}/result` | none | **200** `{filled: FilledChecklist, run: RunSummary, refine: [summaries of refine calls so far]}` | **404**; **409** no result yet (status in body) | `api.run` |
| 7 | `PATCH /api/visits/{id}/items/{itemId}` | JSON `{author, value?, status?: "filled"\|"not_applicable", note?}` (the `copilot.refine.Edit` shape; `itemId` from the path) | **200** `{filled, run: RunSummary, item: filled.items[itemId] or null, refine: report.dump()}` | **404**; **409** run in progress or no result; **422** `{rejected: [{itemId, reason}]}` | `api.patch` |
| 8 | `POST /api/visits/{id}/photos` | **multipart**: `photo` (file), optional `itemId` + `partId` (place it in that slot: the API appends it to the slot's current files), `author` (default `"Installer"`), `maxUsd` (default 0) | **200** same shape as 7, plus `file` (the evidence name, maybe renamed) | **404**; **409** run in progress, no result, or byte-identical to `<name>`; **413**; **422** not a photo (`check_bytes` reason) or a rejected edit or photo | `api.patch` |
| 9 | `GET /api/visits/{id}/photos/{name}` | none | the photo bytes (`FileResponse`, correct `Content-Type`, `X-Content-Type-Options: nosniff`) | **404** when not one of the visit's photo names | `api.patch` (UI shows uploaded photos) |
| 10 | `GET /api/visits/{id}/checklist`, `GET /api/visits/{id}/transcript` | none | the checklist JSON the visit uses; the (normalised) transcript JSON | **404** | `api.visit` (the UI needs both to render an uploaded visit; quotes are segment indices into this transcript) |

Optional demo convenience (cut first): `POST /api/visits/from-testcase {"testcase": "c-001-hoffmann-heatpump",
"visitId": "hoffmann"}` = `load_visit_json` of a test case, so the board's Hoffmann, Becker and Fischer pages can
run the real pipeline from the cache in 2 s with the photos the cache knows.

Batch edits (several edits in one refine) are possible by accepting a list in 7. Not needed by the UI today.

**Why these shapes line up with the UI:** the UI already turns a FilledChecklist into page updates with
`updatesFromRun(filled, template, {photoSrc})`. 6, 7 and 8 all return the full `filled`, so the page can re-render
with one call (reset, or `merge` with #78) and needs no new adapter. `template` comes from 10 (or
`/data/checklist.json` for the example checklist). `photoSrc(file) = ${API}/api/visits/${id}/photos/${encodeURIComponent(file)}`.

### Cost safety

1. Every run and refine triggered by the API defaults to **`maxUsd = 0`** (cache only), the same as the CLI.
2. **Operator switch** in settings (`copilot.config`, `.env`): `COPILOT_API_MAX_USD` (new, default **0**). It is the
   most one API request may allow. While it is 0, any request with `maxUsd > 0` gets **403** "spending is off on this
   server; set COPILOT_API_MAX_USD in .env (ask the team first)". So a click in the browser can never spend unless
   the person running the server opted in. This matches the team rule "ask before paid LLM calls".
3. A request above the switch gives **422** (`maxUsd 5 > allowed 3`). Reference for choosing the value: a full
   uncached c-001 cost about $0.86 for 12 photos plus $1.11 for the transcript stage (earlier CLI runs).
4. The global caps stay in force underneath: `make_llm` uses `min(machine budget, spent + maxUsd)` and every call
   checks `min(COPILOT_BUDGET_USD, COPILOT_MACHINE_BUDGET_USD)`. One run worker means parallel runs cannot add up
   (F17). The remaining small overshoot (a call's own cost, up to 4 parallel photo workers) is the wrapper's, not the
   API's.
5. Every response with a result carries `costSafety` (above), built from `run.json` only. A partial result is never
   shown as complete: refused photos are `degraded` with a note, and refused talk leaves its items out (existing
   behaviour).
6. `/api/health` shows `spendAllowedUsd`, so the UI can hide or show a "Run with model (costs money)" control.

### Other settings (in `copilot.config`, no env reads elsewhere)

`COPILOT_API_MAX_USD` (0), `COPILOT_API_CORS_ORIGINS` (default `http://localhost:3000,http://127.0.0.1:3000`; the
UI port is `VISITLENS_PORT`), `COPILOT_API_MAX_UPLOAD_MB` (request cap, proposal 300) and
`COPILOT_API_MAX_FILE_MB` (per file, proposal 25). The default checklist path is
`settings.data_raw / "checklist" / "checklist.example.en.json"`.

### Module layout (`backend/src/copilot/api/`)

- `__init__.py`: `create_app(*, out_root=None, mode=None, runner=run_visit, refiner=refine) -> FastAPI`, and
  `app = create_app()` for `uvicorn copilot.api:app`. Docstring with the endpoint table.
- `state.py`: `VisitState`, `Visits` (memory, manifest, edit log, rebuild, run executor).
- `schemas.py`: Pydantic request models (`RunIn`, `EditIn`) and `cost_safety(run) -> dict`, `run_summary(result)`.
- `routes.py` (or inside `__init__`): the endpoints.

Injection points for tests: `runner`/`refiner` (a fake records `max_usd`), `mode="offline"` (no LLM object is ever
made), `out_root=tmp_path`.

### Start (Windows)

```powershell
cd backend
uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000      # single process; no --workers
# dev: add --reload (state is rebuilt from out/visits at $0 after each reload)
cd ..\frontend; npm start                                          # http://localhost:3000, calls http://127.0.0.1:8000
```

CORS: `CORSMiddleware(allow_origins=settings.api_cors_origins, allow_methods=["GET","POST","PATCH"],
allow_headers=["Content-Type"], allow_credentials=False)`. Alternative (frontend owner's call): `server.mjs` proxies
`/api/visits*` to :8000, giving the same origin and no CORS. The path names do not collide with its `/api/updates`
and `/api/stream`.

## 8. Implementation plan

Branch `feat/A5-api` (then `feat/A5-api-refine`). Tests in `backend/tests/test_api.py`, **written first**,
`TestClient`, offline. Two kinds:
- **Synthetic** (always run): a small checklist dict and Pillow JPEGs built in `tmp_path` (the pattern of
  `test_ingest.py`); `create_app(out_root=tmp_path, mode="offline")`.
- **Real test case** (skipif when `data/raw` is missing, the `test_refine.py` pattern): c-001 uploaded as multipart,
  `mode="offline"`.

No test gets the `llm` marker; nothing makes an `LLM` object (offline), and one test asserts that `make_llm` is
never called (monkeypatch it to raise).

### PR 1: `feat/A5-api` (about 2 h): `api.module`, `api.visit`, `api.run`

Files: `copilot/api/{__init__,state,schemas}.py`, `copilot/config.py` (4 settings), `.env.example` (the same 4,
commented), `backend/pyproject.toml` (`uv add --dev httpx`), `docs/project_map/map.json` (detect rules: grep
`@app.post\("/api/visits"` etc., test count), `docs/TASKS.md` A5, `docs/STATUS.md`, `frontend` untouched.

Tests first:
1. `health` returns ok and `spendAllowedUsd == 0` by default.
2. Create with 2 photos + transcript JSON + checklist gives 201; names, warnings, `status: created`; manifest written.
3. Create with a text file named `.jpg`, a HEIC header and a bad transcript gives 422 with **all** problems.
4. Create without a checklist uses the example checklist (skipif missing) and returns a warning; `transcriptText` that is not JSON gives 422.
5. Duplicate `visitId` gives 409; file over `COPILOT_API_MAX_FILE_MB` (monkeypatched small) gives 413.
6. `run?wait=true` gives 200 `done`; `GET /result` has a contract-valid `filled` (`contractErrors == []`) and `costSafety`.
7. Run twice: the second is 409 (a fake runner blocks on an `Event`).
8. Fake runner records `max_usd == 0` by default; `maxUsd: 1` gives 403 while the switch is 0; with the switch at 2, `maxUsd: 3` gives 422 and `maxUsd: 1` is passed through.
9. Runner raising gives `status: failed` with the error; status is never stuck at `running`.
10. Unknown visit gives 404 on get, run and result; result before a run gives 409.
11. Restart: a new `create_app` on the same `out_root` lists the visit and rebuilds the result (offline).
12. `GET /photos/{name}` returns 200 for a visit photo; 404 for an unknown name and an encoded `..\`.

Done when: `uv run pytest tests/test_api.py` passes offline; `uv run ruff check .` is clean; **end-to-end, cache
only**: `uv run uvicorn copilot.api:app`, then with `curl` (or a short `httpx` script) upload the 12 c-001 photos,
transcript-3 and the example checklist, run `maxUsd 0`, `wait=true`. Expected: `llm.newSpendUsd == 0`,
`cacheHits == calls`, `costSafety.complete == true`, and items equal to `python -m copilot.pipeline
../data/testcases/c-001-hoffmann-heatpump/visit.json --max-usd 0` (61/61 in the spike); `python
scripts/build_project_map.py --check` reports 0 errors.

### PR 2: `feat/A5-api-refine` (about 1 h): `api.patch`

Files: `copilot/api/*` (PATCH item, POST photos, checklist and transcript GETs), the edit log and its replay,
`map.json`.

Tests first:
1. PATCH a Radio item with a valid part id gives 200; `item.status == "filled"`, evidence `user`; `refine.summary.storeCorrections` reported.
2. PATCH with a bad part id, a Signature item, or no author gives 422 with the reason; a following GET shows nothing changed.
3. PATCH during a run gives 409 (blocking fake runner); PATCH before any result gives 409.
4. POST photo with `itemId` + `partId` gives 200; the slot holds the new file plus the earlier ones; `GET /photos/<new name>` gives 200.
5. POST a photo with a visit photo's name but different bytes: renamed `_2`, 200. With the same bytes: 409.
6. POST a non-image gives 422 with the `check_bytes` reason.
7. Restart after 2 edits and 1 photo: the rebuilt result has the same items as before the restart.
8. Default `maxUsd` for refine is 0 (the fake refiner records it).

Done when: tests pass offline. **End-to-end on c-001, cache only**: PATCH "Is the building listed" = Yes gives 200
in under 1 s with `flagsAdded` non-empty (the spike had 1); POST a c-001 photo already in the cache under a new
name with `itemId/partId` gives 200, `newSpendUsd == 0`.

### Measurement

No new eval metric; the API must not change answers. Check: the c-001 result via the API equals the CLI result
(item status and value, flags, follow-ups) in cache-only mode, the same as the spike. Optionally the same for
`c-002` and `c-003`.

### Frontend coordination (the frontend owner decides; the API does not edit `frontend/`)

| UI place | Today | With the API |
|---|---|---|
| `board.js` submit, `TODO(pipeline)` | adds a sessionStorage card | `POST /api/visits` (FormData: `visitId`, `meta` JSON, **original `File` objects** for photos and the voice note, `transcriptText` only if it is JSON), then `POST /api/visits/{id}/run` (maxUsd 0), then poll `GET /api/visits/{id}` every 1 s until `done`/`failed`, then `GET /result` and `updatesFromRun` |
| `board.js` / `upload-files.js` downscale | sends 960 px q0.78 JPEG data URLs | keep them for thumbnails only; **upload the original file** (F2: re-encoding breaks every cache hit) |
| Board transcript textarea | free text | label it "transcript JSON", or add a file input; free text gives 422 (F3) |
| `app.js` `commitEdit` | local update with part **texts**, `id8`, slot index | after the local update `PATCH /api/visits/{id}/items/{item.id}` with `partIds` from `item.parts` (`parts.find(p => p.text === text).id`), Image: `{slots: {[item.parts[slot].id]: files}}`, `status: "not_applicable"` for "Not needed"; on 422 undo and show `reason`; on 200 re-render from `filled` |
| `app.js` `pickPhoto` / #78 "Add site files" | `fake-extract.js` | photos: `POST /api/visits/{id}/photos` (with `itemId/partId` when picked for a slot); `.txt` notes and late voice notes: not supported by the backend yet (F18); keep them labelled "simulated" or hide them |
| `run-adapter.js` `photoUrl`/`photoSrc` | `/photos/<name>` (data/raw/images only) | `photoSrc = name => ${API}/api/visits/${id}/photos/${encodeURIComponent(name)}` |
| Visit page transcript and checklist | `/data/transcript-N.json`, `/data/checklist.json` | for API visits: `GET /api/visits/{id}/transcript` and `/checklist` |
| `visit-store.js` `TODO(backend)` | sessionStorage | `GET /api/visits` for the board list (+ `meta`) |
| Demo visits Becker, Fischer, Hoffmann | recorded or waiting | optional `POST /api/visits/from-testcase` (c-002, c-003, c-001) for a $0 real run |
| API base URL | none | one constant, e.g. `window.VISITLENS_API ?? 'http://127.0.0.1:8000'`, or the proxy in `server.mjs` |

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| UI keeps re-encoding photos, so the demo pays or degrades | coordination note above; `costSafety.message` makes it visible at once (photos in `modelFailed`) |
| Somebody turns the switch on and clicks around | default 0; 403; the cap per request; one worker; global budget underneath |
| `--workers N` or two servers share `out/visits` | document "single process"; a manifest write is atomic (write a temp file, then rename) |
| Rebuild differs after a restart | only possible for answers the cache never stored; say so in the API docstring; the run dir of the original run is still on disk |
| Large uploads in memory (`await f.read()`) | request cap 300 MB, file cap 25 MB, `MAX_PHOTOS = 200` |
| Time | PR 1 alone already gives create, run, result and photos; PR 2 is small because `refine` does the work |

**Time estimate:** PR 1 about 2 h, PR 2 about 1 h, UI wiring (frontend owner) about 1-2 h.
**Cut first:** `from-testcase`, the restart rebuild (then: "after a restart, run again", at $0 anyway),
`transcriptText`, the checklist/transcript GETs (only if the UI renders uploaded visits with the example checklist
and no transcript quotes).

### Open questions for the team

1. Who may set `COPILOT_API_MAX_USD > 0` on the demo laptop, and to what? (Proposal: 0 for the demo; the demo uses
   cached test cases.)
2. CORS (two ports) or a proxy in `server.mjs` (one origin)? Frontend owner.
3. Does the board create visits for the three demo homeowners from test cases (`from-testcase`), or only from
   uploads?
4. `MAX_FILE_MB` 25 and `MAX_UPLOAD_MB` 300: OK?

## 9. Proposed entries (not written)

**docs/DECISIONS.md (proposal):**
> 2026-12-12 — A5 API. **Decided:** FastAPI in `copilot.api`, single process, one run worker thread
> (`ThreadPoolExecutor(1)`); results live in memory per visit, and inputs and accepted edits are kept in
> `out/visits/<id>/visit.json` + `edits.jsonl`, so after a restart a visit is rebuilt by a cache-only rerun and replay
> ($0; spike: 1.3 s, identical on c-001). Runs and refines default to `maxUsd 0`; spending needs `COPILOT_API_MAX_USD > 0`
> in `.env` (default 0 → 403) and a per-request `maxUsd` ≤ that; every result carries `costSafety` listing refused
> calls. Ingest problems → 422 with all problems; refine rejections → 422 with reasons; run in progress → 409.
> **Why:** refine needs the in-memory `PipelineResult`; BackgroundTasks has no status or one-at-a-time control;
> restoring a `PipelineResult` from run-dir files needs loaders that do not exist. **Rejected:** synchronous runs only
> (a paid run takes 100-230 s), Celery/Redis, restore from run files. Research: `docs/research/api.md`.

**docs/TASKS.md A5 (proposal):** "research done (`docs/research/api.md`); PR 1 `feat/A5-api` (create, list, run with
status, result, photo bytes, health; cost switch), PR 2 `feat/A5-api-refine` (patch item, add photo, edit log);
frontend wiring is D1/D3 (coordination table in the report)".

## Sources

- FastAPI, request body limits: https://fastapi.tiangolo.com/advanced/request-body-limits/
- FastAPI, request files: https://fastapi.tiangolo.com/tutorial/request-files/
- FastAPI, background tasks: https://fastapi.tiangolo.com/tutorial/background-tasks/
- FastAPI, CORS: https://fastapi.tiangolo.com/tutorial/cors/
- FastAPI, testing: https://fastapi.tiangolo.com/tutorial/testing/
- "A 202 Accepted response is not a completed job" (job + status pattern): https://www.c-sharpcorner.com/article/a-202-accepted-response-is-not-a-completed-job-building-durable-background-workflows-in-fastapi
- Leapcell, background tasks and long-running operations in FastAPI: https://leapcell.io/blog/managing-background-tasks-and-long-running-operations-in-fastapi
- Repo: `backend/src/copilot/{pipeline.py, refine/__init__.py, ingest/*.py, llm/client.py, llm/cost.py, config.py}`,
  `frontend/{server.mjs, run-adapter.js, load-run.mjs, board.js, app.js, visit-store.js, visits.js}`, PR #78 diff,
  `docs/research/ingest.md` (entry points), `docs/DECISIONS.md`, `docs/STATUS.md`.
