"""Instant photo feedback for the installer (`POST /api/visits/{id}/photos/check`): is this photo good enough, and if
not, what to do on the spot. Nothing is stored and no run starts.

- `code`: the quality metrics and code gates of copilot.photos.quality only (blur, dark, blown-out area). Fast, $0.
  `good` here means no code gate fired; the subject is not checked.
- `full`: the triage stage's own per-photo analysis (`copilot.photos.triage.analyse` with the classifier run_visit
  builds: same mode, same prompt, same cache keys), so the model answer is cached and the later run of the same bytes
  is a cache hit (no second payment). When the model cannot answer (spending off and not cached, the budget guard,
  no model settings, an offline server) the photo falls back to the code result with `checkedBy: "code"` and a note.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from copilot.photos import triage
from copilot.photos.quality import code_gates, compute_metrics
from copilot.photos.taxonomy import load_categories

ClassifierFactory = Callable[[str, float | None], Any]
"""`factory(mode, max_usd) -> classifier | None` (a `triage.Classifier`; tests inject a fake)."""

PROBLEMS: dict[str, tuple[str, str]] = {
    "blur": ("The photo is blurred.", "Hold the phone still, tap to focus and take it again."),
    "dark": ("The photo is too dark.", "Turn on a light or use the flash."),
    "reflection": ("Strong glare or reflection.", "Change the angle to avoid reflections."),
    "overexposed": ("Part of the photo is blown out (too bright).",
                    "Avoid direct light or the flash on shiny surfaces and take it again."),
    "finger": ("A finger covers part of the photo.", "Keep your fingers away from the lens."),
    "obstructed": ("Something is in front of the subject.", "Move the obstacle or step to the side."),
    "partial_view": ("Part of the subject is cut off.", "Step back so all of it is in the picture."),
    "ai_text_artifact": ("The text or numbers in the photo look garbled and cannot be read.",
                         "Move closer so the text is sharp."),
}
SUBJECT = {"partial": ("Part of the subject is cut off.", "Step back so all of it is in the picture."),
           "not_visible": ("The subject is not visible.", "Point the camera at the subject and take it again.")}
UNUSABLE = ("The photo cannot be used.", "Take it again.")


def _titles() -> dict[str, str]:
    return {c.id: c.title for c in load_categories()}


def _sentences(issues: list[str], subject: str | None, usable: str) -> tuple[list[str], list[str]]:
    pairs = [PROBLEMS[i] for i in issues if i in PROBLEMS]
    if subject in SUBJECT and SUBJECT[subject] not in pairs:
        pairs.append(SUBJECT[subject])
    if usable == "unusable" and not pairs:
        pairs.append(UNUSABLE)
    problems = list(dict.fromkeys(p for p, _t in pairs))
    tips = list(dict.fromkeys(t for _p, t in pairs))
    return problems, tips


def code_check(name: str, path: Path, note: str | None = None) -> dict[str, Any]:
    """The code-only verdict: unusable when a hard gate fired, degraded on any other code issue, else good."""
    try:
        metrics = compute_metrics(path)
    except (OSError, ValueError):
        problems, tips = _sentences([], None, "unusable")
        return {"name": name, "usable": "unusable", "issues": [], "problems": problems, "tips": tips, "shows": None,
                "description": None, "subjectVisible": None, "checkedBy": "code", "costSafety": None,
                "notes": ["cannot decode image"]}
    issues, unusable, notes = code_gates(metrics)
    usable = "unusable" if unusable else ("degraded" if issues else "good")
    problems, tips = _sentences(sorted(issues), None, usable)
    return {"name": name, "usable": usable, "issues": sorted(issues), "problems": problems, "tips": tips,
            "shows": None, "description": None, "subjectVisible": None, "checkedBy": "code", "costSafety": None,
            "notes": [*([note] if note else []), *notes]}


def full_check(files: list[tuple[str, Path]], classifier: Any, max_usd: float | None,
               workers: int = 4) -> list[dict[str, Any]]:
    """The triage analysis per photo (in parallel). A photo the model could not answer falls back to `code_check`."""
    seen: dict[str, Any] = {}

    def classify(path: Path):
        try:
            res = classifier(path)
        except Exception as exc:
            seen[path.name] = exc
            raise
        seen[path.name] = res
        return res

    analyses = triage.run([p for _n, p in files], classify=classify, workers=workers)
    titles = _titles()
    out = []
    for (name, path), a in zip(files, analyses, strict=True):
        res = seen.get(path.name)
        if res is None or isinstance(res, Exception) or getattr(res, "vlm", None) is None:
            why = f"{type(res).__name__}: {res}" if isinstance(res, Exception) else getattr(res, "error", None)
            out.append(code_check(name, path, note="checked by code only: the photo model gave no answer"
                                  + (f" ({str(why)[:160]})" if why else "")))
            continue
        vlm = res.vlm
        issues = list(a.quality.issues)
        problems, tips = _sentences(issues, vlm.subject_visible, a.quality.usable)
        meta = res.meta or {}
        out.append({"name": name, "usable": a.quality.usable, "issues": issues, "problems": problems, "tips": tips,
                    "shows": titles.get(a.category, a.category.replace("_", " ")),
                    "description": a.description or None, "subjectVisible": vlm.subject_visible,
                    "checkedBy": "model",
                    "costSafety": {"maxUsd": max_usd, "cacheHit": bool(meta.get("cacheHit")),
                                   "newSpendUsd": round(float(meta.get("usd") or 0.0), 4)},
                    "notes": list(a.quality.notes)})
    return out


SUFFIX = {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}


def temp_names(uploads: list[tuple[bytes, str]]) -> list[str]:
    """Unique file names for the temp copies of (bytes, format): position and content hash, the format's suffix."""
    return [f"{i:03d}-{hashlib.sha256(data).hexdigest()[:16]}{SUFFIX.get(fmt, '.jpg')}"
            for i, (data, fmt) in enumerate(uploads)]
