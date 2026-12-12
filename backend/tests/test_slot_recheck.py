"""Slot re-check (C4, D4, rule after review): a required photo slot for a system becomes not_applicable only when
someone said there is none (planner, or a clear statement) and every claim of the topic is an undisputed False with
nothing opposing. Photos that saw nothing never hide the slot.

Facts are written as the photo inspector, the transcript analyst and Refine write them; slots come from the example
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
SAID_NO = (11, "There is no solar thermal system on the house.")


def results() -> list[SlotResult]:
    return [SlotResult(s) for s in SLOTS]


def solar(rs: list[SlotResult]) -> SlotResult:
    return next(r for r in rs if "solar_thermal" in r.slot.categories)


def not_seen(s, files=("roof1.jpg", "roof2.jpg")):
    for f in files:
        photo(s, TOPIC, False, f, kind="absent_observed")


def said_no(s, kind="stated"):
    talk(s, TOPIC, False, SAID_NO[0], SAID_NO[1], kind=kind)


def claim(s):
    return s.claim(s.catalog.get(TOPIC).default_entity(), TOPIC)


def recheck(s) -> SlotResult:
    return solar(recheck_slots(results(), s).results)


# ------------------------------------------------------------------------------------------------ the data

def test_presence_topics_exist_and_are_presence_topics():
    catalog = default_catalog()
    topics = presence_topics()
    assert set(topics) == {"solar_thermal", "existing_pv"}
    for cat, key in topics.items():
        topic = catalog.get(key)
        assert topic is not None and topic.compare == "presence", (cat, key)
    assert {c.id for c in load_categories()} >= set(topics)


def test_presence_topics_are_the_topics_whose_absence_is_local():
    """photo_categories.json `presenceTopic` and topics.json `absenceIsLocal` name the same systems: keep in step.
    The one exception is the wallbox: its photos also show the planned place of a NEW wallbox, so "no wallbox"
    never makes its photo slot not applicable (DECISIONS 2026-12-12)."""
    local = {t.key for t in default_catalog().topics.values() if t.absence_is_local}
    assert set(presence_topics().values()) == local - {"wallbox_existing.present"}
    assert "wallbox_existing.present" in local
    assert next(c for c in load_categories() if c.id == "wallbox").presence_topic is None


# ------------------------------------------------------------------------------------------------ the rule

def test_a_clear_no_with_photos_makes_the_slot_a_suggested_not_applicable():
    s = store()
    not_seen(s)
    said_no(s)
    rs = results()
    out = recheck_slots(rs, s)
    r = solar(out.results)
    assert r.status == "not_applicable" and r.slot.required
    assert r.notes == ["Suggested not applicable: the conversation says there is no solar thermal system. Confirm."]
    assert {e["file"] for e in r.evidence if e["type"] == "photo"} == {"roof1.jpg", "roof2.jpg"}
    assert any(e["type"] == "transcript" and e["segments"] == [SAID_NO[0]] for e in r.evidence)
    assert out.not_applicable == [r.slot.part_id]
    assert solar(rs).status == "missing" and not solar(rs).evidence, "the input is not changed (Refine reuses it)"


def test_the_planners_no_makes_it_not_applicable_without_suggested_wording():
    s = store()
    s.record_user_correction(TOPIC, False, author="Planner")
    r = recheck(s)
    assert r.status == "not_applicable"
    assert r.notes == ["Not applicable: the planner said there is no solar thermal system."]
    assert r.evidence and r.evidence[0]["type"] == "user"


def test_one_clear_photo_that_saw_nothing_keeps_the_slot_missing_with_a_note():
    s = store()
    not_seen(s, ("roof1.jpg",))
    r = recheck(s)
    assert r.status == "missing"
    assert r.notes[-1] == "Not seen on 1 photo; confirm whether there is a solar thermal system."


def test_two_photos_that_saw_nothing_keep_the_slot_missing():
    s = store()
    not_seen(s)
    assert claim(s).status == "resolved" and claim(s).value is False
    r = recheck(s)
    assert r.status == "missing" and "Not seen on 2 photos" in r.notes[-1]


def test_a_blurry_photo_that_shows_it_keeps_the_slot_missing():
    s = store()
    not_seen(s)
    said_no(s)
    assert recheck(s).status == "not_applicable"
    res = s.record_fact({"topic": TOPIC, "value": True, "kind": "observed", "extractedBy": {"stage": "photo_inspector"},
                         "photoQuality": ["blur"], "evidence": [{"type": "photo", "file": "tile.jpg"}]})
    assert res.ok, res.reasons
    c = claim(s)
    assert not (c.status == "resolved" and c.value is False and not c.opposing and not c.cross_source_disagreement)
    assert recheck(s).status == "missing"


def test_a_system_on_another_building_keeps_the_slot_missing():
    s = store()
    said_no(s)
    assert recheck(s).status == "not_applicable"
    talk(s, TOPIC, True, 10, "We have solar thermal collectors on the back roof.", entity="solar_thermal:garage")
    assert recheck(s).status == "missing"


def test_a_speaker_not_mapped_yet_keeps_the_slot_missing():
    s = store()
    not_seen(s)
    said_no(s)
    assert recheck(s).status == "not_applicable"
    talk(s, TOPIC, False, 12, "There is no solar thermal system here.")  # Speaker 3 has no role yet
    assert recheck(s).status == "missing"


def test_a_hedged_no_keeps_the_slot_missing():
    s = store()
    not_seen(s)
    talk(s, TOPIC, False, 13, "I don't think we have solar thermal, no.", kind="hedged")
    assert recheck(s).status == "missing"


@pytest.mark.parametrize("case", ["nothing", "present", "talk_says_yes"])
def test_the_slot_stays_missing_unless_someone_said_no(case):
    s = store()
    if case == "present":
        photo(s, TOPIC, True, "roof1.jpg")
    elif case == "talk_says_yes":  # a clear statement against two roof photos that did not see it
        not_seen(s)
        talk(s, TOPIC, True, 10, "We have solar thermal collectors on the back roof.", kind="stated")
        c = claim(s)
        assert not (c.status == "resolved" and c.value is False and not c.cross_source_disagreement)
    out = recheck_slots(results(), s)
    assert solar(out.results).status == "missing" and out.not_applicable == []


def test_slots_with_photos_and_slots_with_unusable_photos_are_left_alone():
    s = store()
    said_no(s)
    rs = results()
    with_photo = solar(rs)
    with_photo.placements = [Placement("roof1.jpg", "panel", primary=True, usable="good")]
    with_photo.status = "filled"
    out = recheck_slots(rs, s)
    assert [r.status for r in out.results] == [r.status for r in rs], "only presence slots change; this one has a photo"

    rs = results()
    solar(rs).unusable = [("roof1.jpg", "blurred")]
    assert solar(recheck_slots(rs, s).results).status == "missing", "a photo exists: retake, not skip"


# ------------------------------------------------------------------------------------------------ in the pipeline

needs_checklist = pytest.mark.skipif(not CHECKLIST.exists(), reason="run scripts/setup_data.py first")


def check(s, user_answers=None):
    visit = VisitInput(visit_id="c4", checklist=json.loads(CHECKLIST.read_text(encoding="utf-8")), photos=[])
    return answer_and_check(visit, ITEMS, ITEM_MAP, s, [], results(), _Timer(), user_answers, {"photo", "talk"})


def missing_flags(checked, item_id):
    return [f for f in checked.flags if item_id in f.get("itemIds", []) and f["category"] == "missing"]


@needs_checklist
def test_the_image_item_is_not_applicable_without_a_missing_flag_and_passes_grounding():
    s = store()
    not_seen(s)
    said_no(s)
    item_id = solar(results()).slot.item_id
    checked = check(s)
    answer = next(a for a in checked.answers if a["itemId"] == item_id)
    assert answer["status"] == "not_applicable", answer
    assert {e["file"] for e in answer["evidence"] if e["type"] == "photo"} == {"roof1.jpg", "roof2.jpg"}
    assert not missing_flags(checked, item_id)

    photos_only = store()
    not_seen(photos_only)
    plain = check(photos_only)
    answer = next(a for a in plain.answers if a["itemId"] == item_id)
    assert answer["status"] == "missing" and "confirm whether there is a solar thermal system" in answer["note"]
    assert missing_flags(plain, item_id), "photos that saw nothing keep the flag"


@needs_checklist
def test_the_planners_photos_win_over_the_suggestion():
    s = store()
    said_no(s)
    r = solar(results())
    planner = {r.slot.item_id: {"itemId": r.slot.item_id, "type": "Image", "status": "filled",
                                "value": {"slots": {r.slot.part_id: ["roof1.jpg"]}}, "confidence": 1.0,
                                "evidence": [{"type": "photo", "file": "roof1.jpg"}], "note": None, "history": []}}
    checked = check(s, planner)
    answer = next(a for a in checked.answers if a["itemId"] == r.slot.item_id)
    assert answer["status"] == "filled" and answer["value"]["slots"][r.slot.part_id] == ["roof1.jpg"]
    assert "Suggested" not in (answer["note"] or "")


def test_a_clear_no_in_a_voice_note_is_enough_no_photo_needed():
    """User request 12 Dec: when a question already has a clear "no" (here from the consultant's voice note), the
    photo slot for that system is not waited for: it is suggested not applicable, with the note as evidence."""
    s = store()
    memo = "There is no solar thermal system on this house."
    s.context.add_voice_note("memo.m4a", {"segments": [{"timeSeconds": 1.0, "text": memo}]})
    res = s.record_fact({"topic": TOPIC, "value": False, "kind": "stated", "extractedBy": {"stage": "transcript_analyst"},
                         "evidence": [{"type": "voice_note", "file": "memo.m4a", "segments": [0], "quote": memo}]})
    assert res.ok, res.reasons
    r = recheck(s)
    assert r.status == "not_applicable", r.notes
    assert [(e["type"], e["file"]) for e in r.evidence] == [("voice_note", "memo.m4a")]
