"""B2 vision classifier and the triage eval scorer, with a fake OpenAI client. No network."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from copilot.config import REPO_ROOT, Settings
from copilot.llm import LLM
from copilot.photos import triage
from copilot.photos.models import TriageVLM, VLMIssue
from copilot.photos.taxonomy import category_ids
from copilot.photos.vision import triage_prompt


def _vlm(primary="roof_overview", usable="good", issues=()):
    return TriageVLM(primary_category=primary, secondary_categories=[], description="d", subject_visible="full",
                     issues=[VLMIssue(type=t, affects_subject=True) for t in issues], usable=usable, confidence="high")


def test_prompt_lists_all_categories_and_has_version():
    p = triage_prompt()
    assert p.version and "{categories}" not in p.text
    assert all(f"`{c}`" in p.text for c in category_ids())


def test_schema_enum_is_the_category_list():
    enum = TriageVLM.model_json_schema()["properties"]["primary_category"]["enum"]
    assert enum == category_ids()


def test_model_classifier_end_to_end_with_fake_client(tmp_path: Path):
    from copilot.photos.vision import model_classifier

    class Fake:
        def parse(self, **kw):
            return SimpleNamespace(output_parsed=_vlm("meter_reading", "degraded", ["reflection"]),
                                   usage=SimpleNamespace(input_tokens=900, output_tokens=300,
                                                         output_tokens_details=SimpleNamespace(reasoning_tokens=200)))

    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path / "c", copilot_vision_model="fake",
                   copilot_vision_price_in_per_m=0.2, copilot_vision_price_out_per_m=1.25,
                   copilot_vision_reasoning_effort="low")
    p = tmp_path / "m.jpeg"
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (300, 400, 3), dtype=np.uint8)).save(p)
    classify = model_classifier(LLM(cfg, client=SimpleNamespace(responses=Fake())))
    a = triage.analyse(p, classify=classify)
    assert a.category == "meter_reading" and a.quality.usable == "degraded" and "reflection" in a.quality.issues
    assert a.triaged_by.model == "fake" and a.triaged_by.prompt_version == triage_prompt().version
    r = classify(p)  # second call: cache hit, original cost kept
    assert r.meta["cacheHit"] and r.meta["usd"] == 0 and r.meta["originalUsd"] > 0 and r.meta["reasoningTokens"] == 200


def _load_eval():
    spec = importlib.util.spec_from_file_location("triage_eval", REPO_ROOT / "eval" / "triage_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_eval_scorer(tmp_path: Path):
    ev = _load_eval()
    p = tmp_path / "x.jpeg"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (100, 100, 3), dtype=np.uint8)).save(p)

    def analysis(cat, issues=(), usable="good"):
        a = triage.analyse(p, classify=lambda _: triage.Classification(_vlm(cat, usable, issues)))
        return a.model_copy(update={"file": f"Gemini_Generated_Image_{cat[:6]}.jpeg"})

    e = lambda cat, issues=("none",), flags=(): ev.expected(
        {"category": cat, "quality_issues": list(issues), "red_flags": list(flags)})
    rows = [
        (e("roof_overview"), analysis("roof_overview")),
        (e("other"), analysis("wallbox")),                       # accepted alias
        (e("meter_reading", ["reflection"]), analysis("meter_cabinet_open", ["reflection"])),
        (e("roof_overview", ["finger"], ["Unusable photo: retake required"]), analysis("roof_overview", usable="unusable")),
    ]
    m = ev.score(rows)
    assert m["categoryTop1Count"] == 3 and m["confusions"][0]["expected"] == "meter_reading"
    assert m["issues"]["reflection"]["recall"] == 1.0 and m["issues"]["finger"]["recall"] == 0.0
    assert m["unusableRecall"] == 1.0 and m["falseUnusable"] == []


def test_undecodable_photo_is_unusable_without_a_model_call(tmp_path: Path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not a jpeg")
    good = tmp_path / "ok.jpg"
    Image.fromarray(np.random.default_rng(1).integers(60, 200, (120, 160, 3), dtype=np.uint8)).save(good)
    calls = []

    def classify(path):
        calls.append(Path(path).name)
        return triage.Classification(_vlm("roof_overview"))

    broken, ok = triage.run([bad, good], classify=classify, workers=2)  # one broken photo never fails the visit
    assert calls == ["ok.jpg"]  # a broken file is never sent to the model
    assert broken.file == "broken.jpg" and broken.quality.usable == "unusable"
    assert broken.quality.notes == ["cannot decode image"] and broken.quality.issues == []
    assert broken.category == "other" and broken.confidence == "low" and len(broken.sha256) == 64
    assert ok.category == "roof_overview" and ok.quality.usable == "good"
    flag = triage.photo_flags([broken])[0]  # the planner is told it was not used
    assert flag["category"] == "quality" and "cannot decode image" in flag["evidence"][0]["note"]


def test_two_unreadable_files_never_share_an_id(tmp_path: Path):
    """A file that cannot be read has no bytes to hash: the id comes from its name, so retake flags stay apart."""
    a, b = (triage.analyse(tmp_path / name) for name in ("gone-1.jpg", "gone-2.jpg"))  # neither file exists
    assert a.quality.usable == b.quality.usable == "unusable"
    assert a.quality.notes[0].startswith("cannot read file") and a.sha256 != b.sha256
