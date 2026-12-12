"""Read a transcript (or a voice-note speech-to-text sidecar) into the Reonic shape
`{"segments": [{"timeSeconds", "speaker", "text"}, ...]}` without raising.

Normalisation changes only the form, never the text: a UTF-8 byte order mark, a bare list of segments, times given
as `start` (Whisper) or as "hh:mm:ss". Everything else that is wrong is a problem naming the file and the segment.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TranscriptLoad:
    data: dict | None
    """The transcript in Reonic shape; None when it has problems."""
    changed: bool = False
    """True when the form differs from the file (BOM, wrapper, times): the caller saves a normalised copy."""
    warnings: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def read_json(path: Path) -> tuple[Any, bool, list[str]]:
    """(parsed JSON, had a UTF-8 BOM, problems). Shared with the checklist and visit.json loaders."""
    name = path.name
    if not path.is_file():
        return None, False, [f"{name} not found: {path}"]
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, False, [f"{name} cannot be read: {exc}"]
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, bom, [f"{name} is not UTF-8; save it as UTF-8"]
    try:
        return json.loads(text), bom, []
    except json.JSONDecodeError as exc:
        return None, bom, [f"{name} is not valid JSON (line {exc.lineno}, column {exc.colno})"]
    except RecursionError:
        return None, bom, [f"{name} is nested too deeply to be a visit file"]


def parse_time(value: Any) -> float | None:
    """Seconds from a number, a numeric string, "mm:ss" or "hh:mm:ss"; None when it is none of these."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value) if math.isfinite(value) and value >= 0 else None
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) > 3:
        return None
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if not all(math.isfinite(n) and n >= 0 for n in nums):
        return None
    seconds = 0.0
    for n in nums:
        seconds = seconds * 60 + n
    return seconds


def _which(indices: list[int], limit: int = 10) -> str:
    shown = ", ".join(map(str, indices[:limit])) + (f" (and {len(indices) - limit} more)" if len(indices) > limit else "")
    return f"segment {shown}" if len(indices) == 1 else f"segments {shown}"


def load_transcript(path: Path) -> TranscriptLoad:
    """Validate and normalise one transcript file. Never raises."""
    name = Path(path).name
    data, bom, problems = read_json(Path(path))
    if problems:
        if problems[0].startswith(f"{name} not found"):
            problems = []  # VisitInput.problems() reports a missing transcript itself, with the full path
        return TranscriptLoad(None, problems=problems)
    out = TranscriptLoad(None, changed=bom)
    if bom:
        out.warnings.append(f"{name}: UTF-8 byte order mark removed")
    if isinstance(data, list):
        data = {"segments": data}
        out.changed = True
        out.warnings.append(f'{name}: a bare list of segments, read as {{"segments": [...]}}')
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        if isinstance(data, dict) and "blocks" in data:
            out.problems.append(f'{name} looks like a checklist, not a transcript (no "segments" list)')
        else:
            out.problems.append(f'{name} has no "segments" list; use the Reonic transcript format '
                                '({"segments": [{"timeSeconds", "speaker", "text"}]}) or pass the audio as a voice note')
        return out

    segments: list[Any] = []
    not_object, no_text, bad_time, from_start, from_clock, no_time = [], [], [], [], [], []
    for i, seg in enumerate(data["segments"]):
        if not isinstance(seg, dict):
            not_object.append(i)
            segments.append(seg)
            continue
        seg = dict(seg)
        text = seg.get("text")
        if not isinstance(text, str) or not text.strip():
            no_text.append(i)
        if "timeSeconds" in seg:
            t = parse_time(seg["timeSeconds"])
            if t is None:
                bad_time.append(i)
            elif not isinstance(seg["timeSeconds"], int | float) or isinstance(seg["timeSeconds"], bool):
                from_clock.append(i)
                seg["timeSeconds"] = t
        elif "start" in seg:
            t = parse_time(seg["start"])
            if t is None:
                bad_time.append(i)
            else:
                from_start.append(i)
                seg["timeSeconds"] = t
        else:
            no_time.append(i)
        segments.append(seg)

    if not_object:
        out.problems.append(f"{name}: {_which(not_object)} is not an object" if len(not_object) == 1
                            else f"{name}: {_which(not_object)} are not objects")
    if no_text:
        out.problems.append(f"{name}: {_which(no_text)} {'has' if len(no_text) == 1 else 'have'} no text")
    if bad_time:
        out.problems.append(f"{name}: {_which(bad_time)} {'has' if len(bad_time) == 1 else 'have'} an unreadable "
                            'time (use seconds or "hh:mm:ss")')
    if out.problems:
        return out
    if from_start:
        out.warnings.append(f"{name}: segment times read from 'start' ({len(from_start)} segments)")
    if from_clock:
        out.warnings.append(f'{name}: segment times given as "hh:mm:ss" converted to seconds ({len(from_clock)} segments)')
    if no_time:
        out.warnings.append(f"{name}: {_which(no_time)} {'has' if len(no_time) == 1 else 'have'} no time (shown at 0 s)")
    if not segments:
        out.warnings.append(f"{name} has no segments")
    elif not any(isinstance(s.get("speaker"), str) and s["speaker"].strip() for s in segments):
        out.warnings.append(f"{name} has no speaker labels")
    out.changed = out.changed or bool(from_start or from_clock)
    out.data = {**data, "segments": segments}
    return out
