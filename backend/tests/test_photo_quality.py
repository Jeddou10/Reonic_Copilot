"""Photo quality (B1) and offline triage. Merge rules are pure; real-photo checks skip without data/raw. No network."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from copilot.config import settings
from copilot.fusion.context import VisitContext
from copilot.photos import triage
from copilot.photos.models import TriageVLM, VLMIssue
from copilot.photos.quality import (
    DARK_MAX_MEAN_BRIGHTNESS,
    UNUSABLE_MAX_LAPLACIAN_VAR,
    QualityMetrics,
    categories_from,
    compute_metrics,
    merge,
)

IMAGES = settings.data_raw / "images"
needs_raw = pytest.mark.skipif(not IMAGES.exists(), reason="run scripts/setup_data.py first")


def metrics(lap=500.0, mean=120.0, blob=0.0) -> QualityMetrics:
    return QualityMetrics(laplacian_var=lap, laplacian_tile_median=lap, brightness_mean=mean, dark_fraction=0.0,
                          saturated_blob=blob, width=1408, height=768)


def vlm(usable="good", visible="full", conf="high", issues=(), primary="roof_overview", secondary=()) -> TriageVLM:
    return TriageVLM(primary_category=primary, secondary_categories=list(secondary), description="A roof.",
                     subject_visible=visible, issues=[VLMIssue(type=t, affects_subject=a) for t, a in issues],
                     usable=usable, confidence=conf)


# ------------------------------------------------------------------------------------------ merge rules

def test_clean_photo_with_confident_model_is_good():
    v = merge(metrics(), vlm())
    assert (v.usable, v.issues) == ("good", [])


def test_extreme_blur_or_flare_is_unusable_even_if_model_says_good():
    assert merge(metrics(lap=UNUSABLE_MAX_LAPLACIAN_VAR - 1), vlm()).usable == "unusable"
    v = merge(metrics(blob=0.2), vlm())
    assert v.usable == "unusable" and "overexposed" in v.issues


def test_model_unusable_wins():
    assert merge(metrics(), vlm(usable="unusable")).usable == "unusable"


@pytest.mark.parametrize("kw", [{"usable": "degraded"}, {"visible": "partial"}, {"conf": "low"},
                                {"issues": [("reflection", True)]}])
def test_any_doubt_gives_degraded(kw):
    assert merge(metrics(), vlm(**kw)).usable == "degraded"


def test_issue_off_subject_is_listed_but_keeps_good():
    v = merge(metrics(), vlm(issues=[("obstructed", False)]))
    assert v.usable == "good" and v.issues == ["obstructed"]


def test_code_dark_gate_degrades():
    v = merge(metrics(mean=DARK_MAX_MEAN_BRIGHTNESS - 5), vlm())
    assert "dark" in v.issues and v.usable == "degraded"


def test_without_model_never_good():
    assert merge(metrics(), None).usable == "degraded"
    assert merge(metrics(lap=5), None).usable == "unusable"


def test_categories_primary_first_dedup_max_three():
    v = vlm(primary="scaffolding_area", secondary=["scaffolding_area", "hp_outdoor_location", "roof_overview", "other"])
    assert categories_from(v) == ["scaffolding_area", "hp_outdoor_location", "roof_overview"]
    assert categories_from(None) == ["other"]


# ------------------------------------------------------------------------------------------ metrics on images

def test_flat_image_is_unusable_and_noise_is_not(tmp_path: Path):
    flat = tmp_path / "flat.jpeg"
    Image.new("RGB", (1408, 768), (128, 128, 128)).save(flat)
    rng = np.random.default_rng(0)
    noisy = tmp_path / "noisy.png"
    Image.fromarray(rng.integers(0, 255, (768, 1408, 3), dtype=np.uint8)).save(noisy)
    assert merge(compute_metrics(flat), None).usable == "unusable"
    assert compute_metrics(noisy).laplacian_var > 1000


def test_offline_run_and_context(tmp_path: Path):
    p = tmp_path / "a.jpeg"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (300, 400, 3), dtype=np.uint8)).save(p)
    out = triage.run([p], run_dir=tmp_path / "run")
    assert out[0].category == "other" and out[0].quality.usable == "degraded" and out[0].confidence == "low"
    saved = json.loads((tmp_path / "run" / "triage.json").read_text(encoding="utf-8"))
    assert saved["photos"][0]["file"] == "a.jpeg" and "blurScore" in saved["photos"][0]["quality"]
    ctx = VisitContext(photos={"a.jpeg"})
    triage.apply_to_context(ctx, out)
    assert ctx.photo_categories == {"a.jpeg": ["other"]}


def test_model_failure_degrades_instead_of_crashing(tmp_path: Path):
    p = tmp_path / "a.jpeg"
    Image.fromarray(np.random.default_rng(2).integers(0, 255, (300, 400, 3), dtype=np.uint8)).save(p)

    def boom(_):
        raise RuntimeError("rate limited")

    a = triage.analyse(p, classify=boom)
    assert a.category == "other" and a.quality.usable == "degraded"
    assert any("rate limited" in n for n in a.quality.notes)


def test_classifier_result_is_used(tmp_path: Path):
    p = tmp_path / "a.jpeg"
    Image.fromarray(np.random.default_rng(3).integers(0, 255, (300, 400, 3), dtype=np.uint8)).save(p)
    a = triage.analyse(p, classify=lambda _: triage.Classification(vlm(secondary=["solar_thermal"]), "m", "1"))
    assert a.categories == ["roof_overview", "solar_thermal"] and a.quality.usable == "good"
    assert a.triaged_by.model == "m" and a.summary()["quality"]["usable"] == "good"


# ------------------------------------------------------------------------------------------ real catalog photos

def _photo(short: str) -> Path:
    return IMAGES / f"Gemini_Generated_Image_{short}.jpeg"


@needs_raw
def test_finger_flare_photo_is_unusable_by_code():
    assert merge(compute_metrics(_photo("fyapcnfyapcnfyap")), None).usable == "unusable"


@needs_raw
def test_dark_basement_flagged_dark():
    assert "dark" in merge(compute_metrics(_photo("z587n9z587n9z587")), None).issues


@needs_raw
def test_code_gates_mark_no_other_catalog_photo_unusable():
    """Calibration guard: hard gates must not throw away good photos (sharp close-ups of smooth displays)."""
    unusable = sorted(p.name[23:29] for p in IMAGES.glob("*.jpeg")
                      if merge(compute_metrics(p), None).usable == "unusable")
    assert unusable == ["fyapcn"]
