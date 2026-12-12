"""Loaders that turn what a consultant brings back into a VisitInput. They never raise on bad user input: refused
input goes to `VisitInput.load_problems` (shown by `problems()`; `run_visit` refuses them all at once before any work),
accepted-with-a-change goes to `VisitInput.warnings` (copied into run.json warnings).

When a transcript or voice-note sidecar had to be normalised (copilot.ingest.transcript), the Reonic-shaped copy is
written to `out/visits/<visit id>/inputs/` and the VisitInput points there; the original file is never changed.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from copilot.config import REPO_ROOT
from copilot.ingest.checklist import TRANSCRIPT_ONLY, load_checklist
from copilot.ingest.model import PHOTO_SUFFIXES, VisitInput
from copilot.ingest.transcript import load_transcript, read_json

OUT_VISITS = REPO_ROOT / "out" / "visits"


def slug_visit_id(visit_id: str) -> str:
    """A visit id that is safe as a folder name and in the UI's /visits/<id> route: ASCII [a-z0-9-], never empty."""
    ascii_id = unicodedata.normalize("NFKD", str(visit_id)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_id.lower()).strip("-") or "visit"


def _visit_id(raw: Any, fallback: str, warnings: list[str]) -> str:
    given = raw if isinstance(raw, str) and raw else fallback
    if raw is not None and given is fallback:
        warnings.append(f"visitId {raw!r} is not a usable text; the folder name {fallback!r} is used")
    slug = slug_visit_id(given)
    if slug != given:
        warnings.append(f"visit id {given!r} is used as {slug!r} (letters, digits and '-' only)")
    return slug


def _photo_files(sources: list[Path], problems: list[str]) -> list[Path]:
    """Photo files from files or folders (folder: every image directly inside, sorted by name). Missing files and
    duplicate names are reported by VisitInput.problems(). Seam for ingest PR 2 (any photos: content checks,
    recursion, collision renaming)."""
    files: list[Path] = []
    for p in map(Path, sources):
        if not p.is_dir():
            files.append(p)
            continue
        try:
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in PHOTO_SUFFIXES)
        except OSError as exc:
            problems.append(f"photo folder cannot be read: {p} ({exc})")
    return files


def _normalised(path: Path, dest: Path, warnings: list[str], problems: list[str]) -> Path:
    """The transcript file to use: `path` itself when its form is already right, else a normalised copy at `dest`."""
    loaded = load_transcript(path)
    warnings += loaded.warnings
    problems += loaded.problems
    if loaded.problems or not loaded.changed:
        return path
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(loaded.data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except OSError as exc:
        problems.append(f"cannot save the normalised copy of {path.name} at {dest}: {exc}")
        return path
    return dest


def _inputs_dir(visit_id: str, inputs_dir: Path | None) -> Path:
    return Path(inputs_dir) if inputs_dir is not None else OUT_VISITS / visit_id / "inputs"


def load_paths(visit_id: str, checklist: Path | None, photos: list[Path], transcript: Path | None = None, *,
               inputs_dir: Path | None = None) -> VisitInput:
    """Photos may be files or folders. `checklist=None` is a transcript-only run (placeholder checklist).
    `inputs_dir` holds normalised copies (default out/visits/<visit id>/inputs)."""
    warnings: list[str] = []
    problems: list[str] = []
    vid = _visit_id(visit_id, "visit", warnings)
    data: dict = dict(TRANSCRIPT_ONLY)
    if checklist is not None:
        loaded, found = load_checklist(Path(checklist))
        problems += found
        data = loaded or {}
    tpath = None
    if transcript is not None:
        tpath = _normalised(Path(transcript), _inputs_dir(vid, inputs_dir) / Path(transcript).name, warnings, problems)
    return VisitInput(visit_id=vid, checklist=data, photos=_photo_files(photos or [], problems), transcript=tpath,
                      warnings=warnings, load_problems=problems)


def _repo_path(value: Any, what: str, problems: list[str]) -> Path | None:
    if isinstance(value, str) and value.strip():
        return REPO_ROOT / value
    problems.append(f"visit.json: {what} must be a file path, got {json.dumps(value)[:60]}")
    return None


def load_visit_json(path: Path, *, inputs_dir: Path | None = None) -> VisitInput:
    """A visit manifest (data/testcases/<id>/visit.json); its paths are relative to the repo (absolute paths work too).
    Voice notes: `{"audio", "transcript"}` (with a speech-to-text sidecar), `{"audio"}` or a plain path string (a raw
    recording, transcribed when a model is allowed)."""
    path = Path(path)
    warnings: list[str] = []
    v, _bom, problems = read_json(path)
    if not problems and not isinstance(v, dict):
        problems = [f"{path.name} is not a visit manifest (a JSON object)"]
    if problems:
        return VisitInput(visit_id=slug_visit_id(path.parent.name), checklist={}, photos=[], load_problems=problems)
    vid = _visit_id(v.get("visitId"), path.parent.name, warnings)
    inputs = _inputs_dir(vid, inputs_dir)

    checklist: dict = {}
    if not v.get("checklist"):
        problems.append("visit.json names no checklist")
    elif (cpath := _repo_path(v["checklist"], "checklist", problems)) is not None:
        loaded, found = load_checklist(cpath)
        problems += found
        checklist = loaded or {}

    photos: list[Path] = []
    raw_photos = v.get("photos", [])
    if not isinstance(raw_photos, list):
        problems.append("visit.json: photos must be a list of file paths")
    else:
        photos = [p for p in (_repo_path(x, "every photo", problems) for x in raw_photos) if p is not None]

    transcript = None
    if v.get("transcript") not in (None, "") and (tpath := _repo_path(v["transcript"], "transcript", problems)):
        transcript = _normalised(tpath, inputs / tpath.name, warnings, problems)

    notes: dict[Path, Path] = {}
    raw_notes: list[Path] = []
    entries = v.get("voiceNotes", [])
    if not isinstance(entries, list):
        problems.append("visit.json: voiceNotes must be a list")
        entries = []
    for n in entries:
        audio_value = n.get("audio") if isinstance(n, dict) else n
        audio = _repo_path(audio_value, "every voice note's audio", problems)
        if audio is None:
            continue
        sidecar_value = n.get("transcript") if isinstance(n, dict) else None
        if not sidecar_value:
            raw_notes.append(audio)
        elif (sidecar := _repo_path(sidecar_value, f"the transcript of {audio.name}", problems)) is not None:
            notes[audio] = _normalised(sidecar, inputs / "voice_notes" / f"{audio.name}.json", warnings, problems)

    return VisitInput(visit_id=vid, checklist=checklist, photos=photos, transcript=transcript, voice_notes=notes,
                      raw_voice_notes=raw_notes, warnings=warnings, load_problems=problems)
