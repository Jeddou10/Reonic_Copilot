"""Stage 2, photo triage (tasks B1 + B2): what each photo shows and whether it is good enough.

`run(photos)` works offline (code metrics only, category `other`, usable at most `degraded`) so the pipeline can
include this stage before any model is configured. Pass `classify=` (see `copilot.photos.vision`) to add the
vision model's category and quality judgement. One failing photo never fails the visit: a file that cannot be read
or decoded is `unusable` with a note, without a model call (ingest normally refuses such files; this is the backstop).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2

from copilot.fusion.context import VisitContext
from copilot.llm.tracing import context_map
from copilot.photos.models import PhotoAnalysis, PhotoQuality, TriagedBy, TriageVLM
from copilot.photos.quality import QualityMetrics, categories_from, compute_metrics, merge
from copilot.photos.taxonomy import FALLBACK


@dataclass(frozen=True)
class Classification:
    vlm: TriageVLM | None
    model: str | None = None
    prompt_version: str | None = None
    error: str | None = None
    meta: dict = field(default_factory=dict)
    """Cost and token info from the model call, for the eval report."""
    notes: list[str] = field(default_factory=list)
    """Shown with the photo, e.g. why the cascade escalated to the strong model."""
    escalations: list[str] = field(default_factory=list)
    needs_human: bool = False


Classifier = Callable[[Path], Classification]


def unreadable(path: Path, note: str) -> PhotoAnalysis:
    """A photo that cannot be read or decoded: unusable, zeroed metrics, fallback category, no model call (sending a
    broken file to the model is wasted spend). No quality issue is claimed: the note says what is wrong."""
    try:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:  # no bytes to hash: use the name, so two unreadable files never share an id
        sha = hashlib.sha256(f"unreadable:{path.name}".encode()).hexdigest()
    zero = QualityMetrics(0.0, 0.0, 0.0, 0.0, 0.0, 0, 0)
    return PhotoAnalysis(
        file=path.name, sha256=sha, category=FALLBACK, categories=[FALLBACK],
        quality=PhotoQuality(blur_score=0.0, brightness=0.0, metrics=zero.as_dict(), issues=[], usable="unusable",
                             notes=[note[:300]]),
        confidence="low",
    )


def analyse(path: Path, classify: Classifier | None = None) -> PhotoAnalysis:
    path = Path(path)
    try:
        metrics = compute_metrics(path)
    except OSError as exc:  # vanished or locked file
        return unreadable(path, f"cannot read file ({exc.strerror or type(exc).__name__})")
    except (ValueError, cv2.error):  # truncated, corrupt or not an image at all
        return unreadable(path, "cannot decode image")
    result = Classification(vlm=None)
    if classify is not None:
        try:
            result = classify(path)
        except Exception as exc:  # noqa: BLE001 - a model failure must degrade, not crash, the visit
            result = Classification(vlm=None, error=f"{type(exc).__name__}: {exc}")
    verdict = merge(metrics, result.vlm)
    notes = list(verdict.notes) + list(result.notes)
    if result.error:
        notes.append(f"triage model failed: {result.error}"[:300])
    cats = categories_from(result.vlm, FALLBACK)
    return PhotoAnalysis(
        file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), category=cats[0], categories=cats,
        description=result.vlm.description[:200] if result.vlm else "",
        quality=PhotoQuality(blur_score=round(metrics.laplacian_var, 1), brightness=round(metrics.brightness_mean, 1),
                             metrics=metrics.as_dict(), issues=verdict.issues, usable=verdict.usable, notes=notes),
        confidence=result.vlm.confidence if result.vlm else "low",
        triaged_by=TriagedBy(model=result.model, prompt_version=result.prompt_version,
                             escalations=list(result.escalations), needs_human=result.needs_human),
    )


def run(photos: Iterable[Path], classify: Classifier | None = None, workers: int = 4,
        run_dir: Path | None = None) -> list[PhotoAnalysis]:
    """Triage every photo (in parallel), in input order. Writes `triage.json` into `run_dir` when given."""
    paths = [Path(p) for p in photos]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        out = list(context_map(pool, lambda p: analyse(p, classify), paths))  # keeps the trace in threads
    if run_dir is not None:
        save(out, Path(run_dir))
    return out


def save(analyses: list[PhotoAnalysis], run_dir: Path) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "triage.json"
    payload = {"stage": "triage", "createdAt": datetime.now().isoformat(timespec="seconds"),
               "photos": [a.dump() for a in analyses]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def apply_to_context(ctx: VisitContext, analyses: list[PhotoAnalysis]) -> None:
    """Give the Fact Store the categories (announced-photo check). Unusable photos keep theirs: a blurry
    nameplate photo is still 'taken'; the poor-quality flag asks for a retake."""
    ctx.set_photo_categories({a.file: list(a.categories) for a in analyses})  # validated setter from #13


def photo_flags(analyses: list[PhotoAnalysis], already_flagged: set[str] = frozenset()) -> list[dict]:
    """Photo-level flags the planner must see even when other photos fill the slots: unusable photos (not used
    anywhere) and photos no model could classify with confidence. Files in `already_flagged` are skipped."""
    flags = []
    for a in analyses:
        if a.file in already_flagged:
            continue
        if a.quality.usable == "unusable":
            why = ", ".join(a.quality.issues) or "see notes"
            flags.append({"id": f"photo-unusable-{a.sha256[:8]}", "level": "low", "category": "quality",
                          "text": f"Photo {a.file} is unusable ({why}) and was not used.",
                          "evidence": [{"type": "photo", "file": a.file, "note": "; ".join(a.quality.notes)[:300]}],
                          "suggestedAction": "Retake it if it showed something needed for planning."})
        elif a.triaged_by.needs_human:
            flags.append({"id": f"photo-unclear-{a.sha256[:8]}", "level": "low", "category": "quality",
                          "text": f"No model could tell with confidence what photo {a.file} shows "
                                  f"(best guess: {a.category}).",
                          "evidence": [{"type": "photo", "file": a.file, "note": a.description[:200]}],
                          "suggestedAction": "Look at the photo and sort it by hand."})
    return flags
