"""VisitInput: everything one visit brings (checklist, photos, transcript, voice notes), validated by the loaders in
copilot.ingest.load. Moved here from copilot.pipeline, which re-exports it (refine, eval and tests import it there)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from copilot.llm.audio import AUDIO_SUFFIXES

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass
class VisitInput:
    visit_id: str
    checklist: dict
    photos: list[Path]
    """Photo files; the file name is the evidence id everywhere, so names must be unique."""
    transcript: Path | None = None
    """A transcript in Reonic shape (a normalised copy under out/visits/<id>/inputs/ when the loader changed its form)."""
    voice_notes: dict[Path, Path] = field(default_factory=dict)
    """Audio file -> its speech-to-text JSON."""
    raw_voice_notes: list[Path] = field(default_factory=list)
    voice_languages: tuple[str, ...] = ()
    # Filled by the loaders (copilot.ingest.load). A VisitInput built directly (tests, refine) keeps the defaults.
    photo_sources: dict[str, str] = field(default_factory=dict)
    """Evidence name -> original path or upload name, only where they differ (renamed or copied photos)."""
    warnings: list[str] = field(default_factory=list)
    """Accepted with a change (normalised, slugged, ...): copied into run.json warnings."""
    load_problems: list[str] = field(default_factory=list)
    """Refused while loading; `problems()` returns these first."""

    @classmethod
    def from_visit_json(cls, path: Path) -> VisitInput:
        """A test-case visit.json (data/testcases/<id>/visit.json); its paths are relative to the repo.
        Never raises on bad input: see `problems()`."""
        from copilot.ingest.load import load_visit_json

        return load_visit_json(path)

    @classmethod
    def from_paths(cls, visit_id: str, checklist: Path | None, photos: list[Path],
                   transcript: Path | None = None) -> VisitInput:
        """Photos may be files or folders (read recursively, checked by content, see copilot.ingest.photos). No checklist =
        transcript-only run."""
        from copilot.ingest.load import load_paths

        return load_paths(visit_id, checklist, photos, transcript)

    def has_inputs(self) -> bool:
        """Something to analyse: photos, a transcript or a voice note."""
        return bool(self.photos or self.transcript or self.voice_notes or self.raw_voice_notes)

    def problems(self, *, allow_empty: bool = False) -> list[str]:
        """Everything that makes this input unusable, all at once (empty = usable). `run_visit` refuses a visit with
        problems before any work. `allow_empty`: a visit with nothing to analyse yet is fine (the API creates a visit
        first and takes its files later, POST /api/visits/{id}/inputs)."""
        out = list(self.load_problems)
        out += [f"photo not found: {p}" for p in self.photos if not p.is_file()]
        names = [p.name for p in self.photos]
        out += [f"two photos share the file name {n}" for n in sorted({n for n in names if names.count(n) > 1})]
        if self.transcript and not self.transcript.is_file():
            out.append(f"transcript not found: {self.transcript}")
        for audio, sidecar in self.voice_notes.items():
            if not audio.is_file():
                out.append(f"voice note not found: {audio}")
            if not sidecar.is_file():
                out.append(f"voice note transcript not found: {sidecar}")
        out += [f"voice note not found: {path}" for path in self.raw_voice_notes if not path.is_file()]
        out += [f"voice note {path.name} has an unsupported audio format; use {', '.join(sorted(AUDIO_SUFFIXES))}"
                for path in self.raw_voice_notes if path.suffix.lower() not in AUDIO_SUFFIXES]
        if not allow_empty and not self.has_inputs():
            skipped = [w for w in self.warnings if w.endswith("; skipped")]
            out.append("nothing to analyse: give photos, a transcript or a voice note"
                       + (f" ({'; '.join(skipped[:5])})" if skipped else ""))
        names = [p.name for p in [*self.voice_notes, *self.raw_voice_notes]]
        out += [f"two voice notes share the filename {n}" for n in sorted({n for n in names if names.count(n) > 1})]
        return list(dict.fromkeys(out))  # a loader problem and the same check here are reported once
