"""Storage, spend policy, and isolated analysis for one post-run installer note."""
from __future__ import annotations

import copy
import hashlib
import os
import re
from math import isfinite
from pathlib import Path

from copilot.config import lowered, settings, spend_limit
from copilot.llm import LLM, BudgetExceeded, LLMConfigError, TranscriptionError
from copilot.llm.audio import AUDIO_SUFFIXES, audio_duration_s
from copilot.transcript import analyst
from copilot.transcript.memo import MemoEvidence
from copilot.transcript.voice_notes import (
    VoiceNoteSegment,
    VoiceNoteTranscript,
    split_sentences,
    transcribe_voice_note,
)

NOTE_MAX_BYTES = 10_000_000
NOTE_ID = re.compile(r"[0-9a-f]{64}")
TEXT_CHANNELS = ("whatsapp", "email")
"""Written site notes: a WhatsApp or email message's text goes through the voice-note path without speech-to-text."""
TEXT_MAX_CHARS = 8000


class NoteNotAnalysed(Exception):
    pass


def validate_audio(name: str, data: bytes) -> tuple[str, float]:
    suffix = Path(name).suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        raise TranscriptionError("Choose a supported audio file such as M4A, WebM, Ogg or WAV.")
    return suffix, audio_duration_s(data, max_seconds=settings.copilot_voice_note_max_seconds, audio_only=True)


def note_file_ok(file: str, note_id: str) -> bool:
    """A recording `memo-<id>.<audio>` or a written note `<channel>-<id>.txt`."""
    path = Path(file)
    if path.name != file:
        return False
    if path.suffix == ".txt":
        return path.stem in {f"{channel}-{note_id}" for channel in TEXT_CHANNELS}
    return path.stem == f"memo-{note_id}" and path.suffix in AUDIO_SUFFIXES


def text_transcript(channel: str, text: str) -> VoiceNoteTranscript:
    """A written note as a note transcript: one segment per sentence, split like spoken notes, no times."""
    return VoiceNoteTranscript(meeting_name=f"{channel} message",
                               segments=[VoiceNoteSegment(text=piece) for _, piece in split_sentences(text)])


def verify_saved_audio(path: Path, note_id: str) -> None:
    with path.open("rb") as handle:
        data = handle.read(NOTE_MAX_BYTES + 1)
    if len(data) > NOTE_MAX_BYTES or hashlib.sha256(data).hexdigest() != note_id:
        raise ValueError("Saved voice note did not match its original audio")


def persist(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def read_memo(folder: Path, note_id: str) -> MemoEvidence:
    if not NOTE_ID.fullmatch(note_id):
        raise ValueError("Invalid stored voice note ID")
    memo = MemoEvidence.model_validate_json((folder / "evidence.json").read_bytes())
    if not note_file_ok(memo.file, note_id) or not (folder / memo.file).is_file():
        raise ValueError("Saved voice note audio is missing or invalid")
    verify_saved_audio(folder / memo.file, note_id)
    return memo


def headroom_usd() -> float | None:
    """What the laptop's budget guards still allow (COPILOT_BUDGET_USD / COPILOT_MACHINE_BUDGET_USD minus the spend
    logged so far), rounded down to cents; None = no limit set (the default since 12 Dec)."""
    limit = spend_limit(settings)
    if limit is None:
        return None
    left = limit - LLM(settings).costs.total_usd()
    return max(0.0, int(left * 100) / 100) if isfinite(left) else 0.0


def note_llm(max_usd: float | None) -> LLM:
    """The LLM for one note. `max_usd` None = no cap (the default: user decision 12 Dec, a note must never fail on a
    spend limit); a number caps only this new operation (the API serializes this ledger across visits); 0 = cached
    answers only."""
    updates: dict = {"copilot_trace_text": False}
    if max_usd is not None:
        baseline = LLM(settings).costs.total_usd()
        updates["copilot_machine_budget_usd"] = lowered(settings.copilot_machine_budget_usd, baseline + max_usd)
    if max_usd != 0 and settings.copilot_voice_note_stt_model:
        updates.update(copilot_stt_model=settings.copilot_voice_note_stt_model,
                       copilot_stt_price_per_min=settings.copilot_voice_note_stt_price_per_min)
    return LLM(settings.model_copy(update=updates), reserve_text=True)


def analyse(prev, path: Path, llm: LLM, *, cache_only: bool, progress) -> MemoEvidence:
    if not cache_only and (not llm.cfg.copilot_text_model or not all(isfinite(p) and p > 0 for p in (
            llm.cfg.copilot_text_price_in_per_m, llm.cfg.copilot_text_price_out_per_m))):
        raise NoteNotAnalysed("Text analysis is not configured; no speech transcription was purchased.")
    sidecar = path.parent / "transcript.json"
    try:
        if sidecar.is_file():
            transcript = VoiceNoteTranscript.model_validate_json(sidecar.read_bytes())
        else:
            progress("transcribing")
            transcript = transcribe_voice_note(path, llm=llm, cache_only=cache_only)
            persist(sidecar, transcript.model_dump_json().encode())
    except BudgetExceeded as exc:
        raise NoteNotAnalysed("No cached speech transcription." if cache_only
                              else "Speech transcription would exceed the available budget.") from exc
    except LLMConfigError as exc:
        raise NoteNotAnalysed("Speech transcription is not configured on this server.") from exc
    except TranscriptionError as exc:
        # No speech heard, or the request failed: the note is kept and says why (not a generic "could not process").
        raise NoteNotAnalysed(str(exc)) from exc
    progress("analysing")
    scratch = copy.deepcopy(prev.store)
    scratch.context.add_voice_note(path.name, transcript.model_dump(by_alias=True, exclude_none=True))
    report, facts = analyst.run_memo(scratch, llm, path.name, cache_only=cache_only)
    if report.errors or not report.completed_windows:
        reason = {
            "BudgetExceeded": "No cached transcript analysis." if cache_only
                              else "Transcript analysis would exceed the available budget.",
            "LLMConfigError": "Transcript analysis is not configured on this server.",
            "note_too_long_to_analyse": "The transcript is too long for a site note. Record a shorter note.",
        }.get(report.errors[-1]["reason"] if report.errors else "", "Transcript analysis did not complete.")
        raise NoteNotAnalysed(reason)
    return MemoEvidence(file=path.name, transcript=transcript, facts=facts)
