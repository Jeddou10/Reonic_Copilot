"""The API's visits: what is in memory (the VisitInput and the latest PipelineResult per visit), what is on disk
(`out/visits/<id>/visit.json`, a manifest in the `load_visit_json` format with absolute paths plus `meta`,
`warnings` and `latestRun`), and the one worker thread that runs the pipeline.

- **One run at a time.** All runs share one `ThreadPoolExecutor(max_workers=1)`: runs queue (`queued`, then
  `running`) and never overlap, so two paid runs can never add up past their caps. A run is `done` or `failed` at the
  end, never left `running` (`try/finally`).
- **Restart.** A new process lists every manifest on disk as `stored`. The first request that touches a stored visit
  loads it again with `load_visit_json` (the uploaded files are used in place) and, when it had a result, reruns it
  cache only (`maxUsd 0`, $0, about 2 s on c-001) with the status visible (`queued`, `running`, `done`). An answer the
  LLM cache never stored (a call refused at the time) is still missing after the rebuild, the same as before.
- **Planner edits and added photos (refine, `apply`).** They work on the in-memory `PipelineResult` through
  `copilot.refine.refine`, serialised per visit by `VisitState.lock`, refused while a run is queued or running (and a
  run is refused while an edit is in progress). An accepted call is appended to `out/visits/<id>/edits.jsonl` (the
  edit dicts, the added photo paths, `maxUsd`); every later run (a new run or the rebuild after a restart) replays
  the log on top of the pipeline result, so the planner's answers and photos are never lost. A rejected call changes
  nothing and is not logged.
Single process only: start uvicorn without `--workers` (each worker would have its own memory and worker thread).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from copilot.api.schemas import rel, run_summary
from copilot.ingest import VisitInput, load_visit_json

log = logging.getLogger("copilot.api")

RunFn = Callable[..., Any]
"""`run_fn(visit, *, mode, max_usd, out_root) -> PipelineResult` (copilot.pipeline.run_visit; tests inject a fake)."""
RefineFn = Callable[..., Any]
"""`refine_fn(prev, edits, new_photos, *, mode, max_usd, out_root) -> (PipelineResult, RefineReport)`."""
ACTIVE = ("queued", "running")


class Busy(Exception):
    """A run of this visit is already queued or running (or, for a run, an edit is in progress)."""


class NoResult(Exception):
    """The visit has no result to edit yet."""


def carry_run_info(prev_run: dict, new_run: dict, max_usd: float) -> dict:
    """A refined run.json for cost safety: the spend allowed for THIS call, and the transcript state of the pipeline
    run underneath (refine marks transcript facts `reused`, which would hide a transcript refused at run time)."""
    base = prev_run.get("baseTranscriptStage") or next(
        (st for st in prev_run.get("stages", []) if st.get("stage") == "transcript_facts"), None)
    return {**new_run, "maxUsd": max_usd, "baseTranscriptStage": base}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def write_json(path: Path, data: Any) -> None:
    """Write a temp file, then rename it over the target, so a reader never sees half a manifest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class VisitState:
    visit_id: str
    manifest: dict
    """The content of out/visits/<id>/visit.json."""
    visit: VisitInput | None = None
    """None while the visit is only known from disk (status `stored`)."""
    status: str = "created"
    """created | queued | running | done | failed | stored (on disk after a restart, not loaded yet)."""
    error: str | None = None
    result: Any = None
    """The latest PipelineResult (kept while a new run is queued, replaced when it is done)."""
    run_dir: str | None = None
    rebuilt: bool = False
    """The result was rebuilt after a restart (a cache-only rerun), not made by a run request."""
    job: Future | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    """Serialises refine calls (edits, added photos) on this visit."""
    added: list[Path] = field(default_factory=list)
    """Photos added after the visit was created (also listed in edits.jsonl)."""
    edits: int = 0
    """Accepted refine calls in edits.jsonl."""
    queued_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class Visits:
    """All visits of one API process. `root` = out/visits, `runs_dir` = where runs save their outputs."""

    def __init__(self, root: Path, runs_dir: Path, run_fn: RunFn, mode: str, refine_fn: RefineFn | None = None):
        self.root, self.runs_dir, self.run_fn, self.mode = Path(root), Path(runs_dir), run_fn, mode
        self.refine_fn = refine_fn
        self._lock = threading.RLock()
        self.lock = self._lock  # results are swapped under it; readers take one snapshot
        self._visits: dict[str, VisitState] = {}
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="copilot-run")
        self._scan()

    # -------------------------------------------------------------------------------------------- registry

    def _scan(self) -> None:
        for path in sorted(self.root.glob("*/visit.json")):
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                log.warning("skipping %s: %s", path, exc)
                continue
            if isinstance(manifest, dict) and manifest.get("visitId") == path.parent.name:
                state = VisitState(path.parent.name, manifest, status="stored")
                state.edits = len(self.edit_log(state.visit_id))
                self._visits[path.parent.name] = state

    def exists(self, visit_id: str) -> bool:
        with self._lock:
            return visit_id in self._visits or (self.root / visit_id / "visit.json").exists()

    def add(self, visit: VisitInput, *, meta: dict, source: str) -> VisitState | None:
        """Register a loaded visit and write its manifest; None when the id is taken (the caller answers 409).
        The checklist is saved next to the manifest, so a rebuild reads the same checklist whatever was uploaded."""
        vid = visit.visit_id
        folder = self.root / vid
        with self._lock:
            if self.exists(vid):
                return None
            write_json(folder / "checklist.json", visit.checklist)
            notes: list[Any] = [str(p.resolve()) for p in visit.raw_voice_notes]
            notes += [{"audio": str(a.resolve()), "transcript": str(s.resolve())} for a, s in visit.voice_notes.items()]
            manifest = {
                "visitId": vid, "source": source, "createdAt": now(), "meta": meta,
                "checklist": str((folder / "checklist.json").resolve()),
                "transcript": str(visit.transcript.resolve()) if visit.transcript else None,
                "photos": [str(p.resolve()) for p in visit.photos], "voiceNotes": notes,
                "warnings": visit.warnings, "photoSources": visit.photo_sources, "latestRun": None,
            }
            write_json(folder / "visit.json", manifest)
            state = VisitState(vid, manifest, visit=visit)
            self._visits[vid] = state
            return state

    def all(self) -> list[VisitState]:
        with self._lock:
            return sorted(self._visits.values(), key=lambda s: (s.manifest.get("createdAt") or "", s.visit_id))

    def get(self, visit_id: str, *, rebuild: bool = True) -> VisitState | None:
        """The visit, loaded again from disk when it is `stored`; with `rebuild` a visit that had a result is rerun
        cache only. None when unknown."""
        with self._lock:
            state = self._visits.get(visit_id)
            if state is not None and state.status == "stored":
                self._restore(state, rebuild=rebuild)
            return state

    def _restore(self, state: VisitState, *, rebuild: bool) -> None:
        m = state.manifest
        visit = load_visit_json(self.root / state.visit_id / "visit.json",
                                inputs_dir=self.root / state.visit_id / "inputs" / f"restore-{stamp()}")
        problems = visit.problems()
        if problems:
            state.status, state.error = "failed", "cannot load this visit again after a restart: " + "; ".join(problems)
            return
        visit.warnings = list(dict.fromkeys([*m.get("warnings", []), *visit.warnings]))
        visit.photo_sources = {**m.get("photoSources", {}), **visit.photo_sources}
        state.visit, state.status = visit, "created"
        lines = self.edit_log(state.visit_id)
        state.added = [Path(p) for line in lines for p in line.get("photos", [])]
        state.edits = len(lines)
        latest = m.get("latestRun")
        if latest:
            state.run_dir = latest.get("runDir")
            if rebuild:
                mode = "offline" if self.mode == "offline" else (latest.get("mode") or self.mode)
                self._submit(state, 0.0, mode, rebuild=True)  # same mode as the original run: same cache keys

    # -------------------------------------------------------------------------------------------- runs

    def start(self, visit_id: str, *, max_usd: float, mode: str) -> Future:
        """Queue a run on the worker thread. Raises Busy when this visit already has one queued or running."""
        with self._lock:
            state = self._visits[visit_id]
            if state.status in ACTIVE or state.lock.locked():
                raise Busy(visit_id)
            return self._submit(state, max_usd, mode, rebuild=False)

    def _submit(self, state: VisitState, max_usd: float, mode: str, *, rebuild: bool) -> Future:
        state.status, state.error, state.queued_at = "queued", None, now()
        state.started_at = state.finished_at = None
        state.job = self._pool.submit(self._job, state, max_usd, mode, rebuild)
        return state.job

    def _job(self, state: VisitState, max_usd: float, mode: str, rebuild: bool) -> None:
        with self._lock:
            state.status, state.started_at = "running", now()
        try:
            # a rebuild saves no new run folder: the original run's folder is still on disk
            result = self.run_fn(state.visit, mode=mode, max_usd=max_usd, out_root=None if rebuild else self.runs_dir)
            run_dir = state.run_dir if rebuild else rel(result.run_dir)
            result = self._replay(state, result, max_usd, mode)
            with self._lock:
                state.result, state.run_dir, state.rebuilt, state.status = result, run_dir, rebuild, "done"
            if not rebuild:
                self._save_latest(state, run_dir, max_usd, mode)
        except Exception as exc:  # any pipeline error ends the job as failed, never stuck at running
            log.exception("run of visit %s failed", state.visit_id)
            with self._lock:
                state.status, state.error = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            with self._lock:
                if state.status == "running":
                    state.status, state.error = "failed", "the run stopped unexpectedly"
                state.finished_at = now()

    def _save_latest(self, state: VisitState, run_dir: str | None, max_usd: float, mode: str) -> None:
        latest = {"runDir": run_dir, "finishedAt": now(), "maxUsd": max_usd, "mode": mode}
        manifest = {**state.manifest, "latestRun": latest}
        try:
            write_json(self.root / state.visit_id / "visit.json", manifest)
        except OSError:
            log.exception("cannot save the manifest of visit %s; its result is kept in memory only", state.visit_id)
            return
        state.manifest = manifest

    # -------------------------------------------------------------------------------------------- edits

    def edit_log(self, visit_id: str) -> list[dict]:
        path = self.root / visit_id / "edits.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _replay(self, state: VisitState, result: Any, max_usd: float, mode: str) -> Any:
        """The logged edits and photos applied again on a fresh pipeline result (in the worker thread)."""
        from copilot.refine import Edit

        lines = self.edit_log(state.visit_id)
        if not lines or self.refine_fn is None:
            return result
        problems: list[str] = []
        for n, line in enumerate(lines, 1):
            edits = [Edit.from_dict(d) for d in line.get("edits", [])]
            new, report = self.refine_fn(result, edits, [Path(p) for p in line.get("photos", [])], mode=mode,
                                         max_usd=max_usd, out_root=None)
            problems += [f"edit {n} of item {r['itemId']}: {r['reason']}" for r in report.rejected]
            problems += [f"edit {n}, photo {r['file']}: {r['reason']}" for r in report.rejected_photos]
            new.run = carry_run_info(result.run, new.run, max_usd)
            result = new
        if problems:
            result.run = {**result.run, "warnings": [*result.run.get("warnings", []),
                                                     *(f"Planner edit replay: {p}" for p in problems)]}
        return result

    def apply(self, visit_id: str, edits: list[Any], photos: list[Path], *, max_usd: float, mode: str,
              log_edits: list[dict]) -> tuple[Any, Any]:
        """Refine the visit's result with planner edits and new photos. Returns (new result or None when anything was
        rejected, report). Serialised per visit; raises Busy while a run is queued or running, NoResult before the
        first result. An accepted call is logged to edits.jsonl and replaces the in-memory result."""
        with self._lock:
            state = self._visits[visit_id]
        with state.lock:
            with self._lock:
                if state.status in ACTIVE:
                    raise Busy(visit_id)
                if state.result is None:
                    raise NoResult(visit_id)
                prev = state.result
            new, report = self.refine_fn(prev, edits, photos, mode=mode, max_usd=max_usd, out_root=self.runs_dir)
            if report.rejected or report.rejected_photos:
                return None, report
            new.run = carry_run_info(prev.run, new.run, max_usd)
            line = {"at": now(), "edits": log_edits, "photos": [str(p.resolve()) for p in photos], "maxUsd": max_usd}
            path = self.root / visit_id / "edits.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
            with self._lock:
                state.result, state.added, state.edits = new, [*state.added, *photos], state.edits + 1
                state.run_dir = rel(new.run_dir) or state.run_dir
            return new, report

    def photo_paths(self, state: VisitState) -> dict[str, Path]:
        """Every photo of the visit by evidence name: the uploaded ones and the ones added later."""
        with self._lock:
            base = list(state.visit.photos) if state.visit else []
            return {p.name: p for p in [*base, *state.added]}

    def wait(self, visit_id: str, timeout: float | None = None) -> None:
        """Block until the visit's current job (run or rebuild) has ended (tests and scripts)."""
        with self._lock:
            state = self._visits.get(visit_id)
            job = state.job if state is not None else None
        if job is not None:
            job.result(timeout)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # -------------------------------------------------------------------------------------------- JSON

    def summary(self, state: VisitState) -> dict[str, Any]:
        """VisitSummary: the polling answer. `run` is the latest finished run (null before the first one)."""
        with self._lock:
            m = state.manifest
            photos = [p.name for p in state.visit.photos] if state.visit else [Path(p).name for p in m.get("photos", [])]
            photos += [p.name for p in state.added]
            notes = [Path(n["audio"] if isinstance(n, dict) else n).name for n in m.get("voiceNotes", [])]
            res = state.result
            return {
                "visitId": state.visit_id, "status": state.status, "error": state.error, "source": m.get("source"),
                "meta": m.get("meta") or {}, "createdAt": m.get("createdAt"), "queuedAt": state.queued_at,
                "startedAt": state.started_at, "finishedAt": state.finished_at, "photos": photos,
                "hasTranscript": bool(m.get("transcript")), "voiceNotes": notes, "warnings": m.get("warnings", []),
                "edits": state.edits,
                "run": run_summary(res.filled, res.run, state.run_dir, rebuilt=state.rebuilt) if res is not None else None,
            }
