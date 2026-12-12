"""File transcription inputs and the typed text returned by the recognizer."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from pydantic import BaseModel, Field

MAX_AUDIO_BYTES = 25_000_000
AUDIO_SUFFIXES = frozenset({".flac", ".m4a", ".mp3", ".mp4", ".mpeg", ".mpga", ".ogg", ".wav", ".webm"})


class TranscriptionError(RuntimeError):
    """The recording or transcription cannot be used."""


class AudioText(BaseModel):
    text: str
    languages: list[str] = Field(default_factory=list)


def read_audio(path: Path) -> tuple[str, bytes]:
    suffix = path.suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        raise TranscriptionError(f"Unsupported audio format. Use {', '.join(sorted(AUDIO_SUFFIXES))}.")
    with path.open("rb") as file:
        data = file.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise TranscriptionError("Voice notes must be at most 25 MB. Export or record a shorter note.")
    if not data:
        raise TranscriptionError("The recording is empty. Record it again.")
    return suffix, data


def audio_duration_s(data: bytes, *, max_seconds: float | None = None, audio_only: bool = False) -> float:
    """Measure decoded audio so formats without a duration header (e.g. browser WebM) work too."""
    import av

    seconds, has_signal = 0.0, False
    try:
        with av.open(BytesIO(data)) as container:
            if not container.streams.audio:
                raise TranscriptionError("The recording has no audio track.")
            if audio_only and container.streams.video:
                raise TranscriptionError("Upload an audio-only recording.")
            for frame in container.decode(audio=0):
                seconds += frame.samples / frame.sample_rate
                if max_seconds is not None and seconds > max_seconds:
                    raise TranscriptionError(f"Record a note no longer than {max_seconds:g} seconds.")
                if not has_signal:
                    # Unsigned 8-bit PCM is centered on 128. Only reject digital silence, not quiet speech.
                    zero = 128 if frame.format.name in {"u8", "u8p"} else 0
                    has_signal = bool((frame.to_ndarray() != zero).any())
    except av.FFmpegError as exc:
        raise TranscriptionError("The recording could not be decoded. Try exporting it again.") from exc
    if seconds <= 0 or not has_signal:
        raise TranscriptionError("The recording is empty or silent. Record it again.")
    return seconds
