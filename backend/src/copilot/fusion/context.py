"""What exists in one visit: transcript segments, photo files and (after triage) photo categories.

The Fact Store uses it to check evidence on entry: a segment index or photo file that is not in the visit is
rejected, and quotes are checked against the cited segment text.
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

    # ------------------------------------------------------------------ builders

    @classmethod
    def from_transcript_json(cls, data: dict, visit_id: str = "visit", photos: list[str] | None = None) -> VisitContext:
        segs = [
            Segment(index=i, time=float(s.get("timeSeconds", 0.0)), speaker=str(s.get("speaker", "")), text=s["text"])
            for i, s in enumerate(data.get("segments", []))
        ]
        return cls(visit_id=visit_id, segments=segs, photos=set(photos) if photos is not None else None)

    @classmethod
    def from_files(cls, transcript: Path | None, photos: list[Path] | None = None, visit_id: str = "visit") -> VisitContext:
        data = json.loads(Path(transcript).read_text(encoding="utf-8")) if transcript else {"segments": []}
        names = [Path(p).name for p in photos] if photos is not None else None
        return cls.from_transcript_json(data, visit_id=visit_id, photos=names)

    @classmethod
    def from_visit_json(cls, path: Path) -> VisitContext:
        """Build from a test-case `visit.json` (data/testcases/<id>/visit.json). Paths are relative to the repo."""
        visit = json.loads(Path(path).read_text(encoding="utf-8"))
        transcript = REPO_ROOT / visit["transcript"] if visit.get("transcript") else None
        photos = [REPO_ROOT / p for p in visit.get("photos", [])]
        return cls.from_files(transcript, photos, visit_id=visit.get("visitId", Path(path).parent.name))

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

    def has_photo(self, name: str) -> bool:
        """Fail closed: without a photo list no photo can be cited."""
        return self.photos is not None and Path(name).name in self.photos
