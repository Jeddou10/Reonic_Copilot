# Research: stage 1, Ingest (load a visit, create the Fact Store)

Skill: `seek-for-best`. Date: Sat 12 Dec 2026. Author: research agent. Worktree at `origin/main` `d7ec846`.
Status: **research and plan only, nothing implemented.** Spikes ran offline at $0 (no model calls, no `llm` tests).

## 1. Target

**One sentence:** take what a consultant brings back from a visit (any number of photos with random names, possibly
from several folders or an upload; a meeting transcript JSON in Reonic format; optional voice-note audio with or
without a speech-to-text sidecar; the checklist JSON) and turn it into a validated `VisitInput`, then build the
visit's `FactStore` with the required topics from the item-topic map built for *this* checklist.

- Pipeline place: stage 1 in `docs/ARCHITECTURE.md` ("Accept any number of photos, a transcript JSON in Reonic format,
  optional audio"). Output feeds stage 5 (transcript facts), stage 2 (triage) and everything that uses the photo
  **file name as the evidence id**.
- Task: no own task row; the code lives in A3 (`pipeline.py`). The API intake is A5 (todo), the UI is D1 (#63).
- Project map (`docs/project_map/map.json`, component `ingest`): `ingest.module` (todo, detect = more than 15 code
  lines in `backend/src/copilot/ingest`), `ingest.visitinput` (todo), `ingest.anyphotos` (todo), `ingest.store`
  (todo), `ingest.visitjson` (done), `ingest.audio` (done).
- Contracts touched: none. `run.json.warnings` already exists and is a free list of strings.

**Success criteria**

| Criterion | Target |
|---|---|
| Crash on user input (traceback instead of a message) | 0 for every case in section 3 |
| Silently dropped or silently wrong input | 0: every skipped, renamed, merged or refused file is named with a reason in `VisitInput.problems()` (refused) or `VisitInput.warnings` -> `run.json.warnings` (accepted) |
| Evidence names of the 10 test cases and the 48 raw photos | unchanged (spike: all 35 + 48 names are already safe, so nothing is renamed) |
| LLM cache hits | unchanged: photo bytes are never re-encoded (cache key = sha256 of the original file, `llm/images.py`) |
| Eval numbers (`run_eval.py`, cache-only, $0) | identical before and after |
| Cost | $0: ingest is plain code |
| Speed | measured: about 19 ms per photo for hash + full decode with Pillow and OpenCV (48 photos in 0.9 s) |

Constraints: hackathon deadline tonight 23:59, PR #75 (C4) edits `pipeline.py`, Windows paths (OneDrive, umlauts,
spaces, case-insensitive file system), trust rules (a refused input says why; nothing is invented).

## 2. What exists today (read and run, not assumed)

- `backend/src/copilot/ingest/__init__.py`: a docstring only (and its text is outdated: it says
  `ItemTopicMap.load()`, but since the any-checklist decision the map is built at runtime with
  `build_item_topic_map(flatten_checklist(checklist))`).
- `backend/src/copilot/pipeline.py`:
  - `PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}`.
  - `VisitInput` dataclass (`visit_id, checklist: dict, photos: list[Path], transcript: Path|None,
    voice_notes: dict[audio Path, sidecar Path], raw_voice_notes: list[Path], voice_languages`), with
    `from_visit_json` (paths relative to `REPO_ROOT`), `from_paths` (files or folders; folder = non-recursive, suffix
    filter), and `problems()` (missing files, duplicate photo names, duplicate voice-note names).
  - `run_visit` raises `ValueError("visit input is not usable: ...")` when `problems()` is not empty, then the inner
    `ingest()` flattens the checklist, builds the item-topic map, `VisitContext.from_files(...)`,
    `_ingest_recordings(...)` (raw audio -> transcription when a model is allowed) and
    `FactStore(ctx, required_topics=item_map.required_topics(items))`.
- `copilot/fusion/context.py`: `VisitContext.from_files` reads the transcript with `json.loads(...utf-8)` and builds
  `Segment(index, time=float(s.get("timeSeconds", 0.0)), speaker=str(s.get("speaker","")), text=s["text"])`;
  photo names are `Path(p).name`; voice-note sidecars use the same segment shape; duplicate voice-note names raise.
- How images are opened: `photos/quality.py` uses `cv2.imdecode(np.fromfile(...), IMREAD_COLOR)` (works with non-ASCII
  Windows paths) and **raises** `ValueError("cannot decode image")`; `llm/images.py`, `photos/inspect.py`,
  `photos/panels.py` use `Image.open` + `ImageOps.exif_transpose(...).convert("RGB")`. `triage.analyse` calls
  `compute_metrics` **outside** its try block, so one undecodable photo fails the whole visit (its docstring says the
  opposite: "One failing photo never fails the visit").
- **The file name is the evidence id everywhere:** `VisitContext.photos` (`has_photo`), `triage.analyse`
  (`file=path.name`), `run_visit` (`{p.name: p for p in visit.photos}` for slots and the inspector),
  `refine` (`known = {p.name ...}`, new photos rejected by `PHOTO_SUFFIXES`), `eval/run_eval.py`
  (`{p.name for p in vin.photos}`), and the UI (#63 `frontend/server.mjs` serves `/photos/<name>` only when the name
  matches `^[A-Za-z0-9][A-Za-z0-9 ._()-]*\.(jpe?g|png|webp)$` and only from `data/raw/images`).
- Users of `VisitInput`: `copilot/refine/__init__.py` (`from copilot.pipeline import VisitInput`,
  `dataclasses.replace(prev.visit, photos=...)`), `eval/run_eval.py`, tests `test_pipeline.py`,
  `test_recording_pipeline.py`, `test_refine.py`, `test_stage_order.py`, `test_transcript_analyst.py`. All construct
  it with keyword arguments or use the two classmethods, so new fields with defaults are backward compatible.
- PR #75 (C4, open) touches `pipeline.py` at the imports, **lines 55-60 (removes `NOT_IMPLEMENTED`, directly above
  the `VisitInput` class)**, `PipelineResult`, `answer_and_check` and the tail of `run_visit`. It does not touch the
  `VisitInput` body or the inner `ingest()`. Moving the class out will touch lines adjacent to its hunk, so the ingest
  PR should be rebased after #75 merges (a trivial conflict at most).

**Real data** (shared `data/raw`, read only): 48 files, all `Gemini_Generated_Image_<random>.jpeg`, all baseline
JPEG RGB, 1408x768 (44), 768x1376 (3), 1376x768 (1), **no EXIF at all**. Transcripts 1-3:
`{"meetingName", "segments": [{"timeSeconds", "speaker", "text"}]}` with 324/334/292 segments. Checklist example:
`{"type": "h360Offer", "blocks": [...]}`, 76 items, 86 parts, no duplicate ids; the x-001 checklist: 27 items, 28
parts, no duplicate ids. Test cases: 10 `visit.json` manifests (plus `_template`), 5 to 12 photos each, all
`voiceNotes: []`, paths relative to the repo; all 35 photo names used are unique and already "safe".

## 3. Failure modes on our inputs (today's behaviour verified by running it offline)

Spike: `ingest-spike/spike_today.py` (scratch, not in the repo) built fixtures and ran today's `VisitInput` loaders,
`problems()`, `triage.analyse` and `run_visit(mode="offline", out_root=None)`. "Refuse" means: the loader returns
the input with a problem, `run_visit` raises one `ValueError` listing **all** problems before any work (API: 422 with
the list). "Accept" means: the input is used, and every change is a line in `VisitInput.warnings`, copied into
`run.json.warnings`.

### Photos

| # | Case (concrete example) | Today (verified) | Should |
|---|---|---|---|
| P1 | Same file name from two folders: `dayA/IMG_0001.jpeg`, `dayB/IMG_0001.jpeg` (two phones or two days; iPhone names restart) | refused: `two photos share the file name IMG_0001.jpeg` | **accept and rename** the later one to a unique evidence name `IMG_0001_2.jpeg` (copied byte for byte into the visit's input folder); warning `dayB/IMG_0001.jpeg is shown as IMG_0001_2.jpeg (name already used)` |
| P2 | The same file listed twice (`--photos a.jpg a.jpg`, or a folder and a file inside it) | refused with the same duplicate-name message | **accept once** (same resolved path), warning |
| P3 | Byte-identical copy under two names (`a.jpeg`, `b.jpeg`) | accepted twice: both get triaged and can fill two slots of the same item | **keep the first, drop the copy** (same sha256), warning `b.jpeg is an exact copy of a.jpeg; used once` |
| P4 | Case-only collision: `img_7.jpg` and `IMG_7.JPG` from two folders | accepted, no problem (names differ) | accept, but the second gets `IMG_7_2.JPG` (names are compared case-folded: Windows file systems and the staging folder are case-insensitive) |
| P5 | Upper-case or odd JPEG suffix: `IMG_0002.JPG`, `photo.jpe`, `photo.jfif` | `.JPG` kept; `.jpe`/`.jfif` **silently skipped** in a folder | decide by **content**, not suffix: all three are JPEG -> accept; `.JPG` keeps its name, `.jpe`/`.jfif` become `photo.jpg` (UI regex only serves jpg/jpeg/png/webp) |
| P6 | A JPEG named `.heic` (iOS Safari transcodes HEIC to JPEG on upload but can keep the name, see sources) | folder: silently skipped; explicit file: accepted, decodes fine | accept as JPEG by content, name `x.jpg`, warning |
| P7 | Real HEIC/HEIF (iPhone default "High Efficiency") | folder: **silently skipped**; explicit file: accepted by `problems()`, then `run_visit` **crashes** in triage `ValueError: cannot decode image ... fake.heic` (quality.py:46) | **refuse** with `IMG_1234.HEIC is a HEIC photo; export it as JPEG (iPhone: Settings > Camera > Formats > Most Compatible)`. Converting is a stretch option (section 4, license flag) |
| P8 | Non-image files in a folder: `notes.txt`, `.DS_Store`, `Thumbs.db`, `desktop.ini` | silently skipped by suffix (fine, but not reported) | skip system/hidden files quietly (listed in the report, not as warnings); other non-images: warning `notes.txt skipped: not a photo` |
| P9 | macOS AppleDouble `._IMG_0002.JPG` (copied from a Mac/USB stick) | passes the suffix filter -> `run_visit` **crashes** `ValueError: cannot decode image ... ._IMG_0002.JPG` | hidden file (leading dot) -> skipped quietly |
| P10 | Empty file `empty.jpg`, truncated download `truncated.jpg` | `problems()` says nothing -> **crash**: OpenCV assertion `!buf.empty()` / `cannot decode image` | refuse that photo: `empty.jpg is empty` / `truncated.jpg is not a readable image (file is cut off)`. Folder load: skip with a warning; explicit file or upload: refuse (the user named it) |
| P11 | Other formats: `photo.gif`, `photo.tif` | silently skipped in a folder | warning `photo.tif skipped: TIFF is not supported, use JPEG/PNG/WebP` |
| P12 | PNG with alpha, grayscale JPEG, CMYK JPEG, WebP | all decode, triage runs (verified) | accept unchanged |
| P13 | EXIF orientation 6 (portrait phone photo) | consistent: OpenCV 5.1 `imdecode(IMREAD_COLOR)` returns the rotated image (h=1408, w=768) and Pillow `exif_transpose` gives the same size; triage metrics say w=768 h=1408 | nothing to do at ingest. **Never re-encode** to "fix" it: that changes the sha256 and every LLM cache key. Our data has no EXIF at all |
| P14 | Non-ASCII or spaced names: `Küche Foto 1.jpeg`, `Zähler.jpeg` (NFD from a Mac) | accepted, triage works (`np.fromfile`), but the UI (#63) will not serve them (regex is ASCII), and NFD vs NFC names can mismatch between UI and backend | accept, ASCII-fold to a safe evidence name `Kuche Foto 1.jpeg`, `Zahler.jpeg`, warning with the original name |
| P15 | Photos in a subfolder (`export/day 2/IMG_1.jpg`) | **silently ignored** (non-recursive) | recurse (skip hidden folders); this is exactly where P1 collisions come from |
| P16 | Zero photos (transcript-only visit) | runs, no warning | accept, warning `no photos: every photo item will be missing` |
| P17 | Nothing at all (no photos, no transcript, no voice note) | runs, produces an empty result | refuse: `nothing to analyse` |
| P18 | Huge counts (a camera-roll dump of 2,000 photos) | no limit; offline ingest is fast (48 photos 0.6 s), but model triage costs about two cheap calls per photo | refuse above `MAX_PHOTOS` (proposal 200, a team decision) with `select the visit's photos`; the budget guard still protects money below it |
| P19 | `visit.json` lists a folder as a photo | `photo not found: .../dayA` (misleading: it exists) | expand the folder like `from_paths`, or say `is a folder` |
| P20 | Upload file names with paths: `../../x.jpg`, `C:\x.jpg`, empty name (A5, not built) | n/a | basename only, then the same safe-name rule; empty -> `photo_<n>.jpg`; the file is written only inside the visit's input folder |

### Transcript

| # | Case | Today (verified) | Should |
|---|---|---|---|
| T1 | UTF-8 with BOM (Windows tools, PowerShell `Out-File`) | **crash** `JSONDecodeError: Unexpected UTF-8 BOM` | accept (`utf-8-sig`), no warning needed |
| T2 | Malformed JSON | **crash** `JSONDecodeError` deep in `run_visit` | refuse: `transcript-1.json is not valid JSON (line 1, column 29)` |
| T3 | Not UTF-8 (cp1252 export with `ä`) | **crash** `UnicodeDecodeError` | refuse: `... is not UTF-8; save it as UTF-8`. Do not guess the encoding: quotes are verified verbatim later |
| T4 | Bare list of segments `[{...}, ...]` | **crash** `AttributeError: 'list' object has no attribute 'get'` | accept and wrap as `{"segments": [...]}` (no content changes), warning |
| T5 | Segment without `text` | **crash** `KeyError: 'text'` | refuse: `segment 0 has no text` |
| T6 | `text: null` | accepted, a `Segment` with `text=None` enters the Fact Store (later quote checks may break; not run) | refuse: `segment 0 has no text` |
| T7 | Whisper/OpenAI `verbose_json` shape (`start`, `end`, no `speaker`) | accepted, **every time silently 0.0**, speaker `""` | accept: `start` -> `timeSeconds`; speaker stays empty; warning `no speaker labels` |
| T8 | `timeSeconds: "00:01:05"` | **crash** `ValueError: could not convert string to float` | accept `hh:mm:ss`/`mm:ss` -> seconds; anything else -> refuse with the segment index |
| T9 | `{"text": "..."}` only, no segments | accepted, **0 segments, silently** | refuse: `no "segments" list; use the Reonic transcript format or pass the audio as a voice note` |
| T10 | The wrong file as transcript (the checklist) | accepted, 0 segments, silently | refuse (same message as T9) |
| T11 | `segments: []` | accepted, no warning | accept, warning `transcript has no segments` |
| T12 | Transcript path does not exist | refused by `problems()` | keep |

### Checklist

| # | Case | Today (verified) | Should |
|---|---|---|---|
| C1 | `visit.json` without a `checklist` key | **crash** `KeyError: 'checklist'` in `from_visit_json` | refuse: `visit.json names no checklist` |
| C2 | Checklist file missing | **crash** `FileNotFoundError` inside `from_paths`/`from_visit_json` (eager read, before `problems()`) | refuse: `checklist not found: ...` |
| C3 | Checklist is `[]` or not an object | **crash** `AttributeError` in `flatten_checklist` | refuse: `checklist is not a Reonic checklist (no "blocks")` |
| C4 | Item without `id` | **crash** `KeyError: 'id'` in `flatten_checklist` | refuse with the block/segment/item path |
| C5 | No `blocks`, or a transcript passed as checklist | accepted, **0 items, silently**; the run "succeeds" with nothing answered | refuse unless this is an explicit transcript-only run (no checklist given: today's `{"type": "transcript-only", "blocks": []}` placeholder stays) |
| C6 | Duplicate item or part ids | not checked (would silently merge answers downstream) | refuse with the duplicated id. Our two checklists have none (spike) |
| C7 | No checklist on the CLI with photos | defaults to `data/raw/.../checklist.example.en.json` | keep (CLI convenience), but say so in the warnings |

### Voice notes and visit id

| # | Case | Today (verified) | Should |
|---|---|---|---|
| V1 | `visit.json` voice note with `audio` but no `transcript` sidecar | **silently dropped** (`({}, [], [])`) | accept as a raw recording (`raw_voice_notes`): transcribed when a model is allowed, otherwise `run.json.voiceNotes[].status = skipped` with the reason (that path exists) |
| V2 | `voiceNotes: ["memo.m4a"]` (strings) | silently dropped | same as V1 |
| V3 | Audio with an unsupported suffix (`.aac`, `.amr`) | only fails at transcription | refuse: list `AUDIO_SUFFIXES` from `llm/audio.py` |
| V4 | Sidecar JSON malformed or without `text` | would crash in `VisitContext.add_voice_note` (same code as T2/T5) | same validator as the transcript, refuse with the file name |
| V5 | Two voice notes with the same name | refused (`problems()`), and `add_voice_note` raises | keep refusing (renaming audio is possible but not needed tonight) |
| I1 | `visit_id = "../evil"` | run folder escapes `out/runs`: `out/runs/../evil/<time>` (verified) | slug the id to `[a-z0-9-]` (the UI's `/visits/[a-z0-9-]+`), warning when changed |
| I2 | `visit_id = "a:b?"` | the whole pipeline runs, then **crash at save** `FileNotFoundError: [WinError 3] ... 'a:'` (after any model spend) | same slug, checked before any work |

**Cost of an error:** a crash after triage wastes the budget of that run; a silent drop (P5-P8, P15, T9, C5, V1) is
worse, because the run looks complete and the planner sees `missing` for evidence the consultant did provide.

## 4. Search (short sweep; the target is plain code)

| Candidate | What it does | License | Maintained | Windows/CPU | Verdict |
|---|---|---|---|---|---|
| Pillow (`Image.open` + `load()`, `im.format`) | content sniffing and full decode; already a dependency | MIT-CMU (HPND) | yes (13.0 installed) | yes | **use**: decides "is this a photo" by content, catches empty and truncated files (spike) |
| OpenCV `imdecode` | the triage decoder; applies EXIF orientation with `IMREAD_COLOR` | Apache-2.0 | yes (5.1 installed) | yes | **use** as the second decode check, so whatever ingest accepts triage can read |
| pillow-heif 1.9.0 (24 Nov 2026) | HEIC/HEIF opener for Pillow, `register_heif_opener()` | BSD-3-Clause itself; **wheels bundle libheif and libde265 (LGPLv3) and x265 (GPLv2)** per `LICENSES_bundled.txt` | yes; Windows wheels for cp311-cp315 | yes | **not tonight**: refuse HEIC with a clear message instead. Stretch: optional import that converts HEIC to a JPEG in the visit folder (flag the GPLv2 x265 in the README if added) |
| Browser-side HEIC handling | iOS Safari transcodes HEIC to JPEG when the picker's `accept` does not list HEIC (WebKit bugs 267277, 239001) and may keep a `.heic` name on JPEG bytes | n/a | n/a | n/a | the UI upload (#63/A5) should use `accept="image/jpeg,image/png,image/webp"`; the backend still sniffs content |
| `werkzeug.utils.secure_filename` | ASCII-safe file names for uploads | BSD-3 | yes | yes | not needed: 10 lines of our own (basename, NFKD ASCII fold, `[A-Za-z0-9 ._()-]`) match the UI's regex exactly and add no dependency |

No accuracy benchmarks apply: every rule is deterministic and checked by unit tests on fixtures from section 3.

## 5. Model-call gate

Rung 1, plain code, is enough for every part of ingest. **No model call.** (Voice-note transcription stays where it
is, in `_ingest_recordings` through `copilot.llm`, cache-only by default.)

## 6. Spike results (offline, $0)

- `spike_today.py`: the "Today" columns of section 3 (every line there was produced by running the code).
- `spike_design.py`: the proposed rules on our data:
  - all 48 raw photo names and all 35 test-case photo names already match the UI's safe-name regex, and the safe-name
    rule leaves every one unchanged -> **no evidence id of any test case changes**;
  - all 48 raw photos sniff as JPEG and decode with Pillow and OpenCV;
  - messy folder: accepted `IMG_0002.JPG`, `alpha.png`, `cmyk.jpg`, `gray.jpg`, `photo.webp`, `rotated.jpeg`
    unchanged; `photo.jpe`/`photo.jfif`/`jpeg_named.heic` -> `photo.jpg`/`photo.jpg`/`jpeg_named.jpg` (the two
    `photo.jpg` then need the collision rule: `photo_2.jpg`); `Küche Foto 1.jpeg` -> `Kuche Foto 1.jpeg`,
    NFD `Zähler.jpeg` -> `Zahler.jpeg`; refused `._IMG_0002.JPG`, `.DS_Store`, `Thumbs.db`, `notes.txt`,
    `empty.jpg`, `truncated.jpg` ("Truncated File Read"), `fake.heic`, `photo.gif`, `photo.tif`;
  - collision rule caveat found: a naive one-pass suffixing turns `[IMG_0001, IMG_0001, img_0001, IMG_0001_2]` into
    `IMG_0001_2_2` for the last one. Use **two passes**: first reserve every name that needs no change, then suffix
    the rest;
  - timing: sha256 + Pillow full decode + OpenCV decode = 0.9 s for 48 photos (about 19 ms each).

## 7. Design

| Option | Rung | Evidence | Cost/visit | Effort | Determinism | Risks |
|---|---|---|---|---|---|---|
| A. Keep refusing collisions, only turn crashes into problems | code | section 3 | $0 | 45 min | full | two phones or two days of `IMG_0001.JPG` cannot be loaded at all: fails "any number of photos with random names" |
| **B. Validate everything, give every photo a unique safe evidence name, copy only renamed photos byte for byte into the visit's input folder** | code | spikes | $0 | 2.5 h (two PRs) | full, order-stable | a renamed photo's evidence name differs from its original name (shown in warnings and kept in `photo_sources`) |
| C. Keep original paths, add an evidence-name map to `VisitInput` and thread it through triage, slots, inspector, refine, eval | code | n/a | $0 | 4 h+ | full | touches 6 modules and #75's files; high merge risk tonight |

**Pick B.** Every stage keeps using `p.name` as the evidence id; B only guarantees that `p.name` is unique, safe and
the real basename of a readable file. Names that are already fine are never changed, so the test cases, the eval
key, the LLM cache (sha256 of the bytes) and the UI keep working.

### Module layout `backend/src/copilot/ingest/`

```text
ingest/
  __init__.py     docstring (fixed) + re-exports: VisitInput, PHOTO_SUFFIXES, load_visit_json, load_paths,
                  load_folder, from_uploads, create_store, Ingested
  model.py        VisitInput (moved verbatim from pipeline.py) + 3 defaulted fields; problems()
  photos.py       check_photo(path) -> (format | None, problem); evidence_names(names) -> list[str];
                  collect_photos(sources, stage_dir) -> PhotoIntake(photos, sources, warnings, problems)
  transcript.py   load_transcript(path) -> (data dict in Reonic shape | None, warnings, problems)
                  (also used for voice-note sidecars)
  checklist.py    load_checklist(path) -> (dict | None, problems)
  load.py         load_visit_json(path), load_paths(visit_id, checklist, photos, transcript, voice_notes),
                  load_folder(folder, visit_id=None, checklist=None), from_uploads(...)
  store.py        create_store(visit) -> Ingested(items, item_map, map_report, store)
```

### `VisitInput` (fields; existing ones unchanged)

```python
@dataclass
class VisitInput:
    visit_id: str
    checklist: dict
    photos: list[Path]                        # unique, safe basenames = evidence ids
    transcript: Path | None = None            # a file in Reonic shape (a normalised copy when T1/T4/T7/T8 changed it)
    voice_notes: dict[Path, Path] = ...       # audio -> STT sidecar
    raw_voice_notes: list[Path] = ...
    voice_languages: tuple[str, ...] = ()
    # new, all defaulted (refine's dataclasses.replace and every test keep working):
    photo_sources: dict[str, str] = ...       # evidence name -> original path or upload name, only when they differ
    warnings: list[str] = ...                 # accepted with a change: shown in run.json.warnings
    load_problems: list[str] = ...            # refused while loading; problems() returns these + today's checks

    @classmethod
    def from_visit_json(cls, path) -> VisitInput: return load_visit_json(path)   # same behaviour, no exceptions
    @classmethod
    def from_paths(cls, visit_id, checklist, photos, transcript=None) -> VisitInput: return load_paths(...)
```

Rules: loaders **never raise** for bad user input; they collect `load_problems`. A `VisitInput` built directly with
keyword arguments (tests, refine) is not normalised, and `problems()` still refuses duplicate names there
(`test_bad_input_is_refused_before_any_work` keeps passing).

### Photo identity when names collide

`collect_photos` (ordered, deterministic):
1. Expand sources in the given order; folders recursively, entries sorted by relative path (case-folded); skip
   hidden files and folders (leading `.`) and `Thumbs.db`/`desktop.ini` quietly.
2. Drop repeats of the same resolved path (P2), then byte-identical files by sha256 (P3), with a warning.
3. `check_photo`: Pillow open + `load()` (format must be JPEG, MPO (iPhone JPEG), PNG or WEBP) and OpenCV `imdecode`
   not `None`. HEIC/HEIF detected by the `ftyp` brand gets the specific export message (P7). Folder entries that fail
   -> warning and skipped; explicitly named files and uploads that fail -> problem.
4. `evidence_names`: pass 1 keeps every name that already matches `^[A-Za-z0-9][A-Za-z0-9 ._()-]*\.(jpe?g|png|webp)$`
   with a suffix that fits the content and is not taken (compared case-folded, NFC); pass 2 makes the rest safe
   (NFKD ASCII fold, other characters -> `_`, suffix from the content) and unique with `_2`, `_3`, ... .
5. A photo whose evidence name equals its basename is used **in place** (no copy: `data/raw` and test cases are not
   duplicated). A renamed photo is copied byte for byte (`shutil.copyfile`, never re-encoded) to
   `out/visits/<visit_id>/inputs/<load time>/photos/<evidence name> (one folder per load, see DECISIONS)`; `photo_sources[name] = original`.
6. More than `MAX_PHOTOS` (proposal 200) -> problem.

Because the copy keeps the bytes, `triage` gives the same sha256, the LLM cache hits, and `PhotoAnalysis.file` is the
evidence name. `out/` is gitignored.

### Transcript and checklist

- `load_transcript`: read bytes, decode `utf-8-sig` (else problem T3), `json.loads` (else problem T2 with line and
  column), accept a dict with `segments` list or a bare list (T4); per segment: `text` must be a non-empty string
  (T5/T6), time from `timeSeconds` or `start` or `hh:mm:ss` (T7/T8), `speaker` default `""`. When anything was
  normalised, write the Reonic-shaped JSON to `out/visits/<id>/inputs/<name>` and point `VisitInput.transcript` there
  (`VisitContext.from_files` stays untouched). Same function validates voice-note sidecars (V4).
- `load_checklist`: dict with a `blocks` list; every item has `id` and `type`; item and part ids unique; at least one
  item that is not `Title`/`Description`; otherwise problems with the path (`block 2 > segment 0 > item 3`).
  `checklist=None` keeps today's transcript-only placeholder.

### Store creation (`ingest.store`)

```python
@dataclass
class Ingested:
    items: list[dict]; item_map: ItemTopicMap; map_report: MapReport; store: FactStore

def create_store(visit: VisitInput) -> Ingested:
    items = flatten_checklist(visit.checklist)
    item_map, report = build_item_topic_map(items)          # built for THIS checklist, never loaded from the example
    ctx = VisitContext.from_files(visit.transcript, visit.photos, visit_id=visit.visit_id,
                                  voice_notes=visit.voice_notes or None)
    return Ingested(items, item_map, report, FactStore(ctx, required_topics=item_map.required_topics(items)))
```

Spike value: the example checklist gives 62 items and 17 required topics (the same as today's run).

### `pipeline.py` edits (minimal; after #75 merges)

1. Replace the `VisitInput` class and `PHOTO_SUFFIXES` (about 60 lines) with
   `from copilot.ingest import PHOTO_SUFFIXES, VisitInput  # re-exported: refine, eval and tests import from here`.
2. Inner `ingest()`: replace its first four lines with `ing = create_store(visit)` and return
   `ing.items, ing.item_map, ing.map_report, ing.store, recordings`. `_ingest_recordings` stays in `pipeline.py`
   (it needs the LLM and the run dir).
3. `run.json.warnings`: prepend `visit.warnings` (one line).

Nothing else in `pipeline.py`, `refine`, `eval` or the tests needs to change.

### Entry points for the API (A5) and the UI (#63), not built here

- `load_folder(folder, visit_id=None, checklist=None)`: one folder (with subfolders) holds everything; files are
  classified by **content**: images (as above), `*.json` with `blocks` -> checklist, with `segments` -> transcript,
  `<audio>.json` next to an audio file -> that note's sidecar, audio suffixes -> voice notes. Two transcripts or two
  checklists -> problem ("pick one"). `visit_id` defaults to the slug of the folder name.
- `from_uploads(visit_id, photos: list[tuple[str, bytes]], transcript=None, checklist=None, voice_notes=(), dest=None)`:
  writes each upload under `out/visits/<slug>/inputs/` with the safe unique name (basename only: P20), then runs the
  same checks. The API maps `UploadFile` -> `(file.filename, await file.read())` and returns `problems()` as 422.
- The UI server (#63) serves photos only from `data/raw/images`; for uploaded or renamed photos it must also look in
  `out/visits/<id>/inputs/<load time>/photos/` (coordination note for D1, not part of this work).

### When unsure

Ingest never guesses content: unreadable or unsupported files are refused or skipped **with a reason**; normalisation
only changes form (encoding, wrapper, time format, file name), never text; every change is a warning.

## 8. Implementation plan

Branch names follow `<type>/<task>-<name>`; ingest belongs to A3. Tests in `backend/tests/test_ingest.py`, written
first, offline, fixtures built in `tmp_path` (small Pillow images; tests that need `data/raw` use the existing
`skipif` pattern of `test_pipeline.py`).

### PR 1: `feat/A3-ingest-module` (about 75 min) -> map points `ingest.module`, `ingest.visitinput`, `ingest.store`

Files: `copilot/ingest/{__init__,model,transcript,checklist,load,store}.py`, `pipeline.py` (3 edits above),
`docs/project_map/map.json`, `docs/ARCHITECTURE.md` (stage 1 row: validation and refusal rules, one line),
`docs/DECISIONS.md`, `docs/STATUS.md`, `docs/TASKS.md`.

Tests first:
- `test_visitinput_is_reexported`: `copilot.pipeline.VisitInput is copilot.ingest.VisitInput`.
- `test_testcase_manifests_load_unchanged` (skip without `data/raw`): for every `data/testcases/*/visit.json`,
  `problems() == []`, photo names, transcript and checklist equal what the old loader produced.
- Transcript: BOM accepted (T1); malformed -> problem with line/column (T2); cp1252 -> problem (T3); bare list ->
  accepted + warning (T4); missing or null `text` -> problem naming the segment (T5/T6); `start` and `"00:01:05"`
  -> `timeSeconds` 1.5 / 65.0 (T7/T8); `{"text": ...}` and the checklist file -> problem (T9/T10); empty segments ->
  warning (T11).
- Checklist: missing key in visit.json (C1), missing file (C2), `[]` (C3), item without id (C4), no fillable items
  (C5), duplicate part id (C6) -> each a problem, **no exception from the loader**.
- Voice notes: audio without sidecar -> `raw_voice_notes` (V1, V2); `.aac` -> problem (V3); bad sidecar -> problem (V4).
- Visit id: `"../evil"` and `"a:b?"` -> slug, warning; `run_dir` is inside `out_root` (I1, I2).
- `test_create_store_required_topics` (skip without `data/raw`): example checklist -> 62 items, required topics equal
  `item_map.required_topics(items)`, `store.context.has_photo(name)` for every photo.
- `test_run_visit_refuses_all_problems_before_work`: one `ValueError` listing every problem, no run folder created.

Done when: `uv run pytest` green; `python scripts/build_project_map.py` shows the three points done (detect rules:
`ingest.module` existing module rule; `ingest.visitinput` grep `class VisitInput` in `backend/src/copilot/ingest/model.py`;
`ingest.store` grep `def create_store` in `backend/src/copilot/ingest/store.py`), no `[error]`;
`uv run python ../eval/run_eval.py` (cache-only, $0) gives the same numbers as the last report.

### PR 2: `feat/A3-ingest-any-photos` (about 75-90 min) -> map point `ingest.anyphotos`

Files: `copilot/ingest/photos.py`, `load.py` (`load_folder`, `from_uploads`), tests, map, docs. Optional one-liner
for the refine owner: `refine` uses `check_photo` instead of `PHOTO_SUFFIXES` for added photos.

Tests first:
- P1: `dayA/IMG_0001.jpeg` + `dayB/IMG_0001.jpeg` -> two photos `IMG_0001.jpeg`, `IMG_0001_2.jpeg`; the second is a
  byte-identical copy in the visit input folder; `photo_sources` and a warning name the original.
- P2 same path twice -> one; P3 identical bytes -> one + warning; P4 case-only -> `IMG_7_2.JPG`.
- Two-pass naming: `[IMG_0001, IMG_0001, img_0001, IMG_0001_2]` keeps `IMG_0001_2` for the file that had that name.
- Messy folder (the spike's set): exactly the accepted names of section 6; every skipped file named in warnings;
  `run_visit(mode="offline")` completes (P5-P12, P14, P15).
- P7 HEIC header -> the export message; P6 JPEG bytes named `.heic` -> `x.jpg`.
- P16 zero photos + transcript -> accepted + warning; P17 nothing -> problem; P18 `MAX_PHOTOS + 1` -> problem
  (monkeypatch the constant to 3).
- P20 `from_uploads` with `../../x.jpg`, `C:\x.jpg`, `""` -> files only inside `dest`, safe names.
- Skip without `data/raw`: the 48 raw photos load with unchanged names and no copies.

Done when: tests green; map point done (detect: `tests` rule on `backend/tests/test_ingest.py` with a minimum count,
or grep `def evidence_names`); an offline CLI run with two folders holding the same file names completes and
`run.json.warnings` lists the renames; eval unchanged.

### Time and cuts

About 2.5 h for both. Cut first: `from_uploads` (A5 is not built), then T4/T7/T8 normalisation (refuse instead),
then recursion. Never cut: crash -> problem (sections T2/T5/C1-C4/P9/P10) and collision renaming (P1).

### Dependencies

None. Pillow, OpenCV, numpy are already in `backend/pyproject.toml`. pillow-heif only if the team chooses the HEIC
stretch (license flag above).

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Conflict with PR #75 in `pipeline.py` (adjacent hunk at lines 55-60) | open PR 1 after #75 merges, or rebase; the edits are mechanical (delete class, one import, one call, one warnings line) |
| A renamed photo confuses the planner | the warning and `photo_sources` show the original; names that are fine never change |
| Staged copies fill the disk | only renamed photos are copied; `out/` is gitignored |
| `triage.analyse` still crashes on a photo that ingest did not see (refine's added photos, direct `VisitInput`) | report to the triage owner: wrap `compute_metrics` in its try block -> `unusable` with the reason (one line, matches its own docstring). Not part of ingest |
| `MAX_PHOTOS` too low for a real large visit | a constant in one place; refuse message says how to proceed; team decision |
| UI cannot show uploaded/renamed photos | coordination note for #63/A5: also serve `out/visits/<id>/inputs/<load time>/photos/` |

**Open questions for the team:** (1) `MAX_PHOTOS` value (proposal 200). (2) HEIC: refuse tonight (proposed) or add
pillow-heif (GPLv2 x265 bundled in its wheels). (3) Should a byte-identical duplicate be dropped (proposed) or kept
and flagged?

## 10. Proposed log entries (not written)

`docs/DECISIONS.md`:

> **2026-12-12 — Ingest gives every photo a unique, safe evidence name instead of refusing duplicates.** Loaders
> never raise on user input: problems are collected and `run_visit` refuses them all at once before any work;
> accepted changes (renamed, skipped, normalised) go to `run.json.warnings`. Photos are recognised by content
> (Pillow + OpenCV decode), not suffix. Names that are already safe and unique are never changed; a colliding or
> unsafe name gets an ASCII-safe unique name (`IMG_0001_2.jpeg`) and the file is copied byte for byte (never
> re-encoded, so the LLM cache still hits). HEIC is refused with an export hint. Rejected: refusing duplicate names
> (two phones cannot be loaded), an evidence-name map threaded through every stage (too many files tonight),
> pillow-heif (bundles GPLv2 x265; iOS browser uploads are usually JPEG already).

`docs/TASKS.md`: A3 row: "ingest moved to `copilot.ingest` (validation, any photos, `create_store`); PR 1 and PR 2".

## Sources

- pillow-heif on PyPI (version 1.9.0, Windows wheels cp311-cp315, `register_heif_opener`): https://pypi.org/project/pillow-heif/
- pillow-heif bundled licenses (libheif LGPLv3, libde265 LGPLv3, x265 GPLv2): https://raw.githubusercontent.com/bigcat88/pillow_heif/master/LICENSES_bundled.txt
- pillow-heif repository (BSD-3-Clause): https://github.com/bigcat88/pillow_heif
- OpenCV imgcodecs docs (EXIF orientation applied unless `IMREAD_IGNORE_ORIENTATION`): https://docs.opencv.org/5.x/d4/da8/group__imgcodecs.html ; confirmed for `imdecode` by our spike (OpenCV 5.1)
- EXIF orientation overview: https://www.ultralytics.com/blog/exif-orientation
- iOS Safari transcodes HEIC to JPEG on upload: https://bugs.webkit.org/show_bug.cgi?id=267277 , https://bugs.webkit.org/show_bug.cgi?id=239001 , https://developer.apple.com/forums/thread/743049
- Upload file names are untrusted (basename + sanitise): https://dipsylala.github.io/FlawFixingGuidance/CWE-73/python/INDEX , https://gitlab.com/gitlab-org/gitlab/-/issues/412371
