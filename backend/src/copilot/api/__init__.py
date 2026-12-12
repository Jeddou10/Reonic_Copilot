"""FastAPI app used by the frontend (task A5, PR 1). Design and failure modes: docs/research/api.md.

Start it from backend/ as ONE process (no `--workers`: each worker would have its own memory and its own run thread):

    uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000

| Method, path | What | Errors |
|---|---|---|
| GET  /api/health | `{ok, pipelineVersion, mode, cacheDir, spendAllowedUsd}` | |
| POST /api/visits | multipart: `visitId`, `meta` (JSON object text), `photos` (files), `transcript` (file) or `transcriptText` (JSON text), `checklist` (file; default the example checklist, with a warning), `voiceNotes` (files) -> 201 VisitSummary | 422 every problem at once, 409 id taken, 413 too large |
| POST /api/visits/from-testcase/{caseId}?visitId= | a test case's visit.json (data/testcases/<caseId>) -> 201 VisitSummary | 404, 409, 422 |
| GET  /api/visits | every VisitSummary (also visits on disk from before a restart: status `stored`) | |
| GET  /api/visits/{id} | VisitSummary: status created / queued / running / done / failed, error, warnings, latest run | 404 |
| POST /api/visits/{id}/run?wait=false | JSON `{maxUsd: 0, mode}` -> 202 `{visitId, status}`; with `wait=true` 200 VisitSummary when the run ended | 404, 409 run queued or running, 403 spending is off, 422 maxUsd above the switch |
| GET  /api/visits/{id}/result | `{visitId, status, filled: FilledChecklist, run: RunSummary, costSafety}` | 404, 409 no result yet |
| GET  /api/visits/{id}/photos/{name} | the photo bytes, only for a photo name of this visit | 404 |

Errors are FastAPI's `{"detail": ...}`: a message, or `{"problems": [...], "warnings": [...]}` for a refused upload.

**Cost safety.** Every run defaults to `maxUsd = 0` (cached model answers only; an uncached call is refused and the
result says what was not analysed). Spending needs the operator switch `COPILOT_API_MAX_USD` in `.env` (default 0:
a request with `maxUsd > 0` gets 403) and a per-request `maxUsd` not above it (else 422). The LLM wrapper's global
budget still applies underneath, and runs never overlap (one worker thread). Every result carries `costSafety`.

**State.** In memory per visit (the latest PipelineResult, which refine needs), plus `out/visits/<id>/visit.json`
on disk; after a restart a visit that had a result is rebuilt by a cache-only rerun ($0) when first touched
(copilot.api.state). PR 2 adds PATCH item and POST photos through copilot.refine.

Tests build the app with `create_app(out_root=tmp, mode="offline")` or an injected `run_fn`: never a model call.
"""
from __future__ import annotations

import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from copilot.api.schemas import RunIn
from copilot.api.state import Busy, RunFn, Visits, stamp
from copilot.config import REPO_ROOT, settings
from copilot.ingest import from_uploads, load_visit_json, slug_visit_id

EXAMPLE_CHECKLIST = settings.data_raw / "checklist" / "checklist.example.en.json"
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MB = 1024 * 1024


def _run_visit(visit, *, mode, max_usd, out_root):
    from copilot.pipeline import run_visit

    return run_visit(visit, mode=mode, max_usd=max_usd, out_root=out_root)


def create_app(*, out_root: Path | None = None, mode: str = "cascade", run_fn: RunFn | None = None,
               spend_allowed_usd: float | None = None, cors_origins: list[str] | None = None,
               max_file_mb: float | None = None, max_upload_mb: float | None = None,
               default_checklist: Path | None = EXAMPLE_CHECKLIST, testcases: Path | None = None) -> FastAPI:
    """The API app. Every argument defaults to the settings (.env); tests pass `out_root=tmp_path` and
    `mode="offline"` or a fake `run_fn(visit, *, mode, max_usd, out_root)`."""
    out_root = Path(out_root) if out_root is not None else REPO_ROOT / "out"
    spend = settings.copilot_api_max_usd if spend_allowed_usd is None else spend_allowed_usd
    file_cap = int((max_file_mb or settings.copilot_api_max_file_mb) * MB)
    testcases = Path(testcases) if testcases is not None else settings.testcases
    visits = Visits(out_root / "visits", out_root / "runs", run_fn or _run_visit, mode)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        visits.close()

    app = FastAPI(title="Reonic Site Visit Copilot API", lifespan=lifespan,
                  max_body_size=int((max_upload_mb or settings.copilot_api_max_upload_mb) * MB))
    app.state.visits = visits
    app.add_middleware(CORSMiddleware, allow_origins=cors_origins or settings.api_cors_origins,
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type"],
                       allow_credentials=False)

    def known(visit_id: str, *, rebuild: bool = True):
        state = visits.get(visit_id, rebuild=rebuild)
        if state is None:
            raise HTTPException(404, f"unknown visit {visit_id}")
        return state

    def refuse(problems: list[str], warnings: list[str]) -> HTTPException:
        return HTTPException(422, {"problems": problems, "warnings": warnings})

    # ---------------------------------------------------------------------------------------------- health

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        from copilot.pipeline import PIPELINE_VERSION

        return {"ok": True, "pipelineVersion": PIPELINE_VERSION, "mode": mode,
                "cacheDir": settings.copilot_cache_dir.is_dir(), "spendAllowedUsd": spend}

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
        problems += visit.problems()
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

    # ---------------------------------------------------------------------------------------------- run

    @app.post("/api/visits/{visit_id}/run", status_code=202)
    def run(visit_id: str, response: Response, body: Annotated[RunIn | None, Body()] = None,
            wait: bool = False) -> dict[str, Any]:
        body = body or RunIn()
        if body.maxUsd > 0 and spend <= 0:
            raise HTTPException(403, "spending is off on this server: runs use cached answers only (maxUsd 0). "
                                     "To allow spend set COPILOT_API_MAX_USD in .env (ask the team first)")
        if body.maxUsd > spend:
            raise HTTPException(422, f"maxUsd {body.maxUsd} is above the allowed {spend} (COPILOT_API_MAX_USD)")
        state = known(visit_id, rebuild=False)  # a run replaces the rebuild after a restart
        if state.visit is None:
            raise HTTPException(409, f"visit {visit_id} cannot run: {state.error}")
        run_mode = "offline" if mode == "offline" else (body.mode or mode)
        try:
            job = visits.start(visit_id, max_usd=body.maxUsd, mode=run_mode)
        except Busy:
            raise HTTPException(409, f"a run of visit {visit_id} is already in progress") from None
        if wait:
            job.result()
            response.status_code = 200
            return visits.summary(state)
        return {"visitId": visit_id, "status": state.status}

    @app.get("/api/visits/{visit_id}/result")
    def result(visit_id: str) -> dict[str, Any]:
        state = known(visit_id)
        with visits.lock:  # one snapshot: `filled` and `run` come from the same finished run
            summary, res = visits.summary(state), state.result
        if summary["run"] is None:
            raise HTTPException(409, {"message": "no result yet: run the visit first", "status": state.status,
                                      "error": state.error})
        return {"visitId": visit_id, "status": state.status, "filled": res.filled, "run": summary["run"],
                "costSafety": summary["run"]["costSafety"]}

    # ---------------------------------------------------------------------------------------------- photos

    @app.get("/api/visits/{visit_id}/photos/{name}")
    def photo(visit_id: str, name: str) -> FileResponse:
        state = known(visit_id)
        path = next((p for p in (state.visit.photos if state.visit else []) if p.name == name), None)
        if path is None or not path.is_file():
            raise HTTPException(404, f"no photo {name} in visit {visit_id}")
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                            headers={"X-Content-Type-Options": "nosniff"})

    return app


app = create_app()
