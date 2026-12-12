"""Stage 10 Refine: planner edits and added photos, rerun only what changed. Offline runs, no model calls."""
from __future__ import annotations

import json

import pytest

from copilot.config import REPO_ROOT
from copilot.pipeline import VisitInput, contract_errors, run_visit
from copilot.refine import Edit, refine, user_answer

VISIT = REPO_ROOT / "data" / "testcases" / "c-001-hoffmann-heatpump" / "visit.json"
pytestmark = pytest.mark.skipif(not VISIT.is_file() or not (REPO_ROOT / "data" / "raw" / "images").is_dir(),
                                reason="test visit or raw photos not available")


@pytest.fixture(scope="module")
def first():
    return run_visit(VisitInput.from_visit_json(VISIT), mode="offline", out_root=None)


def item_by(first, title_start, kind=None):
    return next(i for i in first.items if i.get("title", "").startswith(title_start) and (kind is None or i["type"] == kind))


def part(item, text):
    return next(p["id"] for p in item["parts"] if p.get("text", "").strip().lower() == text)


def test_radio_edit_becomes_a_user_answer_and_a_store_correction(first):
    listed = item_by(first, "Is the building listed", "Radio")
    new, rep = refine(first, [Edit(listed["id"], author="Planner", value={"partIds": [part(listed, "yes")]})],
                      mode="offline")
    a = new.filled["items"][listed["id"]]
    assert a["status"] == "filled" and a["value"]["partIds"] == [part(listed, "yes")] and a["confidence"] == 1.0
    assert a["evidence"][0]["type"] == "user" and a["evidence"][0]["author"] == "Planner"
    assert rep.store_corrections == [{"itemId": listed["id"], "topic": "property.listed_building", "value": True,
                                      "ok": True, "reasons": []}]
    claim = new.store.claim("property:main", "property.listed_building")
    assert claim.status == "resolved" and claim.value is True
    assert any(f["id"].startswith("rule-listed_building") for f in new.filled["flags"])  # flag rules followed the edit
    assert rep.flags_added and rep.changed_items[0]["itemId"] == listed["id"]
    # only the code stages ran again
    assert rep.reran == ["cross_check", "item_answering", "flag_rules", "grounding", "assembly"]
    assert rep.reused == ["triage", "slots", "photo_facts", "transcript_facts"]
    assert new.run["contractErrors"] == [] and contract_errors(new.filled) == []
    assert new.run["llm"]["calls"] == 0


def test_previous_result_is_not_changed(first):
    listed = item_by(first, "Is the building listed", "Radio")
    before_items = dict(first.filled["items"])
    refine(first, [Edit(listed["id"], author="Planner", value={"partIds": [part(listed, "yes")]})], mode="offline")
    assert first.filled["items"] == before_items and first.user_answers == {}
    claim = first.store.claim("property:main", "property.listed_building")
    assert claim is None or claim.value is not True


@pytest.mark.parametrize("edit_kwargs, reason", [
    ({"item_id": "nope", "value": {"partIds": ["x"]}}, "unknown item"),
    ({"value": {"partIds": ["not-a-part"]}}, "option ids not in this item"),
    ({"value": {"partIds": []}}, "non-empty list"),
    ({"status": "missing"}, "status must be one of"),
    ({"author": " "}, "needs an author"),
])
def test_bad_edits_are_rejected_and_change_nothing(first, edit_kwargs, reason):
    listed = item_by(first, "Is the building listed", "Radio")
    kw = {"item_id": listed["id"], "author": "Planner", "value": {"partIds": [part(listed, "yes")]}, **edit_kwargs}
    new, rep = refine(first, [Edit(**kw)], mode="offline")
    assert not rep.applied and reason in rep.rejected[0]["reason"]
    assert new.filled["items"] == first.filled["items"] and not rep.store_corrections


def test_radio_takes_one_option_and_signatures_are_not_editable(first):
    listed = item_by(first, "Is the building listed", "Radio")
    sig = next(i for i in first.items if i["type"] == "Signature")
    _, rep = refine(first, [Edit(listed["id"], "P", {"partIds": [p["id"] for p in listed["parts"]]}),
                            Edit(sig["id"], "P", {"text": "x"})], mode="offline")
    assert [r["reason"] for r in rep.rejected] == ["a Radio item takes exactly one option",
                                                   "Signature items are signed on the device"]


def test_option_shared_by_several_values_is_not_a_store_correction(first):
    """The tile type's 'other' option holds slate, metal, bitumen...: the item is set, the store is not guessed."""
    tile = item_by(first, "Tile type", "Radio")
    other = next(pid for k, pid in first.item_map.get(tile["id"]).value_map.items() if k == "other")
    new, rep = refine(first, [Edit(tile["id"], "Planner", {"partIds": [other]})], mode="offline")
    assert rep.applied and not rep.store_corrections
    assert new.filled["items"][tile["id"]]["status"] == "filled"


def test_two_topic_freetext_edit_settles_its_rule_flag(first):
    """A Freetext answer on two topics (passage width and height) is no store correction: the "passage not measured"
    reminder about it must still go once the planner has answered (fast check M1: corrections ripple)."""
    passage = item_by(first, "What are the dimensions of the narrowest", "Freetext")
    flag = next(f for f in first.filled["flags"] if f["id"] == "rule-access_too_narrow")
    assert passage["id"] in flag["itemIds"]
    new, rep = refine(first, [Edit(passage["id"], "Planner", {"text": "75 cm wide, 190 cm high"})], mode="offline")
    assert rep.applied and not rep.store_corrections
    assert "rule-access_too_narrow" not in {f["id"] for f in new.filled["flags"]}
    assert "rule-access_too_narrow" in rep.flags_removed
    assert not any(passage["id"] in q.get("itemIds", []) for q in new.filled["followUps"])
    assert new.run["contractErrors"] == []


def test_image_edit_settles_its_photo_flags_and_checks_files(first):
    missing = [f for f in first.filled["flags"] if f["id"].startswith("photo-missing-")]
    assert missing, "c-001 should have a required photo missing"
    iid = missing[0]["itemIds"][0]
    item = next(i for i in first.items if i["id"] == iid)
    photo = first.visit.photos[0].name
    empty = [p["id"] for p in item["parts"] if p.get("required")
             and not first.filled["items"].get(iid, {}).get("value", {}).get("slots", {}).get(p["id"])]
    new, rep = refine(first, [Edit(iid, "Consultant", {"slots": {pid: [photo] for pid in empty}})], mode="offline")
    a = new.filled["items"][iid]
    assert a["status"] == "filled" and all(a["value"]["slots"][pid] == [photo] for pid in empty)
    assert {"type": "photo", "file": photo} in a["evidence"] and a["evidence"][0]["type"] == "user"
    assert all(f"photo-missing-{pid[:8]}" in rep.flags_removed for pid in empty)
    assert not any(iid in q.get("itemIds", []) for q in new.filled["followUps"])
    _, rep2 = refine(first, [Edit(iid, "Consultant", {"slots": {empty[0]: ["elsewhere.jpg"]}})], mode="offline")
    assert "not photos of this visit" in rep2.rejected[0]["reason"]


def test_review_image_edit_changes_only_the_slots_it_names(first):
    """Two required photo slots: filling one leaves the item missing with the other slot's flag; a second edit on
    the other slot keeps the first photo."""
    item = next(i for i in first.items if i["type"] == "Image"
                and sum(bool(p.get("required")) for p in i["parts"]) >= 2
                and not any((first.filled["items"].get(i["id"], {}).get("value") or {}).get("slots", {}).values()))
    a_part, b_part = [p["id"] for p in item["parts"] if p.get("required")][:2]
    photos = [p.name for p in first.visit.photos[:2]]
    one, _ = refine(first, [Edit(item["id"], "C", {"slots": {a_part: [photos[0]]}})], mode="offline")
    a = one.filled["items"][item["id"]]
    assert a["status"] == "missing" and a["value"]["slots"][a_part] == [photos[0]] and not a["value"]["slots"][b_part]
    ids = {f["id"] for f in one.filled["flags"]}
    assert f"photo-missing-{b_part[:8]}" in ids and f"photo-missing-{a_part[:8]}" not in ids
    two, _ = refine(one, [Edit(item["id"], "C", {"slots": {b_part: [photos[1]]}})], mode="offline")
    b = two.filled["items"][item["id"]]
    assert b["status"] == "filled" and b["value"]["slots"][a_part] == [photos[0]]
    assert b["value"]["slots"][b_part] == [photos[1]] and len(b["history"]) == 2


def test_review_setting_a_value_again_wins_again(first):
    listed = item_by(first, "Is the building listed", "Radio")
    yes, no = part(listed, "yes"), part(listed, "no")
    new, rep = refine(first, [Edit(listed["id"], "P", {"partIds": [v]}) for v in (yes, no, yes)], mode="offline")
    assert new.store.claim("property:main", "property.listed_building").value is True
    assert any(f["id"].startswith("rule-listed_building") for f in new.filled["flags"])
    assert all(c["ok"] for c in rep.store_corrections) and len(rep.store_corrections) == 3


def test_review_whole_group_item_is_not_written_to_one_entity(first):
    both = item_by(first, "If meters are merged", "Freetext")
    assert first.item_map.get(both["id"]).entity_selector.startswith("all ")
    new, rep = refine(first, [Edit(both["id"], "P", {"text": "1EMH0012345 and 1EMH0067890"})], mode="offline")
    assert rep.applied and not rep.store_corrections
    claim = new.store.claim("meter:main", "meter.number")
    assert claim is None or "AND" not in str(claim.value).upper()


def test_not_applicable_and_second_refine_keeps_first_edit_with_history(first):
    listed = item_by(first, "Is the building listed", "Radio")
    comp = item_by(first, "Competing offer", "Radio")
    one, _ = refine(first, [Edit(listed["id"], "Planner", {"partIds": [part(listed, "yes")]})], mode="offline")
    two, _ = refine(one, [Edit(comp["id"], "Planner", status="not_applicable"),
                          Edit(listed["id"], "Planner", {"partIds": [part(listed, "no")]})], mode="offline")
    assert two.filled["items"][comp["id"]]["status"] == "not_applicable"
    a = two.filled["items"][listed["id"]]
    assert a["value"]["partIds"] == [part(listed, "no")]
    # the computed needs_human (offline: nothing analysed) came first, then the planner's first edit
    assert [h["status"] for h in a["history"]] == ["needs_human", "filled"]
    assert a["history"][-1]["value"]["partIds"] == [part(listed, "yes")]
    assert two.store.claim("property:main", "property.listed_building").value is False  # the latest edit wins
    assert not any(f["id"].startswith("rule-listed_building") for f in two.filled["flags"])


def test_new_photo_is_triaged_alone_and_slots_rerun(first):
    used = {p.name for p in first.visit.photos}
    extra = next(p for p in sorted((REPO_ROOT / "data" / "raw" / "images").iterdir()) if p.name not in used)
    new, rep = refine(first, new_photos=[extra, first.visit.photos[0]], mode="offline")
    assert rep.new_photos == [extra.name]
    assert rep.rejected_photos == [{"file": first.visit.photos[0].name, "reason": "already in this visit"}]
    assert "triage" in rep.reran and "slots" in rep.reran
    assert extra.name in {p["file"] for p in new.filled["photos"]} and len(new.analyses) == len(first.analyses) + 1
    assert new.store.context.has_photo(extra.name) and not first.store.context.has_photo(extra.name)
    assert new.run["contractErrors"] == []


def test_refine_saves_its_run(first, tmp_path):
    listed = item_by(first, "Is the building listed", "Radio")
    new, _ = refine(first, [Edit(listed["id"], "Planner", {"partIds": [part(listed, "yes")]})], mode="offline",
                    out_root=tmp_path)
    names = {p.name for p in new.run_dir.iterdir()}
    assert {"refine.json", "run.json", "filled_checklist.json", "fact_store.json", "grounding.json"} <= names
    assert new.run["refine"]["edits"] == 1 and new.run_dir.name.endswith("-refine")


def test_refine_folder_uses_the_slugged_visit_id_next_to_its_pipeline_run(tmp_path):
    visit = VisitInput.from_visit_json(VISIT)
    visit.visit_id = "../Höffmann/a:b"  # escapes out_root and is illegal on Windows as a raw folder name
    out_root = tmp_path / "out" / "runs"
    run = run_visit(visit, mode="offline", out_root=out_root)
    listed = item_by(run, "Is the building listed", "Radio")
    new, _ = refine(run, [Edit(listed["id"], "Planner", {"partIds": [part(listed, "yes")]})], mode="offline",
                    out_root=out_root)
    assert new.run_dir.parent == run.run_dir.parent == out_root / "hoffmann-a-b"
    assert new.run_dir.resolve().is_relative_to(out_root.resolve()) and new.run_dir.name.endswith("-refine")
    assert sorted(p.name for p in out_root.iterdir()) == ["hoffmann-a-b"] and not (tmp_path / "out" / "Höffmann").exists()


def test_review_edit_on_a_hidden_item_is_kept_in_history():
    """x-001: 'merge meters? No' hides 'Both meter numbers'; the planner's text for it is kept, not shown."""
    visit = REPO_ROOT / "data" / "testcases" / "x-001-hoffmann-other-checklist" / "visit.json"
    run = run_visit(VisitInput.from_visit_json(visit), mode="offline", out_root=None)
    merge = item_by(run, "Do several meters need to be merged", "Radio")
    both = item_by(run, "Both meter numbers", "Freetext")
    new, rep = refine(run, [Edit(merge["id"], "P", {"partIds": [part(merge, "no")]}),
                            Edit(both["id"], "P", {"text": "123 and 456"})], mode="offline")
    a = new.filled["items"][both["id"]]
    assert a["status"] == "not_applicable" and a["value"] is None
    assert a["history"][-1]["value"] == {"text": "123 and 456"} and "returns if the condition changes" in a["note"]
    assert rep.hidden_edits[0]["itemId"] == both["id"]
    assert new.run["contractErrors"] == []


def test_an_inspector_retake_survives_a_refine_that_does_not_touch_photos(first):
    """The unreadable-1.8.0 retake (slots.flag_unreadable_readings) lives on the slot placements; a field edit reuses
    the slots, so the retake flag must still be there afterwards."""
    import copy

    from copilot.photos.slots import Placement

    prev = copy.copy(first)
    prev.slots = copy.deepcopy(first.slots)
    target = next(r for r in prev.slots if "meter_reading" in r.slot.categories and "1.8.0" in (r.slot.verify or ""))
    target.placements = [Placement(first.visit.photos[0].name, "meter photo", True, "good",
                                   retake="glare on the display", retake_by="inspector")]
    target.status = "needs_human"
    listed = item_by(first, "Is the building listed", "Radio")
    new, _ = refine(prev, [Edit(listed["id"], "Planner", {"partIds": [part(listed, "yes")]})], mode="offline")
    flag = next(f for f in new.filled["flags"] if f["id"] == f"photo-retake-{target.slot.part_id[:8]}")
    assert "Photo inspector: glare on the display" in flag["text"]


def test_flag_without_verified_evidence_is_removed_in_run_and_refine(monkeypatch, tmp_path):
    """Grounding removes a flag that lost all its evidence (here: a photo not in the visit) in the first run and in
    Refine alike; a gap flag without evidence stays. Refine's flagsRemoved lists only flags the edit removed."""
    from copilot.flags import rules as flag_rules

    real = flag_rules.run

    def with_extra(*args, **kwargs):
        flags, followups = real(*args, **kwargs)
        ghost = {"id": "rule-ghost", "level": "high", "category": "safety", "text": "t", "itemIds": [],
                 "evidence": [{"type": "photo", "file": "ghost.jpg"}], "suggestedAction": "a"}
        gap = {"id": "rule-gap", "level": "low", "category": "missing", "text": "t", "itemIds": [],
               "evidence": [], "suggestedAction": "a"}
        return [*flags, ghost, gap], followups

    monkeypatch.setattr(flag_rules, "run", with_extra)
    base = run_visit(VisitInput.from_visit_json(VISIT), mode="offline", out_root=tmp_path)
    ids = {f["id"] for f in base.filled["flags"]}
    assert "rule-ghost" not in ids and "rule-gap" in ids
    assert base.run["grounding"]["flagsRemoved"] == 1
    dump = json.loads((base.run_dir / "grounding.json").read_text(encoding="utf-8"))
    assert dump["removedFlags"] == [{"flagId": "rule-ghost", "reason": "no verified evidence left"}]
    listed = item_by(base, "Is the building listed", "Radio")
    new, rep = refine(base, [Edit(listed["id"], author="Planner", value={"partIds": [part(listed, "yes")]})],
                      mode="offline")
    assert "rule-ghost" not in {f["id"] for f in new.filled["flags"]} and new.run["grounding"]["flagsRemoved"] == 1
    assert "rule-ghost" not in rep.flags_removed and "rule-gap" not in rep.flags_removed


def test_a_replaced_conflict_keeps_its_sides_in_history():
    """The UI rebuilds "Changes" from history after a reload; a conflict's other sides must survive the edit."""
    item = {"id": "d9a11fbf-0000-0000-0000-000000000000", "type": "Radio"}
    sides = [{"source": "talk", "partIds": ["p-beaver"], "value": "Beaver tail", "evidence": [{"type": "transcript", "segments": [3]}]}]
    conflict = {"status": "conflict", "value": {"partIds": ["p-frankfurt"]}, "evidence": [], "note": "two sides",
                "alternatives": sides}
    answer = user_answer(Edit(item_id=item["id"], author="Planner", value={"partIds": ["p-frankfurt"]}), item,
                         {"partIds": ["p-frankfurt"]}, conflict)
    assert answer["history"][-1]["alternatives"] == sides and answer["history"][-1]["status"] == "conflict"
    plain = user_answer(Edit(item_id=item["id"], author="Planner", value={"text": "x"}), item, {"text": "x"},
                        {"status": "filled", "value": {"text": "y"}, "evidence": []})
    assert "alternatives" not in plain["history"][-1]
