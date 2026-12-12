"""What exists in one visit: transcript segments, voice-note segments, photo files and (after triage) photo categories.

The Fact Store uses it to check evidence on entry: a segment index, voice note or photo file that is not in the visit
is rejected, and quotes are checked against the cited segment text.

Voice notes are speech-to-text output in the same format as the meeting transcript ({"segments": [...]}), one per
audio file. Their segments are addressed by (file, index), so they never collide with transcript indices.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from copilot.config import REPO_ROOT


@dataclass(frozen=True)
class Segment:
    index: int
    time: float
    speaker: str
    text: str


@dataclass
class VisitContext:
    visit_id: str = "visit"
    segments: list[Segment] = field(default_factory=list)
    photos: set[str] | None = None
    """Photo file names in this visit. None means unknown, so photo files are not checked."""
    photo_categories: dict[str, list[str]] | None = None
    """File -> categories from photo triage (B1). None until triage ran; then announced photos are checked."""
    voice_notes: dict[str, list[Segment]] = field(default_factory=dict)
    """Audio file name -> its speech-to-text segments (C6). Voice-note evidence is checked against these."""

    # ------------------------------------------------------------------ builders

    @classmethod
    def from_transcript_json(cls, data: dict, visit_id: str = "visit", photos: list[str] | None = None) -> VisitContext:
        segs = [
            Segment(index=i, time=float(s.get("timeSeconds", 0.0)), speaker=str(s.get("speaker", "")), text=s["text"])
            for i, s in enumerate(data.get("segments", []))
        ]
        return cls(visit_id=visit_id, segments=segs, photos=set(photos) if photos is not None else None)

    @classmethod
    def from_files(
        cls, transcript: Path | None, photos: list[Path] | None = None, visit_id: str = "visit",
        voice_notes: dict[Path, Path] | None = None,
    ) -> VisitContext:
        """`voice_notes` maps each audio file to the JSON file holding its speech-to-text segments."""
        data = json.loads(Path(transcript).read_text(encoding="utf-8")) if transcript else {"segments": []}
        names = [Path(p).name for p in photos] if photos is not None else None
        ctx = cls.from_transcript_json(data, visit_id=visit_id, photos=names)
        for audio, stt in (voice_notes or {}).items():
            ctx.add_voice_note(Path(audio).name, json.loads(Path(stt).read_text(encoding="utf-8")))
        return ctx

    @classmethod
    def from_visit_json(cls, path: Path) -> VisitContext:
        """Build from a test-case `visit.json` (data/testcases/<id>/visit.json). Paths are relative to the repo."""
        visit = json.loads(Path(path).read_text(encoding="utf-8"))
        transcript = REPO_ROOT / visit["transcript"] if visit.get("transcript") else None
        photos = [REPO_ROOT / p for p in visit.get("photos", [])]
        notes = {REPO_ROOT / n["audio"]: REPO_ROOT / n["transcript"] for n in visit.get("voiceNotes", [])
                 if isinstance(n, dict) and n.get("audio") and n.get("transcript")}
        return cls.from_files(transcript, photos, visit_id=visit.get("visitId", Path(path).parent.name), voice_notes=notes)

    def add_voice_note(self, file: str, data: dict) -> None:
        """Register the speech-to-text segments of one voice note. The speaker of every segment is 'voice:<file>':
        the consultant records voice notes, so their facts count as the consultant's."""
        name = Path(file).name
        if name in self.voice_notes:
            raise ValueError(f"Two voice notes share the filename {name!r}. Give each recording a unique name.")
        self.voice_notes[name] = [
            Segment(index=i, time=float(s.get("timeSeconds", 0.0)), speaker=voice_label(name), text=s["text"])
            for i, s in enumerate(data.get("segments", []))
        ]

    # ------------------------------------------------------------------ lookups

    def segment(self, index: int) -> Segment | None:
        return self.segments[index] if 0 <= index < len(self.segments) else None

    def text_of(self, indices: list[int]) -> str:
        return " ".join(self.segments[i].text for i in sorted(set(indices)) if 0 <= i < len(self.segments))

    def time_of(self, indices: list[int]) -> float | None:
        times = [self.segments[i].time for i in indices if 0 <= i < len(self.segments)]
        return min(times) if times else None

    def speaker_of(self, indices: list[int]) -> str | None:
        segs = [self.segments[i] for i in sorted(indices) if 0 <= i < len(self.segments)]
        return segs[0].speaker if segs else None

    def set_photo_categories(self, categories: dict[str, list[str]]) -> None:
        """Photo triage result: file -> categories from contracts/photo_categories.json. Unknown categories or files
        raise, so a typo in a prompt cannot silently break the announced-photo check."""
        from copilot.fusion.topics import photo_category_keys

        allowed = set(photo_category_keys())
        bad = {f: sorted(set(c) - allowed) for f, c in categories.items() if set(c) - allowed}
        if bad:
            raise ValueError(f"unknown photo categories {bad}; allowed: {sorted(allowed)}")
        unknown_files = [f for f in categories if not self.has_photo(f)]
        if unknown_files:
            raise ValueError(f"photos not in this visit: {unknown_files}")
        self.photo_categories = {Path(f).name: list(c) for f, c in categories.items()}

    def voice_segment(self, file: str, index: int) -> Segment | None:
        segs = self.voice_notes.get(Path(file).name, [])
        return segs[index] if 0 <= index < len(segs) else None

    def voice_text_of(self, file: str, indices: list[int]) -> str:
        segs = self.voice_notes.get(Path(file).name, [])
        return " ".join(segs[i].text for i in sorted(set(indices)) if 0 <= i < len(segs))

    def has_photo(self, name: str) -> bool:
        """Fail closed: without a photo list no photo can be cited."""
        return self.photos is not None and Path(name).name in self.photos


VOICE_PREFIX = "voice:"


def voice_label(file: str) -> str:
    """Speaker label of a voice note's segments. Voice notes are recorded by the consultant."""
    return VOICE_PREFIX + Path(file).name
