"""Pipeline (A3): ingest -> triage -> slots -> partial assembly, saved under out/runs. No network."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from copilot.config import REPO_ROOT
from copilot.llm import LLMResult
from copilot.photos import inspect as I
from copilot.photos import slots as S
from copilot.photos import triage
from copilot.photos.models import PhotoAnalysis, PhotoQuality, TriagedBy, TriageVLM
from copilot.pipeline import VisitInput, contract_errors, make_llm, run_visit, sources_analysed

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
needs_checklist = pytest.mark.skipif(not CHECKLIST.exists(), reason="run scripts/setup_data.py first")


def photos(tmp_path: Path, names: list[str]) -> list[Path]:
    rng = np.random.default_rng(1)
    out = []
    for n in names:
        p = tmp_path / n
        Image.fromarray(rng.integers(60, 200, (240, 320, 3), dtype=np.uint8)).save(p)
        out.append(p)
    return out


def visit(tmp_path: Path, names: list[str]) -> VisitInput:
    return VisitInput(visit_id="t1", checklist=json.loads(CHECKLIST.read_text(encoding="utf-8")),
                      photos=photos(tmp_path, names))


class FakeLLM:
    """Answers triage by file name; every photo with 'roof' in the name is a roof, the rest are 'other'."""

    def __init__(self):
        self.costs = SimpleNamespace(records=list)
        self.calls = []

    def vision_json(self, *, stage, image_path, schema, strong=False, effort=None, **kw):
        self.calls.append((stage, Path(image_path).name, strong, effort))
        if schema is TriageVLM:
            cat = "roof_overview" if "roof" in Path(image_path).name else "other"
            v = TriageVLM(primary_category=cat, secondary_categories=[], description="d", subject_visible="full",
                          issues=[], usable="good", confidence="high")
        elif schema is I.InspectVLM:
            v = I.InspectVLM(facts=[I.InspectFact(topic="roof.tile_type", value="slate", seen="present",
                                                  certainty="high", region=None, what_shows_it="slate roof")],
                             not_determinable=[], subject_issues=[])
        else:
            v = S.SlotCheckVLM(shows_subject="no", meets_requirement="not_applicable", reason="not it")
        return LLMResult(parsed=v, cache_hit=True, usd=0.0, model="fake")


@needs_checklist
def test_offline_run_is_contract_valid_and_saved(tmp_path):
    res = run_visit(visit(tmp_path, ["a.jpg", "b.jpg"]), mode="offline", out_root=tmp_path / "runs")
    assert res.run["contractErrors"] == [] and contract_errors(res.filled) == []
    names = {p.name for p in res.run_dir.iterdir()}
    assert {"triage.json", "slots.json", "fact_store.json", "filled_checklist.json", "run.json"} <= names
    stages = {s["stage"]: s["status"] for s in res.run["stages"]}
    assert stages["ingest"] == stages["triage"] == stages["slots"] == "done"
    # 7 item answering ran; offline nothing was analysed, so no Radio/Checkbox/Freetext item is claimed missing
    assert stages["item_answering"] == "done" and res.analysed == set()
    assert stages["photo_facts"] == "skipped" and "inspect.json" not in names  # offline: no model, no photo facts
    # 6 cross-check ran after both extractors and before the items are answered; offline it closes nothing
    order = [s["stage"] for s in res.run["stages"]]
    assert stages["cross_check"] == "done" and order.index("photo_facts") < order.index("cross_check") < order.index("assembly")
    cross = res.run["crossCheck"]
    assert cross["conflicts"] == [] and cross["closedTranscriptQuestions"] == 0
    # offline no photo was inspected: required photo topics wait for the inspector; with no transcript, no gap is
    # sent to the transcript (talk-only gaps go straight to the consultant)
    assert cross["openQuestions"]["inspector"] > 0 and cross["openQuestions"]["consultant"] > 0
    assert set(cross["openQuestions"]) == {"inspector", "consultant"}
    entry = next(s for s in res.run["stages"] if s["stage"] == "cross_check")
    assert entry["conflicts"] == 0 and entry["closedTranscriptQuestions"] == 0
    # 8 grounding ran on the photo answers: every placed file is a photo of this visit, so nothing changed
    assert stages["grounding"] == "done" and "grounding.json" in names
    assert stages["flag_rules"] == "done"  # 9 flag rules ran on the (empty) Fact Store
    assert res.run["grounding"]["statusChanged"] == 0 and res.run["grounding"]["evidenceDropped"] == 0
    # Offline: nothing was analysed, so every Radio, Checkbox and Freetext item is needs_human with no value (never
    # missing, never filled, never left out); Image items come from the slots and Signature items from assembly.
    assert res.run["answeredItems"] == len(res.filled["items"])
    talk = [i for i in res.filled["items"].values() if i["type"] in ("Radio", "Checkbox", "Freetext")]
    assert talk and all(i["status"] in ("needs_human", "not_applicable") and i["value"] is None for i in talk)
    assert any("not analysed in this run" in (i["note"] or "") for i in talk)
    assert all(i["status"] == "needs_human" and i["value"] is None
               for i in res.filled["items"].values() if i["type"] == "Signature")
    assert stages["assembly"] == "done" and res.run["checklist"]["segments"] > 0
    # Triage categories reached the Fact Store (announced-photo check).
    assert set(res.store.context.photo_categories) == {"a.jpg", "b.jpg"}


@needs_checklist
def test_offline_run_survives_an_undecodable_photo(tmp_path):
    v = visit(tmp_path, ["a.jpg"])
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not a jpeg")  # bypasses ingest (which refuses it): triage is the backstop
    v.photos.append(bad)
    res = run_visit(v, mode="offline", out_root=tmp_path / "runs")
    assert res.run["contractErrors"] == []
    assert all(s["status"] in ("done", "skipped") for s in res.run["stages"])
    by = {a.file: a for a in res.analyses}
    assert by["broken.jpg"].quality.usable == "unusable" and by["broken.jpg"].quality.notes == ["cannot decode image"]
    assert by["a.jpg"].quality.usable == "degraded" and by["a.jpg"].quality.metrics["width"] == 320  # processed normally
    assert res.run["photos"]["total"] == 2 and res.run["photos"]["unusable"] == 1
    assert all(p.file != "broken.jpg" for r in res.slots for p in r.placements)  # never placed in a slot
    assert any(f["category"] == "quality" and "broken.jpg" in f["text"] for f in res.filled["flags"])


@needs_checklist
def test_cascade_run_places_photos_and_flags_gaps(tmp_path):
    llm = FakeLLM()
    res = run_visit(visit(tmp_path, ["roof1.jpg", "misc.jpg"]), mode="cascade", llm=llm, out_root=None)
    assert res.run_dir is None and res.run["contractErrors"] == []
    roof = next(p for p in res.filled["photos"] if p["file"] == "roof1.jpg")
    assert roof["category"] == "roof_overview" and len(roof["slots"]) == 2  # both roof parts
    assert any(f["category"] == "missing" for f in res.filled["flags"])
    assert any(stage == "slot_check" and strong for stage, _, strong, _ in llm.calls)  # double-check ran
    # 4 photo facts: only the roof photo has photo topics; its fact is in the Fact Store, read by the strong model
    assert [(n, strong) for stage, n, strong, _ in llm.calls if stage == "inspect"] == [("roof1.jpg", True)]
    assert res.store.claim("roof:main", "roof.tile_type").value == "slate"
    assert res.run["photoFacts"]["facts"] == 1 and res.inspect.skipped[0]["file"] == "misc.jpg"


def test_not_applicable_slot_gives_no_answer_value_and_no_flags():
    s = S.Slot(part_id="p-hp", item_id="i-hp", path="1", item_title="HP outdoor", item_description="",
               part_title="HP outdoor", part_description="", categories=("hp_outdoor_location",), required=True,
               max_attachments=10)
    results = [S.SlotResult(slot=s, status="not_applicable")]
    answers = S.image_answers(results, [{"id": "i-hp", "type": "Image"}])
    assert answers[0]["status"] == "not_applicable" and answers[0]["confidence"] is None
    flags, followups = S.flags_and_followups(results)
    assert flags == [] and followups == []


def test_slots_run_respects_out_of_scope(monkeypatch):
    slots = [S.Slot(part_id=f"p{n}", item_id=f"i{n}", path=str(n), item_title=t, item_description="", part_title=t,
                    part_description="", categories=(c,), required=True, max_attachments=10)
             for n, (t, c) in enumerate([("Roof", "roof_overview"), ("HP outdoor", "hp_outdoor_location")])]
    monkeypatch.setattr(S, "load_slots", lambda items: (slots, []))
    a = PhotoAnalysis(file="hp.jpg", sha256="0" * 64, category="hp_outdoor_location",
                      categories=["hp_outdoor_location"], quality=PhotoQuality(blur_score=1, brightness=1, usable="good"),
                      confidence="high")
    calls = []
    results, _ = S.run([a], [], {"hp.jpg": Path("hp.jpg")}, check=lambda s, p: calls.append(s.item_id),
                       out_of_scope=lambda item_id: "declined" if item_id == "i1" else None)
    by = {r.slot.item_id: r for r in results}
    assert by["i1"].status == "not_applicable" and by["i1"].placements == [] and "declined" in by["i1"].notes[0]
    assert "i1" not in calls  # a declined product's slot is never double-checked (no money spent on it)
    assert by["i0"].status == "missing"  # the in-scope empty slot is still reported
    assert S.flags_and_followups([by["i1"]]) == ([], [])


def test_bad_input_is_refused_before_any_work(tmp_path):
    v = VisitInput(visit_id="x", checklist={}, photos=[tmp_path / "nope.jpg", tmp_path / "nope.jpg"])
    with pytest.raises(ValueError, match="photo not found"):
        run_visit(v, mode="offline", out_root=None)


def test_photo_flags_for_unusable_and_unclear_photos():
    def pa(file, usable="good", needs_human=False):
        return PhotoAnalysis(file=file, sha256=file.ljust(64, "0"), category="other", categories=["other"],
                             quality=PhotoQuality(blur_score=1, brightness=1, usable=usable, issues=["blur"]),
                             triaged_by=TriagedBy(needs_human=needs_human))
    flags = triage.photo_flags([pa("ok.jpg"), pa("bad.jpg", "unusable"), pa("dark.jpg", "degraded", True)],
                               already_flagged={"other.jpg"})
    assert [f["id"].split("-")[1] for f in flags] == ["unusable", "unclear"]
    assert triage.photo_flags([pa("bad.jpg", "unusable")], already_flagged={"bad.jpg"}) == []


def test_sources_analysed_from_the_stage_statuses():
    done = [{"stage": "photo_facts", "status": "done", "inspected": 3}, {"stage": "transcript_facts", "status": "partial"}]
    assert sources_analysed(done) == {"photo", "talk"}
    assert sources_analysed([{"stage": "photo_facts", "status": "done", "inspected": 0}]) == set(), "no photo was read"
    assert sources_analysed([{"stage": "photo_facts", "status": "skipped"},
                             {"stage": "transcript_facts", "status": "skipped"}]) == set()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0])
def test_non_finite_or_negative_max_usd_is_refused(tmp_path, bad):
    """`--max-usd nan` kept the full machine budget and turned cache-only off: refused in code and on the CLI."""
    from copilot import pipeline
    from copilot import refine as refine_mod

    for mode in ("offline", "cascade"):
        with pytest.raises(ValueError, match="max_usd"):
            make_llm(mode, bad)
    with pytest.raises(ValueError, match="max_usd"):
        run_visit(VisitInput(visit_id="t", checklist={}, photos=[]), mode="offline", max_usd=bad, out_root=None)
    for cli in (pipeline.main, refine_mod.main):
        with pytest.raises(SystemExit) as exc:
            cli([str(tmp_path / "visit.json"), "--max-usd", str(bad)])
        assert exc.value.code == 2  # argparse error, before any visit is read
    assert make_llm("offline", 0.0) is None and make_llm("offline", None) is None  # valid values unchanged


def test_planner_photos_fill_a_part_with_no_category_map_entry():
    """Review of the every-item change: the planner's photo for an unmapped part was only in the evidence."""
    from copilot.photos import slots as slotmod
    from copilot.pipeline import apply_planner_photos
    item = {"id": "img1", "type": "Image", "title": "Weird photos", "path": "0.0.0",
            "parts": [{"id": "pA", "title": "Some unmapped wording", "required": True}]}
    user = {"img1": {"itemId": "img1", "type": "Image", "status": "filled", "value": {"slots": {"pA": ["a.jpg"]}},
                     "evidence": [{"type": "user", "author": "P"}], "history": []}}
    (a,) = slotmod.image_answers(apply_planner_photos([], user, [item]), [item])
    assert a["status"] == "filled" and a["value"] == {"slots": {"pA": ["a.jpg"]}}
    assert apply_planner_photos([], {}, [item]) == []  # no planner photo: nothing is made up
