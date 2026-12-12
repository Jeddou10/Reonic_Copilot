"""FastAPI app used by the frontend (task A5). Design and failure modes: docs/research/api.md.

Start it from backend/ as ONE process (no `--workers`: each worker would have its own memory and its own run thread):

    uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000

| Method, path | What | Errors |
|---|---|---|
| GET  /api/health | `{ok, pipelineVersion, mode, cacheDir, spendAllowedUsd}`: `spendAllowedUsd` null = open (no per-run cap), a number = the cap, 0 = spending off | |
| POST /api/visits | multipart, every field optional: `visitId`, `meta` (JSON object text), `photos` (files), `transcript` (file) or `transcriptText` (JSON text), `checklist` (file; default the example checklist, with a warning), `voiceNotes` (files) -> 201 VisitSummary (a visit with no files yet is fine: add them with /inputs) | 422 every problem at once, 409 id taken, 413 too large |
| POST /api/visits/from-testcase/{caseId}?visitId= | a test case's visit.json (data/testcases/<caseId>) -> 201 VisitSummary | 404, 409, 422 |
| GET  /api/visits | every VisitSummary (also visits on disk from before a restart: status `stored`) | |
| GET  /api/visits/{id} | VisitSummary: status created / queued / running / done / failed, error, warnings, `inputs: {photos, transcript, voiceNotes}` (names), latest run | 404 |
| POST /api/visits/{id}/run?wait=false | JSON `{maxUsd, mode}` (both optional; no maxUsd = the server's allowance) -> 202 `{visitId, status}`; with `wait=true` 200 VisitSummary when the run ended | 404, 409 run queued or running, 403 spending is off, 422 maxUsd above the switch or nothing to analyse yet |
| POST /api/visits/{id}/inputs | multipart: `photos` (files), `transcript` (file, only when the visit has none), `voiceNotes` (audio files), `author` (default Installer) -> 202 `{visitId, status: "queued", added: {photos, transcript, voiceNotes}, warnings}`; adds the files and reruns the copilot on all inputs (cache only, like /run with no body; planner edits replayed). A byte-identical copy of a photo or voice note already in the visit is skipped with a warning | 404, 409 run queued or running or a second transcript, 413, 422 nothing uploaded or every problem at once |
| GET  /api/visits/{id}/result | `{visitId, status, filled: FilledChecklist, run: RunSummary, costSafety, speakers: {label: role}}` | 404, 409 no result yet |
| POST /api/visits/{id}/photos/check?mode=full | multipart `photos` (1..n): instant feedback while the installer is on site; stores nothing, starts no run, works before the first result. `mode=code`: code metrics and gates only ($0, fast); `full` (default): the triage stage's own analysis with the run's classifier and spend allowance (cached, so the later run is a cache hit); a photo the model cannot answer falls back to code. -> 200 `{photos: [{name, usable, issues, problems, tips, shows, description, subjectVisible, checkedBy: code/model, costSafety, notes}]}` | 404, 413, 422 not a photo |
| GET  /api/visits/{id}/photos/{name} | the photo bytes, only for a photo name of this visit (uploaded or added) | 404 |
| DELETE /api/visits/{id} | removes the visit for good: from memory, its folder `out/visits/<id>/` (inputs, added photos, voice notes, edits) and its recorded run folders `out/runs/<id>/<stamp>` (latest run and latest refine; older ones stay) -> 204 | 404 unknown or not a visit id, 409 a run, rebuild, edit or voice note is queued or running |
| GET  /api/visits/{id}/checklist, /transcript | the checklist JSON the visit uses; its (normalised) transcript JSON | 404 |
| PATCH /api/visits/{id}/items/{itemId} | JSON copilot.refine Edit `{author, value, status, note, maxUsd}` -> 200 `{visitId, status, filled, run, costSafety, item, refine}` | 404 visit or item, 409 no result or run in progress, 422 `{rejected: [{itemId, reason}]}`, 403/422 spend |
| POST /api/visits/{id}/photos | multipart: `photos` (files), optional `itemId` + `partId` (append to that photo slot), `author` (default Installer), `maxUsd` -> 200 same as PATCH plus `files` (evidence names) | 404, 409 no result, run in progress or a byte-identical copy of a visit photo, 413, 422 not a photo or rejected, 403/422 spend |
| POST /api/visits/{id}/text-notes | JSON `{channel: whatsapp|email, text, submissionId?, maxUsd?}` -> 202 NoteStatus (`channel` set): the message's text runs through the voice-note path without speech-to-text (extraction, grounding, Refine); evidence `voice_note` with file `<channel>-<id>.txt`; the same text twice is one note; no maxUsd = the server's note allowance, exactly like /voice-notes (0 when COPILOT_API_MAX_USD=0: kept, `not_analysed` unless cached). GET /text-notes and /text-notes/{noteId}: list and status of written notes. List and status with the /voice-notes routes | 404, 409 busy or not run yet, 422 |

Errors are FastAPI's `{"detail": ...}`: a message, or `{"problems": [...], "warnings": [...]}` for a refused upload.

**Cost safety (user decision 12 Dec: spending open by default).** `COPILOT_API_MAX_USD` in `.env`: unset = open (a
run or edit has no per-run cap; only the budget guards COPILOT_BUDGET_USD / COPILOT_MACHINE_BUDGET_USD limit spend),
a number > 0 = the cap per run or edit (a request above it gets 422), 0 = off (cached answers only; a request with
`maxUsd > 0` gets 403). A request without `maxUsd` (also every /inputs run) gets the server's allowance: None when
open, the cap when set, 0 when off; an explicit `maxUsd` (finite, >= 0) is the cap of that call. Runs never overlap
(one worker thread). Every result carries `costSafety` (what was spent and what was not analysed, and why). The
rebuild after a restart stays cache only ($0).

**State.** In memory per visit (the latest PipelineResult, which refine needs), plus `out/visits/<id>/visit.json`
on disk; after a restart a visit that had a result is rebuilt by a cache-only rerun ($0) when first touched
(copilot.api.state). Planner edits and added photos go through copilot.refine on the in-memory result, are logged
in `out/visits/<id>/edits.jsonl` and replayed after every run and after a restart. They use the same cost rule:
the server's allowance by default; with spending off a new photo whose model answers are not cached is not inspected
(costSafety says so).

Tests build the app with `create_app(out_root=tmp, mode="offline")` or an injected `run_fn`: never a model call.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
import shutil
import tempfile
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from copilot.api import notes, photo_check
from copilot.api.email_intake import EmailIntake, model_matcher
from copilot.api.input_routes import SubmissionProcessor, input_router
from copilot.api.schemas import EditIn, NoteSpendIn, NoteStatus, RunIn, TextNoteIn
from copilot.api.state import Busy, DuplicateNote, HasTranscript, NameTaken, NoResult, RefineFn, RunFn, Visits, stamp
from copilot.api.submissions import Submissions
from copilot.api.whatsapp import whatsapp_router
from copilot.config import REPO_ROOT, settings
from copilot.ingest import MAX_PHOTOS, evidence_names, from_uploads, load_visit_json, slug_visit_id
from copilot.ingest.photos import check_bytes, fold_name
from copilot.llm import TranscriptionError
from copilot.llm.audio import AUDIO_SUFFIXES

EXAMPLE_CHECKLIST = settings.data_raw / "checklist" / "checklist.example.en.json"
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MB = 1024 * 1024
FORMAT_OF_SUFFIX = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
NOTHING_YET = "nothing to analyse yet: add photos, a transcript or a voice note"


def digests(files: dict[str, Path]) -> dict[str, str]:
    """sha256 -> name for the files that exist (run in a worker thread: up to 200 photos of 25 MB)."""
    return {hashlib.sha256(p.read_bytes()).hexdigest(): n for n, p in files.items() if p.is_file()}


def content_problems(photos: list[tuple[str, bytes]], notes: list[tuple[str, bytes]],
                     transcript: tuple[str, bytes] | None) -> tuple[list[str], list[str | None]]:
    """Every problem of an /inputs upload that needs no visit state: not a photo, not audio, an empty voice note, a
    transcript that is not JSON or not in Reonic form (checked on a temp copy). Also each photo's format."""
    from copilot.ingest.transcript import load_transcript

    results = [check_bytes(data, name or "photo") for name, data in photos]
    problems = [why for _fmt, why in results if why]
    for name, data in notes:
        if Path(name).suffix.lower() not in AUDIO_SUFFIXES:
            problems.append(f"voice note {name} has an unsupported audio format; use {', '.join(sorted(AUDIO_SUFFIXES))}")
        elif not data:
            problems.append(f"voice note {name} is empty")
    if transcript is not None:
        name, data = transcript
        try:
            json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            problems.append(f"{name or 'the transcript'} is not JSON: upload the transcript JSON (Reonic format) or add "
                            "a voice note")
        else:
            with tempfile.TemporaryDirectory(prefix="copilot-transcript-") as tmp:
                path = Path(tmp) / (fold_name(re.split(r"[\\/]", name or "")[-1]) or "transcript.json")
                path.write_bytes(data)
                problems += load_transcript(path).problems
    return list(dict.fromkeys(problems)), [fmt for fmt, _why in results]


def unique_name(name: str, fallback: str, taken: set[str]) -> str:
    """A safe base name for an uploaded file, made unique against `taken` (case-folded) with `_2`, `_3`, ..."""
    base = fold_name(re.split(r"[\\/]", name or "")[-1]) or fallback
    stem, suffix = Path(base).stem or fallback, Path(base).suffix
    candidate, n = base, 1
    while candidate.casefold() in taken:
        n += 1
        candidate = f"{stem}_{n}{suffix}"
    taken.add(candidate.casefold())
    return candidate


def _run_visit(visit, *, mode, max_usd, out_root):
    from copilot.pipeline import run_visit

    return run_visit(visit, mode=mode, max_usd=max_usd, out_root=out_root)


def spend_check(max_usd: float, allowed: float | None) -> None:
    """The operator switch: 403 while COPILOT_API_MAX_USD is 0, 422 above a set cap or not a finite number >= 0 (runs,
    edits and photos alike); `allowed` None = open, any finite maxUsd >= 0 is accepted. NaN passes every comparison,
    so it is refused first: it would drop make_llm's cap."""
    if not math.isfinite(max_usd) or max_usd < 0:
        raise HTTPException(422, "maxUsd must be a finite number, 0 or more")
    if allowed is None:
        return
    if max_usd > 0 and allowed <= 0:
        raise HTTPException(403, "spending is off on this server: cached answers only (maxUsd 0). "
                                 "To allow spend set COPILOT_API_MAX_USD in .env (ask the team first)")
    if max_usd > allowed:
        raise HTTPException(422, f"maxUsd {max_usd} is above the allowed {allowed} (COPILOT_API_MAX_USD)")


def _json_safe(value: Any) -> Any:
    """NaN and infinity as text: a 422 that echoes `maxUsd: NaN` must not crash the JSON encoder (a 500)."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    return value


def _photo_classifier(mode: str, max_usd: float | None):
    """The triage classifier run_visit builds for this mode and spend cap (None offline)."""
    from copilot.photos.vision import cascade_classifier, model_classifier
    from copilot.pipeline import make_llm

    llm = make_llm(mode, max_usd)
    if llm is None:
        return None
    return cascade_classifier(llm) if mode == "cascade" else model_classifier(llm)


def _refine(prev, edits, new_photos, *, mode, max_usd, out_root, **kwargs):
    from copilot.refine import refine

    return refine(prev, edits, new_photos, mode=mode, max_usd=max_usd, out_root=out_root, **kwargs)


def speaker_roles(result: Any) -> dict[str, str]:
    """Transcript speaker label -> role (consultant, homeowner, other_present, media, unknown) from the run's Fact
    Store, so the page names who said a quote instead of guessing from the label. Empty when the run has none."""
    speakers = getattr(getattr(result, "store", None), "speakers", None) or {}
    return {label: str(getattr(sr.role, "value", sr.role)) for label, sr in speakers.items()}


def create_app(*, out_root: Path | None = None, mode: str = "cascade", run_fn: RunFn | None = None,
               spend_allowed_usd: float | None | str = "settings", cors_origins: list[str] | None = None,
               max_file_mb: float | None = None, max_upload_mb: float | None = None,
               default_checklist: Path | None = EXAMPLE_CHECKLIST, testcases: Path | None = None,
               refine_fn: RefineFn | None = None,
               photo_classifier: photo_check.ClassifierFactory | None = None) -> FastAPI:
    """The API app. Every argument defaults to the settings (.env); tests pass `out_root=tmp_path` and
    `mode="offline"` or a fake `run_fn(visit, *, mode, max_usd, out_root)` / `refine_fn` / `photo_classifier(mode,
    max_usd)`. `spend_allowed_usd`:
    "settings" (COPILOT_API_MAX_USD), None = open, a number = the cap (0 = off)."""
    out_root = Path(out_root) if out_root is not None else REPO_ROOT / "out"
    spend = settings.copilot_api_max_usd if spend_allowed_usd == "settings" else spend_allowed_usd
    if isinstance(spend, str):
        raise TypeError(f"spend_allowed_usd must be a number, None (open) or 'settings', got {spend!r}")
    note_spend = (settings.copilot_api_voice_note_max_usd if spend_allowed_usd == "settings"
                  and settings.copilot_api_voice_note_max_usd is not None else spend)
    file_cap = int((max_file_mb or settings.copilot_api_max_file_mb) * MB)
    testcases = Path(testcases) if testcases is not None else settings.testcases
    make_classifier = photo_classifier or _photo_classifier
    visits = Visits(out_root / "visits", out_root / "runs", run_fn or _run_visit, mode, refine_fn or _refine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Load the pipeline while the server already listens: on a cold venv the import takes ~20 s, and the
        # first /api/health (which imports it) would time out in the page and leave it in simulated mode.
        threading.Thread(target=importlib.import_module, args=("copilot.pipeline",), daemon=True).start()
        email_intake.start()
        yield
        email_intake.stop()
        visits.close()

    app = FastAPI(title="Reonic Site Visit Copilot API", lifespan=lifespan,
                  max_body_size=int((max_upload_mb or settings.copilot_api_max_upload_mb) * MB))
    app.state.visits = visits
    submissions = Submissions(out_root / "submissions", file_cap)
    process_submission = SubmissionProcessor(submissions, settings, offline=mode == "offline")
    app.include_router(input_router(submissions, settings, process_submission))
    app.include_router(whatsapp_router(settings, submissions, process_submission))
    # Emails: read in the background, matched to a visit, analysed like website and WhatsApp submissions.
    email_intake = EmailIntake(settings, submissions, process_submission,
                               None if mode == "offline" else model_matcher(process_submission))
    app.state.email_intake = email_intake

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": _json_safe(jsonable_encoder(exc.errors()))})
    app.add_middleware(CORSMiddleware, allow_origins=cors_origins or settings.api_cors_origins,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"],
                       allow_credentials=False)

    def known(visit_id: str, *, rebuild: bool = True):
        state = visits.get(visit_id, rebuild=rebuild)
        if state is None:
            raise HTTPException(404, f"unknown visit {visit_id}")
        return state

    def refuse(problems: list[str], warnings: list[str]) -> HTTPException:
        return HTTPException(422, {"problems": problems, "warnings": warnings})

    def allowance(max_usd: float | None) -> float | None:
        """The spend cap of one run or edit: the request's maxUsd (checked) or, when omitted, the server's allowance
        (None = open, the cap, or 0 = off)."""
        if max_usd is None:
            return spend
        spend_check(max_usd, spend)
        return max_usd

    def note_allowance() -> float | None:
        """Most one voice note may spend: 0 offline; the server cap if one is set; otherwise what the laptop's budget
        guards still allow, None when none is set (user decision 12 Dec: no upper limit, a note must not fail on
        spend)."""
        if mode == "offline":
            return 0.0
        return notes.headroom_usd() if note_spend is None else note_spend

    def note_spend_for(max_usd: float | None) -> float | None:
        """A note request's cap: the maxUsd sent (checked) or, when omitted, the server's note allowance."""
        if max_usd is None:
            return note_allowance()
        spend_check(max_usd, 0.0 if mode == "offline" else note_spend)
        return max_usd

    # ---------------------------------------------------------------------------------------------- health

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        from copilot.pipeline import PIPELINE_VERSION

        note_cap = note_allowance()  # None = no limit
        # Do not offer to buy transcription when the second (extraction) step cannot run.
        note_stt = settings.copilot_voice_note_stt_model or settings.copilot_stt_model
        note_stt_price = (settings.copilot_voice_note_stt_price_per_min if settings.copilot_voice_note_stt_model
                          else settings.copilot_stt_price_per_min)
        configured = (settings.openai_api_key and note_stt and settings.copilot_text_model
                      and all(math.isfinite(p) and p > 0 for p in (note_stt_price,
                              settings.copilot_text_price_in_per_m, settings.copilot_text_price_out_per_m)))
        note_disabled = ("This server is offline." if mode == "offline" else
                         "New recordings require analysis to be enabled on the server." if note_cap == 0 else
                         "The server needs speech and text model settings to analyse new recordings."
                         if not configured else None)
        return {"ok": True, "pipelineVersion": PIPELINE_VERSION, "mode": mode,
                "cacheDir": settings.copilot_cache_dir.is_dir(), "spendAllowedUsd": spend,
                "voiceNotes": {"maxSeconds": settings.copilot_voice_note_max_seconds,
                               "maxBytes": min(file_cap, notes.NOTE_MAX_BYTES),
                               "maxUsd": 0.0 if note_disabled else note_cap, "analysisUnavailable": note_disabled}}

    # ---------------------------------------------------------------------------------------------- create

    async def read(upload: UploadFile) -> tuple[str, bytes]:
        name = upload.filename or ""
        too_large = HTTPException(413, f"{name} is larger than the limit of {file_cap / MB:g} MB per file "
                                       "(COPILOT_API_MAX_FILE_MB)")
        if upload.size is not None and upload.size > file_cap:
            raise too_large
        data = await upload.read()
        if len(data) > file_cap:
            raise too_large
        return name, data

    @app.post("/api/visits", status_code=201)
    async def create_visit(visit_id: Annotated[str | None, Form(alias="visitId")] = None,
                           meta: Annotated[str | None, Form()] = None,
                           photos: Annotated[list[UploadFile] | None, File()] = None,
                           transcript: Annotated[UploadFile | None, File()] = None,
                           transcript_text: Annotated[str | None, Form(alias="transcriptText")] = None,
                           checklist: Annotated[UploadFile | None, File()] = None,
                           voice_notes: Annotated[list[UploadFile] | None, File(alias="voiceNotes")] = None,
                           ) -> dict[str, Any]:
        problems: list[str] = []
        warnings: list[str] = []
        meta_obj: dict = {}
        if meta:
            try:
                meta_obj = json.loads(meta)
            except ValueError:
                meta_obj = None
            if not isinstance(meta_obj, dict):
                problems.append("meta must be a JSON object")
                meta_obj = {}
        photo_files = [await read(f) for f in photos or []]
        notes = [await read(f) for f in voice_notes or []]
        tr = await read(transcript) if transcript is not None else None
        if transcript_text is not None and transcript_text.strip():
            if tr is not None:
                problems.append("give a transcript file or transcriptText, not both")
            else:
                try:
                    json.loads(transcript_text)
                    tr = ("transcript.json", transcript_text.encode("utf-8"))
                except ValueError:
                    problems.append("transcriptText is not JSON: paste the transcript JSON (Reonic format) or add a "
                                    "voice note")
        cl = await read(checklist) if checklist is not None else None
        if cl is None:
            if default_checklist is not None and Path(default_checklist).is_file():
                cl = (Path(default_checklist).name, Path(default_checklist).read_bytes())
                warnings.append(f"no checklist uploaded: the example checklist {Path(default_checklist).name} is used")
            else:
                problems.append("no checklist uploaded and the example checklist is not installed on this server "
                                "(scripts/setup_data.py): upload the checklist JSON")
        given = visit_id.strip() if visit_id and visit_id.strip() else f"visit-{stamp()}"
        if slug_visit_id(given) == "visit" and given.lower() != "visit":  # "!!!", "???": no letters or digits
            given = f"visit-{stamp()}"
        vid = slug_visit_id(given)
        if visits.exists(vid):
            raise HTTPException(409, f"visit {vid} already exists")
        dest = visits.root / vid / "inputs" / stamp()
        visit = await run_in_threadpool(from_uploads, given, photo_files, tr, cl, notes, dest)
        problems += visit.problems(allow_empty=True)  # files may come later (POST /inputs)
        warnings += visit.warnings
        if problems:
            shutil.rmtree(dest, ignore_errors=True)
            raise refuse(problems, warnings)
        visit.warnings = warnings
        state = visits.add(visit, meta=meta_obj, source="upload")
        if state is None:  # lost a race for the same id: drop this upload's files
            shutil.rmtree(dest, ignore_errors=True)
            raise HTTPException(409, f"visit {vid} already exists")
        return visits.summary(state)

    @app.post("/api/visits/from-testcase/{case_id}", status_code=201)
    def from_testcase(case_id: str, visit_id: Annotated[str | None, Query(alias="visitId")] = None) -> dict[str, Any]:
        cases = {p.parent.name: p for p in testcases.glob("*/visit.json") if not p.parent.name.startswith("_")}
        if case_id not in cases:
            raise HTTPException(404, f"unknown test case {case_id}")
        vid = slug_visit_id(visit_id or case_id)
        if visits.exists(vid):
            raise HTTPException(409, f"visit {vid} already exists")
        dest = visits.root / vid / "inputs" / stamp()
        visit = load_visit_json(cases[case_id], inputs_dir=dest)
        if visit_id and vid != visit_id:
            visit.warnings.append(f"visit id {visit_id!r} is used as {vid!r} (letters, digits and '-' only)")
        visit.visit_id = vid
        if problems := visit.problems():
            shutil.rmtree(dest, ignore_errors=True)
            raise refuse(problems, visit.warnings)
        state = visits.add(visit, meta={}, source=f"testcase:{case_id}")
        if state is None:
            shutil.rmtree(dest, ignore_errors=True)
            raise HTTPException(409, f"visit {vid} already exists")
        return visits.summary(state)

    # ---------------------------------------------------------------------------------------------- read

    @app.get("/api/visits")
    def list_visits() -> list[dict[str, Any]]:
        return [visits.summary(s) for s in visits.all()]

    @app.get("/api/visits/{visit_id}")
    def get_visit(visit_id: str) -> dict[str, Any]:
        return visits.summary(known(visit_id))

    @app.delete("/api/visits/{visit_id}", status_code=204)
    def delete_visit(visit_id: str) -> Response:
        """Permanent. Only an id the API itself would make (slug_visit_id) names a folder; the folder must sit inside
        out/visits/ and the run folders inside out/runs/<id>/ (Visits.delete checks the resolved paths)."""
        if slug_visit_id(visit_id) != visit_id:
            raise HTTPException(404, f"unknown visit {visit_id}")
        try:
            gone = visits.delete(visit_id)
        except Busy:
            raise HTTPException(409, f"a run, an edit or a voice note of visit {visit_id} is in progress; "
                                     "delete it when that is done") from None
        if not gone:
            raise HTTPException(404, f"unknown visit {visit_id}")
        return Response(status_code=204)

    # ---------------------------------------------------------------------------------------------- run

    @app.post("/api/visits/{visit_id}/run", status_code=202)
    def run(visit_id: str, response: Response, body: Annotated[RunIn | None, Body()] = None,
            wait: bool = False) -> dict[str, Any]:
        body = body or RunIn()
        max_usd = allowance(body.maxUsd)
        state = known(visit_id, rebuild=False)  # a run replaces the rebuild after a restart
        if state.visit is None:
            raise HTTPException(409, f"visit {visit_id} cannot run: {state.error}")
        if not state.visit.has_inputs():
            raise refuse([NOTHING_YET], [])
        run_mode = "offline" if mode == "offline" else (body.mode or mode)
        try:
            job = visits.start(visit_id, max_usd=max_usd, mode=run_mode)
        except Busy:
            raise HTTPException(409, f"a run or an edit of visit {visit_id} is already in progress") from None
        if wait:
            job.result()
            response.status_code = 200
            return visits.summary(state)
        return {"visitId": visit_id, "status": state.status}

    @app.post("/api/visits/{visit_id}/inputs", status_code=202)
    async def add_inputs(visit_id: str, photos: Annotated[list[UploadFile] | None, File()] = None,
                         transcript: Annotated[UploadFile | None, File()] = None,
                         voice_notes: Annotated[list[UploadFile] | None, File(alias="voiceNotes")] = None,
                         author: Annotated[str, Form(max_length=80)] = "Installer") -> dict[str, Any]:
        """Add files to a visit (created empty or not) and rerun the copilot on all its inputs (see the table)."""
        peeked = visits.peek(visit_id)  # no restore before the upload is valid (a restore skips the rebuild)
        if peeked is None:
            raise HTTPException(404, f"unknown visit {visit_id}")
        busy = HTTPException(409, f"a run of visit {visit_id} is in progress; add files when it is done")
        if peeked.status in ("queued", "running"):
            raise busy
        has_transcript = HTTPException(409, "this visit already has a transcript")
        if transcript is not None and visits.has_transcript(peeked):
            raise has_transcript
        photo_files = [await read(f) for f in photos or []]
        note_files = [await read(f) for f in voice_notes or []]
        tr = await read(transcript) if transcript is not None else None
        if not (photo_files or note_files or tr):
            raise refuse(["nothing uploaded: add photos, a transcript or a voice note"], [])
        # 1. content checks, no visit state needed: every problem at once, before the visit is touched
        problems, formats = await run_in_threadpool(content_problems, photo_files, note_files, tr)
        if problems:
            raise refuse(problems, [])
        # 2. the visit's own files: load it now (after a restart; a skipped rebuild is marked and done later)
        state = known(visit_id, rebuild=False)
        if state.visit is None:
            raise HTTPException(409, f"visit {visit_id} cannot take files: {state.error}")
        if transcript is not None and state.visit.transcript is not None:
            raise has_transcript
        warnings: list[str] = []
        existing = visits.photo_paths(state)
        note_paths = visits.voice_note_paths(state)
        seen, heard = await run_in_threadpool(lambda: (digests(existing), digests(note_paths)))
        kept: list[tuple[str, bytes, str]] = []  # byte-identical copies (of the visit's files or in this upload) skipped
        for (name, data), fmt in zip(photo_files, formats, strict=True):
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen:
                warnings.append(f"{name} is already in this visit as {seen[digest]}; skipped")
                continue
            seen[digest] = name
            kept.append((name, data, fmt or "jpeg"))
        notes: list[tuple[str, bytes]] = []
        for name, data in note_files:
            digest = hashlib.sha256(data).hexdigest()
            if digest in heard:
                warnings.append(f"{name} is already in this visit as {heard[digest]}; skipped")
                continue
            heard[digest] = name
            notes.append((name, data))
        # unique, safe names against everything already in the visit (the file name is the evidence id)
        pairs = [(n, FORMAT_OF_SUFFIX.get(p.suffix.lower(), "jpeg")) for n, p in existing.items()]
        names = evidence_names([*pairs, *((re.split(r"[\\/]", name or "")[-1] or "photo", fmt)
                                          for name, _d, fmt in kept)])[len(pairs):]
        for new_name, (name, _d, _f) in zip(names, kept, strict=True):
            if new_name != re.split(r"[\\/]", name or "")[-1]:
                warnings.append(f"{name} is used as {new_name}")
        taken = {n.casefold() for n in note_paths}
        note_names = [unique_name(name, f"voice_note_{i + 1}", taken) for i, (name, _d) in enumerate(notes)]
        if len(existing) + len(kept) > MAX_PHOTOS:
            problems.append(f"more than {MAX_PHOTOS} photos in this visit; at most {MAX_PHOTOS} per visit")
        dest = visits.root / visit_id / "inputs" / f"added-{stamp()}"
        loaded = await run_in_threadpool(
            from_uploads, visit_id, [(n, d) for n, (_o, d, _f) in zip(names, kept, strict=True)], tr, None,
            [(n, d) for n, (_o, d) in zip(note_names, notes, strict=True)], dest)
        problems += loaded.load_problems
        if problems:
            shutil.rmtree(dest, ignore_errors=True)
            raise refuse(list(dict.fromkeys(problems)), warnings)
        try:
            visits.add_inputs(visit_id, photos=loaded.photos, transcript=loaded.transcript,
                              voice_notes=loaded.raw_voice_notes, warnings=loaded.warnings,
                              sources=loaded.photo_sources, author=author.strip() or "Installer",
                              max_usd=spend, mode=mode)  # the server's allowance, as /run with no body
        except NameTaken as exc:
            shutil.rmtree(dest, ignore_errors=True)
            raise HTTPException(409, f"{exc} was just added to this visit by another request; upload again") from None
        except (Busy, HasTranscript) as exc:
            shutil.rmtree(dest, ignore_errors=True)
            raise (busy if isinstance(exc, Busy) else has_transcript) from None
        except OSError as exc:
            shutil.rmtree(dest, ignore_errors=True)
            raise HTTPException(500, f"cannot save the visit manifest: {exc}") from None
        added = {"photos": [p.name for p in loaded.photos],
                 "transcript": loaded.transcript.name if loaded.transcript else None,
                 "voiceNotes": [p.name for p in loaded.raw_voice_notes]}
        return {"visitId": visit_id, "status": state.status, "added": added, "warnings": [*warnings, *loaded.warnings]}

    @app.get("/api/visits/{visit_id}/result")
    def result(visit_id: str) -> dict[str, Any]:
        state = known(visit_id)
        with visits.lock:  # one snapshot: `filled` and `run` come from the same finished run
            summary, res = visits.summary(state), state.result
        if summary["run"] is None:
            raise HTTPException(409, {"message": "no result yet: run the visit first", "status": state.status,
                                      "error": state.error})
        context = getattr(getattr(res, "store", None), "context", None)
        voice_notes = [{"file": file, "text": " ".join(segment.text for segment in segments)}
                       for file, segments in getattr(context, "voice_notes", {}).items()]
        return {"visitId": visit_id, "status": state.status, "filled": res.filled, "run": summary["run"],
                 "noteTranscripts": voice_notes,
                 "costSafety": summary["run"]["costSafety"], "speakers": speaker_roles(res),
                 "resultRevision": res.filled.get("generatedAt")}

    # ---------------------------------------------------------------------------------------------- photos

    @app.post("/api/visits/{visit_id}/photos/check")
    async def check_photos(visit_id: str, photos: Annotated[list[UploadFile] | None, File()] = None,
                           check: Annotated[str, Query(alias="mode", pattern="^(code|full)$")] = "full",
                           ) -> dict[str, Any]:
        if not visits.exists(visit_id):  # no restore: a check never touches the visit (nor skips its rebuild)
            raise HTTPException(404, f"unknown visit {visit_id}")
        uploads = [await read(f) for f in photos or []]
        if not uploads:
            raise refuse(["no photo uploaded (field 'photos')"], [])
        checked = await run_in_threadpool(lambda: [(n, d, *check_bytes(d, n or "photo")) for n, d in uploads])
        if problems := [why for *_rest, why in checked if why]:
            raise refuse(problems, [])

        def work() -> list[dict[str, Any]]:
            with tempfile.TemporaryDirectory(prefix="copilot-photo-check-") as tmp:
                names = photo_check.temp_names([(data, fmt) for _n, data, fmt, _w in checked])
                files = []
                for temp, (name, data, _fmt, _why) in zip(names, checked, strict=True):
                    (Path(tmp) / temp).write_bytes(data)
                    files.append((name or "photo", Path(tmp) / temp))
                if check == "code":
                    return [photo_check.code_check(n, p) for n, p in files]
                try:
                    classifier = make_classifier(mode, spend)
                except Exception as exc:  # noqa: BLE001 - no model settings: code feedback, never a failed request
                    classifier, why = None, f"{type(exc).__name__}: {exc}"[:160]
                else:
                    why = "offline server" if classifier is None else None
                if classifier is None:
                    return [photo_check.code_check(n, p, note=f"checked by code only: no photo model ({why})")
                            for n, p in files]
                return photo_check.full_check(files, classifier, spend)

        return {"photos": await run_in_threadpool(work)}

    @app.get("/api/visits/{visit_id}/photos/{name}")
    def photo(visit_id: str, name: str) -> FileResponse:
        path = visits.photo_paths(known(visit_id)).get(name)
        if path is None or not path.is_file():
            raise HTTPException(404, f"no photo {name} in visit {visit_id}")
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                            headers={"X-Content-Type-Options": "nosniff"})

    @app.get("/api/visits/{visit_id}/checklist")
    def checklist_of(visit_id: str) -> dict[str, Any]:
        state = known(visit_id)
        if state.visit is None:
            raise HTTPException(404, f"visit {visit_id} is not loaded: {state.error}")
        return state.visit.checklist

    @app.get("/api/visits/{visit_id}/transcript")
    def transcript_of(visit_id: str) -> Any:
        state = known(visit_id)
        path = state.visit.transcript if state.visit else None
        if path is None or not path.is_file():
            raise HTTPException(404, f"visit {visit_id} has no transcript")
        return json.loads(path.read_text(encoding="utf-8-sig"))

    # ---------------------------------------------------------------------------------------------- refine

    def refined(visit_id: str, edits: list[dict], photos: list[Path], max_usd: float | None, item_id: str | None,
                append: dict | None = None, author: str = "Planner") -> dict[str, Any]:
        """Apply through the per-visit lock; the response every edit endpoint returns (one snapshot: `filled`, `run`
        and `costSafety` all come from the new result, taken under the lock that swapped it in)."""
        try:
            new, report, summary = visits.apply(visit_id, edits, photos, max_usd=max_usd, append=append, author=author)
        except Busy:
            raise HTTPException(409, f"a run of visit {visit_id} is in progress; edit when it is done") from None
        except NoResult:
            raise HTTPException(409, {"message": "no result yet: run the visit first", "status": "created"}) from None
        if new is None:
            raise HTTPException(422, {"rejected": report.rejected, "rejectedPhotos": report.rejected_photos})
        return {"visitId": visit_id, "status": summary["status"], "filled": new.filled, "run": summary["run"],
                "costSafety": summary["run"]["costSafety"],
                "item": new.filled["items"].get(item_id) if item_id else None, "refine": report.dump()}

    def with_result(visit_id: str):
        state = known(visit_id)
        if state.result is None:
            raise HTTPException(409, {"message": "no result yet: run the visit first", "status": state.status,
                                      "error": state.error})
        return state

    @app.patch("/api/visits/{visit_id}/items/{item_id}")
    def patch_item(visit_id: str, item_id: str, body: EditIn) -> dict[str, Any]:
        max_usd = allowance(body.maxUsd)
        state = with_result(visit_id)
        if item_id not in {i["id"] for i in state.result.items}:
            raise HTTPException(404, f"no item {item_id} in the checklist of visit {visit_id}")
        return refined(visit_id, [body.edit_dict(item_id)], [], max_usd, item_id)

    @app.post("/api/visits/{visit_id}/photos")
    async def add_photos(visit_id: str, photos: Annotated[list[UploadFile] | None, File()] = None,
                         item_id: Annotated[str | None, Form(alias="itemId")] = None,
                         part_id: Annotated[str | None, Form(alias="partId")] = None,
                         author: Annotated[str, Form(max_length=80)] = "Installer",
                         max_usd: Annotated[float | None, Form(alias="maxUsd", allow_inf_nan=False)] = None,
                         ) -> dict[str, Any]:
        max_usd = allowance(max_usd)
        state = with_result(visit_id)
        if state.status in ("queued", "running"):
            raise HTTPException(409, f"a run of visit {visit_id} is in progress; add photos when it is done")
        uploads = [await read(f) for f in photos or []]
        if not uploads:
            raise refuse(["no photo uploaded (field 'photos')"], [])
        if bool(item_id) != bool(part_id):
            raise refuse(["give both itemId and partId to put the photos in a photo slot, or neither"], [])
        if item_id and item_id not in {i["id"] for i in state.result.items}:
            raise HTTPException(404, f"no item {item_id} in the checklist of visit {visit_id}")
        checked = await run_in_threadpool(lambda: [(n, d, *check_bytes(d, n or "photo")) for n, d in uploads])
        problems = [why for *_rest, why in checked if why]
        if problems:
            raise refuse(problems, [])
        existing = visits.photo_paths(state)
        known_digests = await run_in_threadpool(digests, existing)
        batch: dict[str, str] = {}
        for name, data, _fmt, _why in checked:
            digest = hashlib.sha256(data).hexdigest()
            if digest in known_digests:
                raise HTTPException(409, f"{name} is already in this visit as {known_digests[digest]}")
            if digest in batch:
                raise refuse([f"{batch[digest]} and {name} are the same photo; upload it once"], [])
            batch[digest] = name
        pairs = [(n, FORMAT_OF_SUFFIX.get(p.suffix.lower(), "jpeg")) for n, p in existing.items()]
        names = evidence_names([*pairs, *((re.split(r"[\\/]", name or "")[-1] or "photo", fmt)
                                          for name, _d, fmt, _w in checked)])[len(pairs):]
        folder = visits.root / visit_id / "added" / stamp()
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for new_name, (_name, data, _fmt, _why) in zip(names, checked, strict=True):
            (folder / new_name).write_bytes(data)
            paths.append(folder / new_name)
        # the slot intent is logged as an append and resolved on the current result inside the visit lock
        append = {"itemId": item_id, "partId": part_id, "files": names} if item_id else None
        try:
            out = await run_in_threadpool(refined, visit_id, [], paths, max_usd, item_id, append, author)
        except HTTPException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return {**out, "files": names}

    # ---------------------------------------------------------------------------------------------- voice notes

    def queue_voice_note(state, operation, *args) -> dict:
        try:
            result = operation(state, *args)
        except Busy:
            raise HTTPException(409, "This visit is already being updated. Wait and try again.") from None
        except NoResult:
            raise HTTPException(409, "Run the copilot for this visit before adding a site note.") from None
        except DuplicateNote:
            raise HTTPException(409, "This recording was already uploaded when the visit was created.") from None
        if result is None:
            raise HTTPException(404, "No such voice note in this visit.")
        return result

    @app.post("/api/visits/{visit_id}/voice-notes", status_code=202, response_model=NoteStatus)
    async def add_voice_note(visit_id: str, audio: Annotated[UploadFile, File()],
                             max_usd: Annotated[float | None, Form(alias="maxUsd", allow_inf_nan=False)] = None) -> dict:
        max_usd = note_spend_for(max_usd)
        state = with_result(visit_id)
        cap = min(file_cap, notes.NOTE_MAX_BYTES)
        data = await audio.read(cap + 1)
        if len(data) > cap:
            raise HTTPException(413, "The recording is too large. Record a shorter note.")
        try:
            suffix, duration = await run_in_threadpool(notes.validate_audio, audio.filename or "", data)
        except TranscriptionError as exc:
            raise HTTPException(422, str(exc)) from None
        return await run_in_threadpool(queue_voice_note, state, visits.add_note, suffix, data, duration, max_usd)

    @app.post("/api/visits/{visit_id}/text-notes", status_code=202, response_model=NoteStatus)
    def add_text_note(visit_id: str, body: TextNoteIn) -> dict:
        max_usd = note_spend_for(body.maxUsd)  # exactly like /voice-notes: no maxUsd = the server's note allowance
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "The message is empty.")
        return queue_voice_note(with_result(visit_id), visits.add_text_note, body.channel, text, max_usd,
                                body.submissionId)

    @app.get("/api/visits/{visit_id}/text-notes", response_model=list[NoteStatus])
    def list_text_notes(visit_id: str) -> list[dict]:
        return [n for n in visits.list_notes(known(visit_id)) if n.get("channel")]

    @app.get("/api/visits/{visit_id}/text-notes/{note_id}", response_model=NoteStatus)
    def text_note_status(visit_id: str, note_id: str) -> dict:
        note = visits.note_status(known(visit_id), note_id)
        if note is None or not note.get("channel"):
            raise HTTPException(404, "No such message in this visit.")
        return note

    @app.get("/api/visits/{visit_id}/voice-notes", response_model=list[NoteStatus])
    def list_voice_notes(visit_id: str) -> list[dict]:
        return visits.list_notes(known(visit_id))

    @app.get("/api/visits/{visit_id}/voice-notes/{note_id}", response_model=NoteStatus)
    def voice_note_status(visit_id: str, note_id: str) -> dict:
        note = visits.note_status(known(visit_id), note_id)
        if note is None:
            raise HTTPException(404, "No such voice note in this visit.")
        return note

    @app.post("/api/visits/{visit_id}/voice-notes/{note_id}/retry", status_code=202, response_model=NoteStatus)
    def retry_voice_note(visit_id: str, note_id: str, body: Annotated[NoteSpendIn | None, Body()] = None) -> dict:
        max_usd = note_spend_for(body.maxUsd if body else None)
        return queue_voice_note(with_result(visit_id), visits.retry_note, note_id, max_usd)

    @app.get("/api/visits/{visit_id}/voice-notes/{note_id}/audio")
    def voice_note_audio(visit_id: str, note_id: str) -> FileResponse:
        path = visits.note_audio(known(visit_id), note_id)
        if path is None or not path.is_file():
            raise HTTPException(404, "No such recording in this visit.")
        return FileResponse(path, filename=path.name, media_type="application/octet-stream",
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/visits/{visit_id}/voice-notes/{note_id}/transcript")
    def voice_note_transcript(visit_id: str, note_id: str) -> JSONResponse:
        state = known(visit_id, rebuild=False)
        if visits.note_status(state, note_id) is None:
            raise HTTPException(404, "No such voice note in this visit.")
        path = visits.note_folder(state, note_id) / "transcript.json"
        if not path.is_file():
            raise HTTPException(404, "This note has not been transcribed yet.")
        transcript = notes.VoiceNoteTranscript.model_validate_json(path.read_bytes())
        return JSONResponse(transcript.model_dump(by_alias=True, exclude_none=True),
                            headers={"Cache-Control": "private, no-store"})

    return app


app = create_app()
