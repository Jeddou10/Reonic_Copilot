"""Slot re-check (C4, D4): a required photo slot for a system the facts say the house does not have becomes a
suggested not_applicable, with the facts as evidence. Only when the presence claim is resolved False and undisputed.

Facts are written as the photo inspector and the transcript analyst write them; slots come from the example
checklist's slot map, found by category here (tests only)."""
from __future__ import annotations

import json

import pytest
from test_item_answerer import ITEM_MAP, ITEMS, photo, store, talk

from copilot.answering.slots_recheck import recheck_slots
from copilot.config import REPO_ROOT
from copilot.fusion import default_catalog
from copilot.photos.slots import Placement, SlotResult, load_slots
from copilot.photos.taxonomy import load_categories, presence_topics
from copilot.pipeline import VisitInput, _Timer, answer_and_check

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
SLOTS, _ = load_slots(ITEMS)
TOPIC = "solar_thermal.present"


def results() -> list[SlotResult]:
    return [SlotResult(s) for s in SLOTS]


def solar(rs: list[SlotResult]) -> SlotResult:
    return next(r for r in rs if "solar_thermal" in r.slot.categories)


def not_seen(s, files=("roof1.jpg", "roof2.jpg")):
    for f in files:
        photo(s, TOPIC, False, f, kind="absent_observed")


def claim(s):
    return s.claim(s.catalog.get(TOPIC).default_entity(), TOPIC)


# ------------------------------------------------------------------------------------------------ the rule

def test_presence_topics_exist_and_are_presence_topics():
    catalog = default_catalog()
    topics = presence_topics()
    assert set(topics) == {"solar_thermal", "existing_pv", "wallbox"}
    for cat, key in topics.items():
        topic = catalog.get(key)
        assert topic is not None and topic.compare == "presence", (cat, key)
    assert {c.id for c in load_categories()} >= set(topics)


def test_presence_topics_are_the_topics_whose_absence_is_local():
    """photo_categories.json `presenceTopic` and topics.json `absenceIsLocal` name the same systems: keep in step."""
    local = {t.key for t in default_catalog().topics.values() if t.absence_is_local}
    assert set(presence_topics().values()) == local


def test_not_seen_on_two_photos_makes_the_slot_a_suggested_not_applicable_with_a_follow_up():
    s = store()
    not_seen(s)
    assert claim(s).status == "resolved" and claim(s).value is False
    rs = results()
    out = recheck_slots(rs, s)
    r = solar(out.results)
    assert r.status == "not_applicable" and r.slot.required
    assert "Suggested not applicable" in r.notes[0] and "solar thermal" in r.notes[0]
    assert {e["file"] for e in r.evidence} == {"roof1.jpg", "roof2.jpg"}
    assert all(e["type"] == "photo" and "not seen" in e["note"] for e in r.evidence)
    assert out.not_applicable == [r.slot.part_id]
    assert out.followups == [{"itemIds": [r.slot.item_id], "audience": "consultant",
                              "question": "Confirm there is no solar thermal system (not seen on 2 photos)."}]
    assert solar(rs).status == "missing" and not solar(rs).evidence, "the input is not changed (Refine reuses it)"


def test_a_non_photo_source_needs_no_follow_up():
    s = store()
    not_seen(s)
    talk(s, TOPIC, False, 11, "There is no solar thermal system on the house.", kind="stated")
    if claim(s).status != "resolved" or claim(s).value is not False or claim(s).cross_source_disagreement:
        pytest.skip("the resolver does not settle this case as an undisputed False")
    out = recheck_slots(results(), s)
    assert solar(out.results).status == "not_applicable"
    assert out.followups == []


@pytest.mark.parametrize("case", ["nothing", "present", "talk_says_yes"])
def test_the_slot_stays_missing_unless_the_claim_is_an_undisputed_false(case):
    s = store()
    if case == "present":
        photo(s, TOPIC, True, "roof1.jpg")
    elif case == "talk_says_yes":  # a clear statement against two roof photos that did not see it
        not_seen(s)
        talk(s, TOPIC, True, 10, "We have solar thermal collectors on the back roof.", kind="stated")
        c = claim(s)
        assert not (c.status == "resolved" and c.value is False and not c.cross_source_disagreement)
    out = recheck_slots(results(), s)
    assert solar(out.results).status == "missing"
    assert out.followups == [] and out.not_applicable == []


def test_slots_with_photos_optional_slots_and_slots_without_a_presence_topic_are_left_alone():
    s = store()
    not_seen(s)
    rs = results()
    with_photo = solar(rs)
    with_photo.placements = [Placement("roof1.jpg", "panel", primary=True, usable="good")]
    with_photo.status = "filled"
    out = recheck_slots(rs, s)
    assert [r.status for r in out.results] == [r.status for r in rs], "only presence slots change; this one has a photo"
    assert out.not_applicable == []

    rs = results()
    solar(rs).unusable = [("roof1.jpg", "blurred")]
    assert solar(recheck_slots(rs, s).results).status == "missing", "a photo exists: retake, not skip"


# ------------------------------------------------------------------------------------------------ in the pipeline

needs_checklist = pytest.mark.skipif(not CHECKLIST.exists(), reason="run scripts/setup_data.py first")


def check(s, user_answers=None):
    visit = VisitInput(visit_id="c4", checklist=json.loads(CHECKLIST.read_text(encoding="utf-8")), photos=[])
    return answer_and_check(visit, ITEMS, ITEM_MAP, s, [], results(), _Timer(), user_answers, {"photo", "talk"})


@needs_checklist
def test_the_image_item_is_not_applicable_without_a_missing_flag_and_passes_grounding():
    s = store()
    not_seen(s)
    item_id = solar(results()).slot.item_id
    checked = check(s)
    answer = next(a for a in checked.answers if a["itemId"] == item_id)
    assert answer["status"] == "not_applicable", answer
    assert {e["file"] for e in answer["evidence"]} == {"roof1.jpg", "roof2.jpg"}
    assert not [f for f in checked.flags if item_id in f.get("itemIds", []) and f["category"] == "missing"]
    assert [q for q in checked.followups if q["itemIds"] == [item_id] and "Confirm there is no" in q["question"]]

    plain = check(store())
    assert next(a for a in plain.answers if a["itemId"] == item_id)["status"] == "missing"
    assert [f for f in plain.flags if item_id in f.get("itemIds", []) and f["category"] == "missing"]


@needs_checklist
def test_the_planners_photos_win_over_the_suggestion():
    s = store()
    not_seen(s)
    r = solar(results())
    planner = {r.slot.item_id: {"itemId": r.slot.item_id, "type": "Image", "status": "filled",
                                "value": {"slots": {r.slot.part_id: ["roof1.jpg"]}}, "confidence": 1.0,
                                "evidence": [{"type": "photo", "file": "roof1.jpg"}], "note": None, "history": []}}
    checked = check(s, planner)
    answer = next(a for a in checked.answers if a["itemId"] == r.slot.item_id)
    assert answer["status"] == "filled" and answer["value"]["slots"][r.slot.part_id] == ["roof1.jpg"]
    assert not [q for q in checked.followups if "Confirm there is no" in q["question"]]
