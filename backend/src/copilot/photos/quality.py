"""Photo quality in code (task B1): metrics, hard gates and the rules that merge them with the vision model.

Calibrated on the 48 catalog photos (spike 2026-12-11, docs/research/photo-pipeline.md):
- Laplacian variance depends on content: a sharp close-up of a smooth meter display scores 76, a motion-blurred
  meter 175. So it is only a gate for extreme cases (the finger + blur + flare photo scores 16; next lowest 74).
- Saturated blobs catch strong flare (0.115 on the flare photo) but small blobs also appear on bright walls and
  lamps, so only large ones count.
- Mean brightness below 75 is dark in every case seen; dim but readable rooms (80-110) need the model.
Everything subtler (finger, obstruction, partial blur, glare on the subject) is left to the vision model.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

from copilot.photos.models import PhotoIssue, TriageVLM, Usable

ANALYSIS_LONG_SIDE = 1024
UNUSABLE_MAX_LAPLACIAN_VAR = 40.0
UNUSABLE_MIN_SATURATED_BLOB = 0.08
DARK_MAX_MEAN_BRIGHTNESS = 75.0
SATURATED_LEVEL = 250


@dataclass(frozen=True)
class QualityMetrics:
    laplacian_var: float
    laplacian_tile_median: float
    brightness_mean: float
    dark_fraction: float
    saturated_blob: float
    width: int
    height: int

    def as_dict(self) -> dict[str, float]:
        return {k: round(float(v), 4) for k, v in asdict(self).items()}


def _load_bgr(path: Path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)  # works with non-ASCII Windows paths, unlike cv2.imread
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"cannot decode image: {path}")
    return img


def compute_metrics(path: Path) -> QualityMetrics:
    img = _load_bgr(path)
    h, w = img.shape[:2]
    scale = ANALYSIS_LONG_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    gh, gw = gray.shape
    tiles = [lap[i * gh // 4:(i + 1) * gh // 4, j * gw // 4:(j + 1) * gw // 4].var() for i in range(4) for j in range(4)]
    sat = (gray >= SATURATED_LEVEL).astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(sat)
    blob = float(stats[1:, cv2.CC_STAT_AREA].max()) / gray.size if n > 1 else 0.0
    return QualityMetrics(
        laplacian_var=float(lap.var()), laplacian_tile_median=float(np.median(tiles)),
        brightness_mean=float(gray.mean()), dark_fraction=float((gray < 40).mean()), saturated_blob=blob,
        width=w, height=h,
    )


@dataclass(frozen=True)
class Verdict:
    issues: list[PhotoIssue]
    usable: Usable
    notes: list[str]


def code_gates(m: QualityMetrics) -> tuple[set[str], bool, list[str]]:
    """Issues and the unusable decision that code alone can make with confidence."""
    issues: set[str] = set()
    notes: list[str] = []
    unusable = False
    if m.laplacian_var < UNUSABLE_MAX_LAPLACIAN_VAR:
        issues.add("blur")
        unusable = True
        notes.append(f"code: extreme blur (Laplacian variance {m.laplacian_var:.0f} < {UNUSABLE_MAX_LAPLACIAN_VAR:.0f})")
    if m.saturated_blob > UNUSABLE_MIN_SATURATED_BLOB:
        issues.add("overexposed")
        unusable = True
        notes.append(f"code: large blown-out area ({m.saturated_blob:.1%} of the image)")
    if m.brightness_mean < DARK_MAX_MEAN_BRIGHTNESS:
        issues.add("dark")
        notes.append(f"code: dark (mean brightness {m.brightness_mean:.0f} < {DARK_MAX_MEAN_BRIGHTNESS:.0f})")
    return issues, unusable, notes


def merge(m: QualityMetrics, vlm: TriageVLM | None) -> Verdict:
    """Combine code gates with the model's judgement. Unsure always means degraded, never good."""
    issues, unusable, notes = code_gates(m)
    if vlm is None:
        notes.append("no model judgement: quality not fully checked")
        usable: Usable = "unusable" if unusable else "degraded"
        return Verdict(sorted(issues), usable, notes)  # type: ignore[arg-type]

    issues |= {i.type for i in vlm.issues}
    if unusable or vlm.usable == "unusable":
        usable = "unusable"
    elif (vlm.usable == "degraded" or vlm.subject_visible != "full" or vlm.confidence == "low"
          or any(i.affects_subject for i in vlm.issues) or "dark" in issues):
        usable = "degraded"
    else:
        usable = "good"
    if vlm.subject_visible != "full":
        notes.append(f"model: subject {vlm.subject_visible.replace('_', ' ')}")
    hits = [i.type for i in vlm.issues if i.affects_subject]
    if hits:
        notes.append("model: " + ", ".join(sorted(set(hits))) + " on the main subject")
    return Verdict(sorted(issues), usable, notes)  # type: ignore[arg-type]


def categories_from(vlm: TriageVLM | None, fallback: str = "other") -> list[str]:
    """Primary first, then at most two different secondary categories (schema limits are enforced here)."""
    if vlm is None:
        return [fallback]
    out = [vlm.primary_category]
    for c in vlm.secondary_categories:
        if c not in out:
            out.append(c)
        if len(out) == 3:
            break
    return out
