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
  run is refused while an edit is in progress). Edits use the mode of the visit's latest run (same cache keys). An
  accepted call is appended to `out/visits/<id>/edits.jsonl` (the edit dicts, the added photo paths, a photo-slot
  `append` intent, `maxUsd`); every later run (a new run or the rebuild after a restart) replays the log on top of the
  pipeline result, so the planner's answers and photos are never lost. Replays share the run's `maxUsd` (each line
  gets what is left) and their calls and spend are added to the run's `llm` block. An unreadable log line is skipped
  with a warning. A rejected call changes nothing and is not logged.
- **Inputs added later (`add_inputs`).** A visit may be created with nothing to analyse; photos, a transcript and voice
  notes added later are merged into the in-memory VisitInput and written into the manifest (so the restart rebuild
  loads them), then a run is queued exactly like `start` (edits.jsonl replayed after it).
Single process only: start uvicorn without `--workers` (each worker would have its own memory and worker thread).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from copilot.api import notes
from copilot.api.schemas import rel, run_summary
from copilot.config import REPO_ROOT
from copilot.ingest import VisitInput, load_visit_json

log = logging.getLogger("copilot.api")

RunFn = Callable[..., Any]
"""`run_fn(visit, *, mode, max_usd, out_root) -> PipelineResult` (copilot.pipeline.run_visit; tests inject a fake)."""
RefineFn = Callable[..., Any]
"""`refine_fn(prev, edits, new_photos, *, mode, max_usd, out_root) -> (PipelineResult, RefineReport)`."""
ACTIVE = ("queued", "running")
NOTE_ACTIVE = ("queued", "transcribing", "analysing")


class Busy(Exception):
    """A run of this visit is already queued or running (or, for a run, an edit is in progress)."""


class NoResult(Exception):
    """The visit has no result to edit yet."""


class NameTaken(Busy):
    """A file name of an /inputs upload was taken by a request that finished in between (retry the upload)."""


class HasTranscript(Exception):
    """The visit already has a transcript; a second one is refused."""


class DuplicateNote(Exception):
    """This recording was already included when the visit was created."""


NO_PHOTOS_WARNING = "no photos: every photo item of the checklist will be missing"


def resolve_append(result: Any, append: dict, author: str) -> dict:
    """A photo-slot append intent (`{itemId, partId, files}`) as a refine Image edit on THIS result: the slot's current
    files plus the new ones. refine can only set a whole slot list, so the photos already in the slot are set by the
    planner too (dropping them would hide photos the planner saw in that slot); resolving it on the current result,
    also on replay, keeps whatever a later run placed there."""
    item = (result.filled.get("items") or {}).get(append["itemId"]) or {}
    slots = (item.get("value") or {}).get("slots")
    current = slots.get(append["partId"], []) if isinstance(slots, dict) else []
    files = list(dict.fromkeys([*current, *append["files"]]))
    return {"itemId": append["itemId"], "author": author, "value": {"slots": {append["partId"]: files}},
            "status": "filled", "note": None}


def add_llm(total: dict | None, more: dict | None) -> dict:
    """Two run.json `llm` blocks added up (a run and the refine replays on top of it)."""
    a, b = total or {}, more or {}
    return {"calls": a.get("calls", 0) + b.get("calls", 0), "cacheHits": a.get("cacheHits", 0) + b.get("cacheHits", 0),
            "newSpendUsd": round(a.get("newSpendUsd", 0.0) + b.get("newSpendUsd", 0.0), 4)}


def carry_run_info(prev_run: dict, new_run: dict, max_usd: float | None) -> dict:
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
    needs_rebuild: bool = False
    """Loaded again after a restart without its rebuild (it had a result): the next `get(rebuild=True)` queues it."""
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
    active_note: str | None = None


class Visits:
    """All visits of one API process. `root` = out/visits, `runs_dir` = where runs save their outputs."""

    def __init__(self, root: Path, runs_dir: Path, run_fn: RunFn, mode: str, refine_fn: RefineFn | None = None):
        self.root, self.runs_dir, self.run_fn, self.mode = Path(root), Path(runs_dir), run_fn, mode
        self.refine_fn = refine_fn
        self._lock = threading.RLock()
        self.lock = self._lock  # results are swapped under it; readers take one snapshot
        self._model_lock = threading.Lock()  # all API operations sharing the model budget and cost ledger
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
                state.edits = len(self.edit_log(state.visit_id)[0])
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
        cache only (also when an earlier load skipped that rebuild). None when unknown."""
        with self._lock:
            state = self._visits.get(visit_id)
            if state is not None and state.status == "stored":
                self._restore(state, rebuild=rebuild)
            elif (state is not None and rebuild and state.needs_rebuild and state.result is None
                  and state.status not in ACTIVE and not state.lock.locked() and state.visit is not None):
                self._submit(state, 0.0, self._rebuild_mode(state), rebuild=True)
            return state

    def peek(self, visit_id: str) -> VisitState | None:
        """The registry entry as it is: never loads, restores or rebuilds (a `stored` visit stays `stored`)."""
        with self._lock:
            return self._visits.get(visit_id)

    def has_transcript(self, state: VisitState) -> bool:
        with self._lock:
            return state.visit.transcript is not None if state.visit else bool(state.manifest.get("transcript"))

    def _rebuild_mode(self, state: VisitState) -> str:
        """The mode of the original run (same cache keys); an offline server stays offline."""
        latest = state.manifest.get("latestRun") or {}
        return "offline" if self.mode == "offline" else (latest.get("mode") or self.mode)

    def _restore(self, state: VisitState, *, rebuild: bool) -> None:
        m = state.manifest
        visit = load_visit_json(self.root / state.visit_id / "visit.json",
                                inputs_dir=self.root / state.visit_id / "inputs" / f"restore-{stamp()}")
        problems = visit.problems(allow_empty=True)  # created empty, files not added yet: still a usable visit
        if problems:
            state.status, state.error = "failed", "cannot load this visit again after a restart: " + "; ".join(problems)
            return
        visit.warnings = list(dict.fromkeys([*m.get("warnings", []), *visit.warnings]))
        visit.photo_sources = {**m.get("photoSources", {}), **visit.photo_sources}
        state.visit, state.status = visit, "created"
        lines, _bad = self.edit_log(state.visit_id)
        state.added = [Path(p) for line in lines for p in line.get("photos", []) if isinstance(p, str)]
        state.edits = len(lines)
        latest = m.get("latestRun")
        if latest:
            state.run_dir = latest.get("runDir")
            if rebuild:
                self._submit(state, 0.0, self._rebuild_mode(state), rebuild=True)
            else:  # a run request replaces it; anything else (a refused upload) leaves it for the next get()
                state.needs_rebuild = True

    # -------------------------------------------------------------------------------------------- runs

    def start(self, visit_id: str, *, max_usd: float | None, mode: str) -> Future:
        """Queue a run on the worker thread. Raises Busy when this visit already has one queued or running."""
        with self._lock:
            state = self._visits[visit_id]
            if state.status in ACTIVE or state.active_note or state.lock.locked():
                raise Busy(visit_id)
            return self._submit(state, max_usd, mode, rebuild=False)

    def add_inputs(self, visit_id: str, *, photos: list[Path], transcript: Path | None, voice_notes: list[Path],
                   warnings: list[str], sources: dict[str, str], author: str, max_usd: float | None, mode: str) -> Future:
        """Add files (already written under out/visits/<id>/inputs/) to the visit, save the manifest and queue a run,
        all under the registry lock. Raises Busy while a run is queued or running or an edit is in progress,
        HasTranscript when a transcript is given and the visit has one."""
        with self._lock:
            state = self._visits[visit_id]
            if state.status in ACTIVE or state.lock.locked():
                raise Busy(visit_id)
            old = state.visit
            if transcript is not None and old.transcript is not None:
                raise HasTranscript(visit_id)
            # names were chosen outside this lock: a /photos call that finished in between may have taken one
            taken = {n.casefold() for n in [*self.photo_paths(state), *self.voice_note_paths(state)]}
            clash = [p.name for p in [*photos, *voice_notes] if p.name.casefold() in taken]
            if clash:
                raise NameTaken(", ".join(clash))
            kept = [w for w in old.warnings if not (photos and w == NO_PHOTOS_WARNING)]
            visit = replace(old, photos=[*old.photos, *photos], transcript=transcript or old.transcript,
                            raw_voice_notes=[*old.raw_voice_notes, *voice_notes],
                            photo_sources={**old.photo_sources, **sources},
                            warnings=list(dict.fromkeys([*kept, *warnings])))
            m = state.manifest
            manifest = {**m, "photos": [*m.get("photos", []), *(str(p.resolve()) for p in photos)],
                        "transcript": str(transcript.resolve()) if transcript is not None else m.get("transcript"),
                        "voiceNotes": [*m.get("voiceNotes", []), *(str(p.resolve()) for p in voice_notes)],
                        "warnings": visit.warnings, "photoSources": visit.photo_sources,
                        "inputsAdded": [*m.get("inputsAdded", []), {
                            "at": now(), "author": author, "photos": [p.name for p in photos],
                            "transcript": transcript.name if transcript is not None else None,
                            "voiceNotes": [p.name for p in voice_notes]}]}
            write_json(self.root / visit_id / "visit.json", manifest)
            state.visit, state.manifest = visit, manifest
            return self._submit(state, max_usd, mode, rebuild=False)

    def voice_note_paths(self, state: VisitState) -> dict[str, Path]:
        """Every voice note of the visit (the recordings) by file name."""
        with self._lock:
            v = state.visit
            return {p.name: p for p in [*v.voice_notes, *v.raw_voice_notes]} if v else {}

    def _submit(self, state: VisitState, max_usd: float | None, mode: str, *, rebuild: bool) -> Future:
        state.status, state.error, state.queued_at = "queued", None, now()
        state.needs_rebuild = False  # any run (or the rebuild itself) brings the result back
        state.started_at = state.finished_at = None
        state.job = self._pool.submit(self._job, state, max_usd, mode, rebuild)
        return state.job

    def _job(self, state: VisitState, max_usd: float | None, mode: str, rebuild: bool) -> None:
        with self._lock:
            state.status, state.started_at = "running", now()
        try:
            # a rebuild saves no new run folder: the original run's folder is still on disk
            with self._model_lock:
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

    def _save_latest(self, state: VisitState, run_dir: str | None, max_usd: float | None, mode: str) -> None:
        latest = {"runDir": run_dir, "finishedAt": now(), "maxUsd": max_usd, "mode": mode}
        manifest = {**state.manifest, "latestRun": latest}
        try:
            write_json(self.root / state.visit_id / "visit.json", manifest)
        except OSError:
            log.exception("cannot save the manifest of visit %s; its result is kept in memory only", state.visit_id)
            return
        state.manifest = manifest

    # -------------------------------------------------------------------------------------------- edits

    def edit_log(self, visit_id: str) -> tuple[list[dict], list[int]]:
        """(readable lines, numbers of unreadable lines). A cut-off or corrupt line is skipped, never fatal."""
        path = self.root / visit_id / "edits.jsonl"
        try:
            text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
        except OSError as exc:
            log.warning("cannot read %s: %s", path, exc)
            return [], [0]
        lines, bad = [], []
        for n, raw in enumerate(text.splitlines(), 1):
            if not raw.strip():
                continue
            try:
                line = json.loads(raw)
            except ValueError:
                line = None
            if isinstance(line, dict) and isinstance(line.get("edits", []), list) \
                    and isinstance(line.get("photos", []), list):
                lines.append(line)
            else:
                log.warning("visit %s: edits.jsonl line %d is unreadable; skipped", visit_id, n)
                bad.append(n)
        return lines, bad

    def _log_edit(self, visit_id: str, line: dict) -> None:
        """Append one line; a file cut off mid-line (a crash while writing) gets its line ended first."""
        path = self.root / visit_id / "edits.jsonl"
        ends_open = path.exists() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
        with path.open("a", encoding="utf-8") as f:
            f.write(("\n" if ends_open else "") + json.dumps(line, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def edit_mode(self, result: Any) -> str:
        """Edits use the mode of the visit's latest run (its cache keys); an offline server stays offline."""
        return "offline" if self.mode == "offline" else (result.run.get("mode") or self.mode)

    def _replay(self, state: VisitState, result: Any, max_usd: float | None, mode: str) -> Any:
        """The logged edits and photos applied again on a fresh pipeline result (in the worker thread)."""
        from copilot.refine import Edit

        lines, bad = self.edit_log(state.visit_id)
        if (not lines and not bad) or self.refine_fn is None:
            return result
        problems = [f"line {n} of edits.jsonl is unreadable and was skipped" for n in bad]
        llm = dict(result.run.get("llm") or {})  # the run's own calls; each replay adds its own
        for n, line in enumerate(lines, 1):
            if note_id := line.get("voiceNoteId"):
                memo = notes.read_memo(self.note_folder(state, note_id), note_id)
                new, _ = self.refine_fn(result, [], [], mode=mode, memo=memo, max_usd=0.0, out_root=None)
                if new.run.get("contractErrors"):
                    raise ValueError("Could not rebuild the saved voice note evidence")
                new.run = carry_run_info(result.run, new.run, max_usd)
                result = new
                continue
            photos = [Path(p) for p in line.get("photos", []) if isinstance(p, str)]
            gone = {p.name for p in photos if not p.is_file()}
            dicts = [d for d in line.get("edits", []) if isinstance(d, dict)]
            append = line.get("append")
            if isinstance(append, dict) and isinstance(append.get("files"), list):
                files = [f for f in append["files"] if f not in gone]  # a lost photo is reported once, below
                if files:
                    dicts.append(resolve_append(result, {**append, "files": files}, line.get("author") or "Planner"))
            # all replays share the run's maxUsd (None: open, only the budget guards)
            remaining = None if max_usd is None else max(0.0, max_usd - llm.get("newSpendUsd", 0.0))
            new, report = self.refine_fn(result, [Edit.from_dict({**d, "at": line.get("at")}) for d in dicts], photos, mode=mode,
                                         max_usd=remaining, out_root=None)
            problems += [f"edit {n} of item {r['itemId']}: {r['reason']}" for r in report.rejected]
            problems += [f"edit {n}, photo {r['file']}: {r['reason']}" for r in report.rejected_photos]
            llm = add_llm(llm, new.run.get("llm"))
            new.run = carry_run_info(result.run, new.run, max_usd)
            result = new
        result.run = {**result.run, "llm": llm}
        if problems:
            result.run = {**result.run, "warnings": [*result.run.get("warnings", []),
                                                     *(f"Planner edit replay: {p}" for p in problems)]}
        return result

    def apply(self, visit_id: str, edits: list[dict], photos: list[Path], *, max_usd: float | None,
              append: dict | None = None, author: str = "Planner") -> tuple[Any, Any, dict | None]:
        """Refine the visit's result with planner edits (Edit dicts), new photos and an optional photo-slot `append`
        intent (resolved here, on the current result, inside the visit lock). Returns (new result or None when
        anything was rejected, report, a summary snapshot taken with the new result). Serialised per visit; raises
        Busy while a run is queued or running, NoResult before the first result. An accepted call is logged to
        edits.jsonl and replaces the in-memory result."""
        from copilot.refine import Edit

        with self._lock:
            state = self._visits[visit_id]
        with state.lock:
            with self._lock:
                if state.status in ACTIVE or state.active_note:
                    raise Busy(visit_id)
                if state.result is None:
                    raise NoResult(visit_id)
                prev = state.result
            dicts = [*edits, *([resolve_append(prev, append, author)] if append else [])]
            at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            with self._model_lock:
                new, report = self.refine_fn(prev, [Edit.from_dict({**d, "at": at}) for d in dicts], photos, mode=self.edit_mode(prev),
                                             max_usd=max_usd, out_root=self.runs_dir)
            if report.rejected or report.rejected_photos:
                return None, report, None
            new.run = carry_run_info(prev.run, new.run, max_usd)
            line = {"at": at, "edits": edits, "photos": [str(p.resolve()) for p in photos], "maxUsd": max_usd,
                    **({"append": append, "author": author} if append else {})}
            self._log_edit(visit_id, line)
            with self._lock:
                state.result, state.added, state.edits = new, [*state.added, *photos], state.edits + 1
                state.run_dir = rel(new.run_dir) or state.run_dir
                return new, report, self.summary(state)

    # -------------------------------------------------------------------------------------------- voice notes

    def note_folder(self, state: VisitState, note_id: str) -> Path:
        if not isinstance(note_id, str) or not notes.NOTE_ID.fullmatch(note_id):
            raise ValueError("Invalid voice note ID")
        return self.root / state.visit_id / "voice-notes" / note_id

    def note_status(self, state: VisitState, note_id: str) -> dict | None:
        if not notes.NOTE_ID.fullmatch(note_id):
            return None
        path = self.note_folder(state, note_id) / "note.json"
        with self._lock:
            if not path.is_file():
                return None
            data = json.loads(path.read_bytes())
            if data["status"] in NOTE_ACTIVE and state.active_note != note_id:
                # The log is authoritative if the process stopped after committing the evidence.
                applied = next((line for line in self.edit_log(state.visit_id)[0]
                                if line.get("voiceNoteId") == note_id), None)
                if applied:
                    data = {**data, **applied["noteResult"]}
                else:
                    data = {**data, "status": "failed", "reason": "Processing was interrupted. Retry when ready."}
            return {**data, "hasTranscript": (path.parent / "transcript.json").is_file()}

    def list_notes(self, state: VisitState) -> list[dict]:
        folder = self.root / state.visit_id / "voice-notes"
        return sorted((note for f in folder.glob("*/note.json") if (note := self.note_status(state, f.parent.name))),
                      key=lambda n: n["createdAt"], reverse=True)

    def note_audio(self, state: VisitState, note_id: str) -> Path | None:
        note = self.note_status(state, note_id)
        if not note:
            return None
        file = note["file"]
        if not notes.note_file_ok(file, note_id):
            raise ValueError("Invalid stored recording name")
        return self.note_folder(state, note_id) / file

    def add_note(self, state: VisitState, suffix: str, data: bytes, duration: float, max_usd: float | None) -> dict:
        note_id = hashlib.sha256(data).hexdigest()
        with state.lock, self._lock:
            if existing := self.note_status(state, note_id):
                return existing
            self._check_note_ready(state)
            for path in [*state.visit.raw_voice_notes, *state.visit.voice_notes] if state.visit else []:
                if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
                    raise DuplicateNote(state.visit_id)
            folder = self.note_folder(state, note_id)
            file = f"memo-{note_id}{suffix}"
            notes.persist(folder / file, data)
            data = {"noteId": note_id, "visitId": state.visit_id, "file": file, "durationS": round(duration, 2),
                    "createdAt": now()}
            return self._queue_note(state, data, max_usd)

    def add_text_note(self, state: VisitState, channel: str, text: str, max_usd: float,
                      submission_id: str | None = None) -> dict:
        """A WhatsApp or email message's text, analysed like a voice note whose transcript is already there: the
        same extraction, grounding and Refine, evidence in `<channel>-<id>.txt`. The same text twice is one note."""
        data = text.encode("utf-8")
        note_id = hashlib.sha256(data).hexdigest()
        with state.lock, self._lock:
            if existing := self.note_status(state, note_id):
                return existing
            self._check_note_ready(state)
            folder = self.note_folder(state, note_id)
            file = f"{channel}-{note_id}.txt"
            notes.persist(folder / file, data)
            notes.persist(folder / "transcript.json",
                          notes.text_transcript(channel, text).model_dump_json().encode())
            note = {"noteId": note_id, "visitId": state.visit_id, "file": file, "durationS": 0.0,
                    "createdAt": now(), "channel": channel, "submissionId": submission_id}
            return self._queue_note(state, note, max_usd)

    def retry_note(self, state: VisitState, note_id: str, max_usd: float | None) -> dict | None:
        with state.lock, self._lock:
            note = self.note_status(state, note_id)
            if not note or note["status"] not in ("failed", "not_analysed"):
                return note
            self._check_note_ready(state)
            return self._queue_note(state, note, max_usd)

    @staticmethod
    def _check_note_ready(state: VisitState) -> None:
        if state.status in ACTIVE or state.active_note:
            raise Busy(state.visit_id)
        if state.status != "done" or state.result is None:
            raise NoResult(state.visit_id)

    def _queue_note(self, state: VisitState, note: dict, max_usd: float | None) -> dict:
        note = {**note, "status": "queued", "reason": None, "delta": None, "resultRevision": None, "newSpendUsd": 0.0}
        write_json(self.note_folder(state, note["noteId"]) / "note.json", note)
        state.active_note = note["noteId"]
        state.job = self._pool.submit(self._note_job, state, note, max_usd)
        return note

    def _note_job(self, state: VisitState, note: dict, max_usd: float | None) -> None:
        folder = self.note_folder(state, note["noteId"])
        path = folder / note["file"]
        final = {"status": "failed", "reason": "Could not process the saved note. Retry when ready."}
        spend = 0.0

        def progress(status: str) -> None:
            write_json(folder / "note.json", {**note, "status": status})

        try:
            with state.lock, self._model_lock:
                prev = state.result
                if self.edit_mode(prev) == "offline":
                    raise notes.NoteNotAnalysed("The server is in offline mode.")
                notes.verify_saved_audio(path, note["noteId"])
                llm = notes.note_llm(max_usd)
                log_start = len(llm.costs.records())
                try:
                    memo = notes.analyse(prev, path, llm, cache_only=max_usd == 0, progress=progress)
                finally:
                    calls = llm.costs.records()[log_start:]
                    spend = round(sum(call.get("usd", 0) for call in calls), 6)
                new, report = self.refine_fn(prev, [], [], mode=self.edit_mode(prev), memo=memo, max_usd=0.0,
                                             out_root=self.runs_dir)
                if new.run.get("contractErrors"):
                    raise ValueError("Voice update failed contract validation")
                final = {"status": "applied", "reason": None, "resultRevision": new.filled["generatedAt"],
                         "newSpendUsd": spend, "delta": {"changedItemIds": [item["itemId"] for item in report.changed_items],
                                                        "addedFlagIds": report.flags_added,
                                                        "removedFlagIds": report.flags_removed}}
                notes.persist(folder / "evidence.json", memo.model_dump_json().encode())
                self._log_edit(state.visit_id, {"at": now(), "voiceNoteId": note["noteId"], "noteResult": final})
                with self._lock:
                    new.run = carry_run_info(prev.run, new.run, max_usd)
                    new.run["llm"] = {"calls": len(calls), "cacheHits": sum(bool(c.get("cacheHit")) for c in calls),
                                      "newSpendUsd": spend}
                    new.filled["stats"]["llmCalls"] += len(calls)
                    new.filled["stats"]["costUsd"] = round(new.filled["stats"]["costUsd"] + spend, 4)
                    state.result = new
                    state.edits += 1
                    state.run_dir = rel(new.run_dir) or state.run_dir
        except notes.NoteNotAnalysed as exc:
            final = {"status": "not_analysed", "reason": str(exc)}
        except Exception:
            final = {"status": "failed", "reason": "Could not process the saved note. Retry when ready."}
            log.exception("voice note %s failed", note["noteId"])
        finally:
            try:
                write_json(folder / "note.json", {**note, **final, "newSpendUsd": spend})
            finally:
                with self._lock:
                    state.active_note = None

    # -------------------------------------------------------------------------------------------- delete

    @staticmethod
    def _inside(path: Path, root: Path) -> bool:
        """True when `path` (resolved: links followed) is strictly inside `root`."""
        path, root = path.resolve(), root.resolve()
        return path != root and path.is_relative_to(root)

    def _run_folders(self, state: VisitState) -> list[Path]:
        """The visit's recorded run folders (the manifest's latest run and the latest refine output), only those that
        sit directly in runs_dir/<visit id>/ (the folder run_visit and refine make): never another visit's runs."""
        found: list[Path] = []
        for value in {state.run_dir, (state.manifest.get("latestRun") or {}).get("runDir")}:
            if not isinstance(value, str) or not value:
                continue
            path = Path(value) if Path(value).is_absolute() else REPO_ROOT / value
            own = self.runs_dir / state.visit_id
            if path.is_dir() and self._inside(path, own) and path.resolve().parent == own.resolve():
                found.append(path)
        return found

    def delete(self, visit_id: str) -> bool:
        """Remove a visit for good: from memory, its folder under `root` (manifest, inputs, added photos, voice notes,
        edits.jsonl) and its recorded run folders under `runs_dir/<id>/`. False when unknown. Raises Busy while a run,
        a rebuild, an edit or a voice note is queued or running for it.
        The manifest goes first (under the registry lock): once it is gone the visit is gone, also for a restart; a
        file Windows keeps open (a photo being served) may leave the rest of the folder behind, which is logged."""
        with self._lock:
            state = self._visits.get(visit_id)
            folder = self.root / visit_id
            if state is None or not self._inside(folder, self.root):
                return False
            if state.status in ACTIVE or state.active_note or not state.lock.acquire(blocking=False):
                raise Busy(visit_id)
            try:
                if state.status in ACTIVE or state.active_note:  # queued between the check and the lock
                    raise Busy(visit_id)
                runs = self._run_folders(state)
                (folder / "visit.json").unlink(missing_ok=True)
                del self._visits[visit_id]
                state.status, state.result, state.error = "deleted", None, "this visit was deleted"
            finally:
                state.lock.release()
            for path in [folder, *runs]:
                shutil.rmtree(path, ignore_errors=True)
                if path.exists():
                    log.warning("visit %s deleted, but %s could not be removed completely", visit_id, path)
            own_runs = self.runs_dir / visit_id
            with contextlib.suppress(OSError):  # only when empty; a run folder another process holds stays
                if own_runs.is_dir() and self._inside(own_runs, self.runs_dir) and not any(own_runs.iterdir()):
                    own_runs.rmdir()
            return True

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
            photos += [p.name for p in state.added if p.is_file()]  # a lost added photo drops out
            notes = [Path(n["audio"] if isinstance(n, dict) else n).name for n in m.get("voiceNotes", [])]
            tr = state.visit.transcript if state.visit else (Path(m["transcript"]) if m.get("transcript") else None)
            res = state.result
            return {
                "visitId": state.visit_id, "status": state.status, "error": state.error, "source": m.get("source"),
                "meta": m.get("meta") or {}, "createdAt": m.get("createdAt"), "queuedAt": state.queued_at,
                "startedAt": state.started_at, "finishedAt": state.finished_at, "photos": photos,
                "hasTranscript": bool(m.get("transcript")), "voiceNotes": notes, "warnings": m.get("warnings", []),
                "edits": state.edits,
                "inputs": {"photos": list(photos), "transcript": tr.name if tr else None, "voiceNotes": notes},
                "run": run_summary(res.filled, res.run, state.run_dir, rebuilt=state.rebuilt) if res is not None else None,
            }
