"""Loaders that turn what a consultant brings back into a VisitInput. They never raise on bad user input: refused
input goes to `VisitInput.load_problems` (shown by `problems()`; `run_visit` refuses them all at once before any work),
accepted-with-a-change goes to `VisitInput.warnings` (copied into run.json warnings).

Every copy a load makes (a normalised transcript or voice-note sidecar, a renamed photo, an upload) goes to this load's
own stage folder `out/visits/<visit id>/inputs/<load time>/`, so two loads with the same visit id (many `adhoc` CLI
runs) never share or overwrite each other's copies. The folder is only created when something is written; the
original files are never changed.

Entry points: `load_visit_json` (a manifest), `load_paths` (CLI: files or folders), `load_folder` (one folder holds
everything, classified by content), `from_uploads` (the API: names and bytes).
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.config import REPO_ROOT
from copilot.ingest.checklist import TRANSCRIPT_ONLY, load_checklist
from copilot.ingest.model import VisitInput
from copilot.ingest.photos import Candidate, candidates_from, collect_photos, fold_name, folder_files
from copilot.ingest.transcript import load_transcript, read_json
from copilot.llm.audio import AUDIO_SUFFIXES

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".webm", ".mpeg", ".avi", ".mkv", ".3gp"})
"""In a visit folder these are phone videos, not voice notes (an explicit --voice-note may still be an .mp4)."""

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


def _stage_dir(visit_id: str, inputs_dir: Path | None) -> Path:
    """Where this load writes its copies: `inputs_dir` as given (the caller owns it), else a new folder per load."""
    if inputs_dir is not None:
        return Path(inputs_dir)
    return OUT_VISITS / visit_id / "inputs" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")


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


def _photos(candidates: list[Candidate], stage: Path, sources: dict[str, str], warnings: list[str],
            problems: list[str]) -> list[Path]:
    intake = collect_photos(candidates, stage)
    sources.update(intake.sources)
    warnings += intake.warnings
    problems += intake.problems
    return intake.photos


def _no_photos_warning(photos: list[Path], checklist: dict, warnings: list[str]) -> None:
    """A visit without photos runs (transcript only), but every photo item of the checklist will be missing."""
    from copilot.fusion.mapping import flatten_checklist

    if not photos and checklist and any(i["type"] == "Image" for i in flatten_checklist(checklist)):
        warnings.append("no photos: every photo item of the checklist will be missing")


def load_paths(visit_id: str, checklist: Path | None, photos: list[Path], transcript: Path | None = None, *,
               inputs_dir: Path | None = None) -> VisitInput:
    """Photos may be files or folders (folders recursively). `checklist=None` is a transcript-only run (placeholder
    checklist). `inputs_dir` holds this load's copies (default out/visits/<visit id>/inputs/<load time>)."""
    warnings: list[str] = []
    problems: list[str] = []
    sources: dict[str, str] = {}
    vid = _visit_id(visit_id, "visit", warnings)
    stage = _stage_dir(vid, inputs_dir)
    data: dict = dict(TRANSCRIPT_ONLY)
    if checklist is not None:
        loaded, found = load_checklist(Path(checklist))
        problems += found
        data = loaded or {}
    candidates, found = candidates_from(list(photos or []))
    problems += found
    files = _photos(candidates, stage, sources, warnings, problems)
    tpath = None
    if transcript is not None:
        tpath = _normalised(Path(transcript), stage / Path(transcript).name, warnings, problems)
    _no_photos_warning(files, data if checklist is not None else {}, warnings)
    return VisitInput(visit_id=vid, checklist=data, photos=files, transcript=tpath, photo_sources=sources,
                      warnings=warnings, load_problems=problems)


def _repo_path(value: Any, what: str, problems: list[str]) -> Path | None:
    if isinstance(value, str) and value.strip():
        return REPO_ROOT / value
    problems.append(f"visit.json: {what} must be a file path, got {json.dumps(value)[:60]}")
    return None


def load_visit_json(path: Path, *, inputs_dir: Path | None = None) -> VisitInput:
    """A visit manifest (data/testcases/<id>/visit.json); its paths are relative to the repo (absolute paths work too).
    A photo entry may be a folder. Voice notes: `{"audio", "transcript"}` (with a speech-to-text sidecar), `{"audio"}`
    or a plain path string (a raw recording, transcribed when a model is allowed)."""
    path = Path(path)
    warnings: list[str] = []
    sources: dict[str, str] = {}
    v, _bom, problems = read_json(path)
    if not problems and not isinstance(v, dict):
        problems = [f"{path.name} is not a visit manifest (a JSON object)"]
    if problems:
        return VisitInput(visit_id=slug_visit_id(path.parent.name), checklist={}, photos=[], load_problems=problems)
    vid = _visit_id(v.get("visitId"), path.parent.name, warnings)
    stage = _stage_dir(vid, inputs_dir)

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
        paths = [p for p in (_repo_path(x, "every photo", problems) for x in raw_photos) if p is not None]
        candidates, found = candidates_from(paths)
        problems += found
        photos = _photos(candidates, stage, sources, warnings, problems)

    transcript = None
    if v.get("transcript") not in (None, "") and (tpath := _repo_path(v["transcript"], "transcript", problems)):
        transcript = _normalised(tpath, stage / tpath.name, warnings, problems)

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
            notes[audio] = _normalised(sidecar, stage / "voice_notes" / f"{audio.name}.json", warnings, problems)

    _no_photos_warning(photos, checklist, warnings)
    return VisitInput(visit_id=vid, checklist=checklist, photos=photos, transcript=transcript, voice_notes=notes,
                      raw_voice_notes=raw_notes, photo_sources=sources, warnings=warnings, load_problems=problems)


# ------------------------------------------------------------------------------------------------ one folder

def _sidecar_audio(json_path: Path, audio: dict[Path, Path]) -> Path | None:
    """The audio file a JSON file is the speech-to-text of: `memo.m4a.json` or `memo.json` next to `memo.m4a`."""
    key = json_path.with_suffix("")
    return next((a for a in audio.values() if a == key or a.with_suffix("") == key), None)


def _one(kind: str, found: list[tuple[Path, str]], problems: list[str]) -> Path | None:
    if len(found) > 1:
        problems.append(f"two {kind}s in the folder; keep one: {', '.join(label for _p, label in found)}")
        return None
    return found[0][0] if found else None


def load_folder(folder: Path, visit_id: str | None = None, checklist: Path | None = None, *,
                inputs_dir: Path | None = None) -> VisitInput:
    """One folder (with subfolders) holds the whole visit; every file is classified by content: a JSON with
    `blocks` is the checklist, a JSON with `segments` (or a bare segment list) the transcript, `<audio>.json` or
    `<audio stem>.json` next to an audio file that recording's speech-to-text, audio files voice notes, everything
    else a photo candidate (checked by content; other files are skipped with a warning). Two checklists or two
    transcripts are a problem ("keep one"); a given `checklist` wins over checklists in the folder. The visit id
    defaults to the folder name."""
    folder = Path(folder)
    warnings: list[str] = []
    problems: list[str] = []
    sources: dict[str, str] = {}
    vid = _visit_id(visit_id, folder.name, warnings)
    if not folder.is_dir():
        return VisitInput(visit_id=vid, checklist={}, photos=[], warnings=warnings,
                          load_problems=[f"visit folder not found: {folder}"])
    stage = _stage_dir(vid, inputs_dir)
    files, found = folder_files(folder)
    problems += found

    videos = [label for path, label in files if path.suffix.lower() in VIDEO_SUFFIXES]
    warnings += [f"{label} looks like a video; skipped (record voice notes as audio, e.g. .m4a)" for label in videos]
    files = [(path, label) for path, label in files if label not in videos]
    audio = {label: path for path, label in files if path.suffix.lower() in AUDIO_SUFFIXES}
    checklists: list[tuple[Path, str]] = []
    transcripts: list[tuple[Path, str]] = []
    sidecars: dict[Path, Path] = {}
    photo_files: list[tuple[Path, str]] = []
    for path, label in files:
        if label in audio:
            continue
        if path.suffix.lower() != ".json":
            photo_files.append((path, label))
            continue
        if (a := _sidecar_audio(path, audio)) is not None:
            sidecars[a] = path
            continue
        data, _bom, bad = read_json(path)
        if bad:
            warnings.append(f"{bad[0]}; skipped")
        elif isinstance(data, dict) and "blocks" in data:
            checklists.append((path, label))
        elif isinstance(data, list) or (isinstance(data, dict) and "segments" in data):
            transcripts.append((path, label))
        else:
            warnings.append(f"{label} skipped: neither a checklist nor a transcript")

    data_checklist: dict = {}
    if checklist is not None:
        if checklists:
            warnings.append(f"checklist {Path(checklist).name} is used; ignored in the folder: "
                            + ", ".join(label for _p, label in checklists))
        cpath: Path | None = Path(checklist)
    elif not checklists:
        problems.append(f"no checklist in the folder {folder.name}; add the checklist JSON or pass one")
        cpath = None
    else:
        cpath = _one("checklist", checklists, problems)
    if cpath is not None:
        loaded, found = load_checklist(cpath)
        problems += found
        data_checklist = loaded or {}

    tpath = _one("transcript", transcripts, problems)
    transcript = _normalised(tpath, stage / tpath.name, warnings, problems) if tpath is not None else None
    notes = {a: _normalised(s, stage / "voice_notes" / f"{a.name}.json", warnings, problems)
             for a, s in sidecars.items()}
    raw_notes = [a for a in audio.values() if a not in sidecars]
    photos = _photos([Candidate(label, path.name, explicit=False, path=path) for path, label in photo_files],
                     stage, sources, warnings, problems)
    _no_photos_warning(photos, data_checklist, warnings)
    return VisitInput(visit_id=vid, checklist=data_checklist, photos=photos, transcript=transcript, voice_notes=notes,
                      raw_voice_notes=raw_notes, photo_sources=sources, warnings=warnings, load_problems=problems)


# ------------------------------------------------------------------------------------------------ uploads

def _base_name(name: str) -> str:
    """The base name of an uploaded file name: any folder part (`../../`, `C:\\`) is dropped."""
    return re.split(r"[\\/]", name or "")[-1]


def _write_upload(stage: Path, sub: str, name: str, data: bytes, fallback: str, problems: list[str]) -> Path | None:
    dest = stage / sub / (fold_name(_base_name(name)) or fallback)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    except OSError as exc:
        problems.append(f"cannot save the upload {name!r}: {exc}")
        return None
    return dest


def from_uploads(visit_id: str, photos: list[tuple[str, bytes]], transcript: tuple[str, bytes] | None = None,
                 checklist: tuple[str, bytes] | None = None, voice_notes: list[tuple[str, bytes]] | tuple = (),
                 dest: Path | None = None) -> VisitInput:
    """Uploaded files (name, bytes), as the API receives them. Everything is written inside `dest` (default this
    load's stage folder) under a safe base name; photos get the same checks and evidence names as files, and an
    upload that fails is a problem. Voice notes are raw recordings. The API returns `problems()` as 422."""
    warnings: list[str] = []
    problems: list[str] = []
    sources: dict[str, str] = {}
    vid = _visit_id(visit_id, "upload", warnings)
    stage = _stage_dir(vid, dest)
    candidates = [Candidate(name or f"upload {i + 1}", _base_name(name), explicit=True, data=data)
                  for i, (name, data) in enumerate(photos)]
    files = _photos(candidates, stage, sources, warnings, problems)

    data_checklist: dict = dict(TRANSCRIPT_ONLY)
    if checklist is not None:
        cpath = _write_upload(stage, "checklist", checklist[0], checklist[1], "checklist.json", problems)
        loaded, found = load_checklist(cpath) if cpath is not None else (None, [])
        problems += found
        data_checklist = loaded or {}
    tpath = None
    if transcript is not None:
        raw = _write_upload(stage, "transcript", transcript[0], transcript[1], "transcript.json", problems)
        tpath = _normalised(raw, stage / "normalised" / raw.name, warnings, problems) if raw is not None else None
    raw_notes = [p for i, (name, data) in enumerate(voice_notes)
                 if (p := _write_upload(stage, "voice_notes", name, data, f"voice_note_{i + 1}", problems))]
    _no_photos_warning(files, data_checklist if checklist is not None else {}, warnings)
    return VisitInput(visit_id=vid, checklist=data_checklist, photos=files, transcript=tpath,
                      raw_voice_notes=raw_notes, photo_sources=sources, warnings=warnings, load_problems=problems)
