"""Turn a single-consultant voice memo into a Reonic transcript JSON sidecar.

Usage: uv run python -m copilot.transcript.voice_notes visit.m4a --out visit.transcript.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pydantic import BaseModel, Field

from copilot.config import settings
from copilot.fusion.context import Segment
from copilot.llm import LLM, BudgetExceeded, LLMConfigError, TranscriptionError, load_prompt
from copilot.transcript.sources import turns
from copilot.transcript.voice_timing import audio_sentence_starts

PROMPT_PATH = Path(__file__).with_name("prompts") / "voice_note.md"


class VoiceNoteSegment(BaseModel):
    text: str
    speaker: str = "Consultant"
    time_seconds: float = Field(default=0.0, serialization_alias="timeSeconds")
    """Approximate sentence start, estimated from pauses in the audio (0.0 if unknown); not from the recognizer."""


class VoiceNoteTranscript(BaseModel):
    meeting_name: str = Field(serialization_alias="meetingName")
    segments: list[VoiceNoteSegment]
    detected_languages: list[str] | None = Field(default=None, serialization_alias="detectedLanguages")


def transcribe_voice_note(
    audio_path: Path, *, llm: LLM, languages: tuple[str, ...] = (), cache_only: bool = False,
) -> VoiceNoteTranscript:
    """One segment per sentence of the recognizer's exact text, with approximate start times from audio pauses.

    The recognizer gives no timestamps. Times are computed locally after the (cached) call and fall back to 0.0.
    """
    prompt = load_prompt(PROMPT_PATH)
    result = llm.transcribe_audio(audio_path=audio_path, prompt=prompt, languages=languages, cache_only=cache_only)
    text = result.parsed.text
    sentences = split_sentences(text)
    times = audio_sentence_starts(audio_path, [offset / max(len(text), 1) for offset, _ in sentences])
    segments = [VoiceNoteSegment(text=piece, time_seconds=time) for (_, piece), time in zip(sentences, times)]
    return VoiceNoteTranscript(meeting_name=audio_path.stem, segments=segments,
                               detected_languages=result.parsed.languages or None)


def split_sentences(text: str) -> list[tuple[int, str]]:
    """Sentences with their character offsets, split like the analyst's turns so corrections stay attached."""
    pieces = [(turn.start, turn.text) for turn in turns([Segment(0, 0.0, "Consultant", text)], split_sentences=True)]
    return pieces or [(0, text.strip())]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Transcribe a consultant's voice note to Reonic JSON.")
    parser.add_argument("audio", type=Path, help="completed voice memo, e.g. WAV, M4A, MP3, Ogg or WebM")
    parser.add_argument("--out", type=Path, required=True, help="new transcript JSON path (will not overwrite)")
    parser.add_argument("--language", action="append", default=[], metavar="CODE",
                        help="optional language hint, repeatable (e.g. --language de --language en); default: auto")
    parser.add_argument("--cache-only", action="store_true", help="refuse a new API call")
    args = parser.parse_args(argv)

    try:
        if args.out.exists():
            raise FileExistsError(f"Output already exists: {args.out}")
        transcript = transcribe_voice_note(
            args.audio, llm=LLM(settings), languages=tuple(args.language), cache_only=args.cache_only,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            output.write(transcript.model_dump_json(by_alias=True, exclude_none=True, indent=2) + "\n")
    except (OSError, BudgetExceeded, LLMConfigError, TranscriptionError) as exc:
        print(f"Voice note: {exc}", file=sys.stderr)
        return 1
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
