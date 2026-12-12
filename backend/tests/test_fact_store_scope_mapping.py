"""Regression tests for gaps 5 to 8 of the architecture review (2026-12-11):

5. Product scope: a customer who declines PV gets the PV parts of the checklist suggested `not_applicable`, and their
   gaps stop producing follow-up questions.
6. Any checklist: the item-topic map is built by code from title hints and the option texts, number options map
   through the checklist's own ranges, and a proposer's output is validated before it is used.
7. One photo category vocabulary shared by triage, topics and the catalog.
8. A talk fact whose speaker has no role yet does not count.
9. A Freetext item reading several topics is filled from its settled parts; a lone hedge is listed as unsure.
10. Conditional items ("If meters are merged: both meter numbers") apply only when their condition holds.
"""
from __future__ import annotations

import json

import pytest

from copilot.config import REPO_ROOT, settings
from copilot.fusion import FactStore, ItemTopicMap, Segment, VisitContext, draft_for_item
from copilot.fusion.mapping import (
    Hint,
    build_item_topic_map,
    flatten_checklist,
    load_hints,
    match_hint,
    proposal_prompt,
    scope_topic,
)
from copilot.fusion.models import ItemTopicLink
from copilot.fusion.normalize import band_key, parse_band, pick_band
from copilot.fusion.topics import default_catalog, photo_category_keys

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))


def item(title: str, block: str | None = None) -> dict:
    return next(i for i in ITEMS if i["title"] == title and (block is None or i["block"] == block))


def make_store(lines=(), photos=("tile.jpeg",)) -> FactStore:
    segs = [Segment(index=i, time=t, speaker=spk, text=text) for i, (t, spk, text) in enumerate(lines)]
    store = FactStore(VisitContext(visit_id="scope", segments=segs, photos=set(photos)))
    store.set_speaker("Speaker 1", "consultant")
    store.set_speaker("Speaker 2", "homeowner")
    return store


def talk(topic, value, kind, seg, quote):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
            "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]}


def ok(store, fact):
    res = store.record_fact(fact)
    assert res.ok, res.reasons
    return res.fact_id


# ------------------------------------------------------------------------------------------------- 5. product scope

DECLINE = [(300.0, "Speaker 2", "First the heating. The PV, I want to wait and see. Maybe next year, maybe not at all.")]


def declined_pv_store() -> FactStore:
    store = make_store(DECLINE)
    ok(store, talk("customer.wants_pv", False, "wish", 0, "The PV, I want to wait and see."))
    return store


def test_declined_pv_suggests_not_applicable_for_every_pv_item_type():
    store, item_map = declined_pv_store(), ItemTopicMap.load()
    for title in ("Desired system size in kWp", "Photo of a roof tile", "Tile type"):
        draft = item_map.draft(store, item(title)["id"])
        assert draft.status == "not_applicable" and draft.suggested and "does not want PV" in draft.note
        assert draft.fact_ids  # the customer's statement is the evidence
    pv_grid = item("Photo quality check", "Step 1 - Grid operator registration")  # first one is the PV segment
    assert item_map.scopes[pv_grid["id"]] == "customer.wants_pv"
    hp = item_map.draft(store, item("How is hot water supplied?")["id"])
    assert hp.status == "missing"  # the heat pump part is untouched


def test_scope_needs_a_clear_no():
    store, item_map = make_store(), ItemTopicMap.load()
    assert item_map.draft(store, item("Tile type")["id"]).status == "missing"  # unknown scope: normal item
    res = store.record_fact(talk("customer.wants_pv", True, "proposal", 0, "x"))
    assert not res.ok and "not allowed" in " ".join(res.reasons)  # the consultant's proposal is not the customer's wish


def test_declined_product_drops_its_gap_questions():
    store, item_map = declined_pv_store(), ItemTopicMap.load()
    store.set_required_topics(item_map.required_topics(ITEMS))
    assert any(q.topic == "customer.pv_size_wish" for q in store.open_questions())
    store.set_required_topics(item_map.required_topics(ITEMS, store))
    topics = {q.topic for q in store.open_questions()}
    assert "customer.pv_size_wish" not in topics and "roof.tile_type" not in topics
    assert "hp_outdoor.distance_to_neighbour_m" in topics  # heat pump gaps stay


def test_scope_from_block_and_segment_names():
    assert scope_topic("Step 1 - Grid operator registration", "PV system") == "customer.wants_pv"
    assert scope_topic("Step 1 - Grid operator registration", "Heat pump") == "customer.wants_heat_pump"
    assert scope_topic("Wärmepumpe", "Aufstellort") == "customer.wants_heat_pump"
    assert scope_topic("General", "Customer data") is None


# ------------------------------------------------------------------------------------------------- 6. any checklist

OTHER_CHECKLIST = {
    "type": "h360Offer",
    "blocks": [
        {"name": "Heat pump", "textColor": "", "backgroundColor": "", "segments": [
            {"name": "Outdoor unit", "textColor": "", "backgroundColor": "", "items": [
                {"id": "dist", "type": "Radio", "title": "How far is the heat pump location from neighbouring buildings?",
                 "description": "", "required": True, "isDropdown": False,
                 "parts": [{"id": "d1", "text": "up to 3 m"}, {"id": "d2", "text": "3-8 m"}, {"id": "d3", "text": "more than 8 m"}]},
                {"id": "cover", "type": "Radio", "title": "Roof covering of the main roof", "description": "",
                 "required": True, "isDropdown": False,
                 "parts": [{"id": "c1", "text": "Pantile"}, {"id": "c2", "text": "Beaver tail"}, {"id": "c3", "text": "Slate"}]},
                {"id": "listed", "type": "Radio", "title": "Is the building listed (heritage protection)?", "description": "",
                 "required": False, "isDropdown": False, "parts": [{"id": "l1", "text": "Ja"}, {"id": "l2", "text": "Nein"}]},
                {"id": "sig", "type": "Signature", "title": "Signature", "description": "", "required": True,
                 "locksSegment": True, "signingPersonType": "User"},
            ]},
        ]},
    ],
}


def test_a_different_checklist_maps_by_title_and_option_text():
    items = flatten_checklist(OTHER_CHECKLIST)
    item_map, report = build_item_topic_map(items)
    assert report.problems == []
    dist = item_map.get("dist")
    assert dist.topics == ["hp_outdoor.distance_to_neighbour_m"] and dist.value_map == {"<3": "d1", "3-8": "d2", ">8": "d3"}
    assert item_map.get("listed").value_map == {"true": "l1", "false": "l2"}
    assert item_map.get("cover") is None and any("Roof covering" in u for u in report.unmapped)  # no guess
    assert item_map.scopes["dist"] == "customer.wants_heat_pump" and "sig" not in item_map.scopes

    store = make_store([(20.0, "Speaker 1", "Seven forty. To their back wall.")])
    ok(store, talk("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", 0, "Seven forty."))
    assert draft_for_item(store, dist).part_ids == ["d2"]  # 7.4 m sits in this checklist's own '3-8 m' range


def test_a_proposer_fills_unmatched_items_and_is_validated():
    items = flatten_checklist(OTHER_CHECKLIST)
    good = build_item_topic_map(items, proposer=lambda it, cat: {"topics": ["roof.tile_type"], "valueMap": {"other": "Slate"}})[0]
    assert good.get("cover").value_map == {"other": "c3", "pantile": "c1", "beaver_tail": "c2"}
    bad_map, report = build_item_topic_map(items, proposer=lambda it, cat: {"topics": ["roof.colour"]})
    assert bad_map.get("cover") is None and any("unknown topics" in p for p in report.problems)


def test_proposal_prompt_lists_the_item_and_the_vocabulary():
    prompt = proposal_prompt(flatten_checklist(OTHER_CHECKLIST)[1], default_catalog())
    assert "Roof covering of the main roof" in prompt and "roof.tile_type" in prompt and "- Slate" in prompt


def test_short_titles_never_match_a_different_question():
    hints = load_hints()
    assert match_hint("Meter location", hints)[0].title == "Meter location"
    assert match_hint("Meter numbers", hints)[0].title == "Meter number"
    assert match_hint("Meter type", hints)[0] is None


def test_the_example_map_is_reproduced_by_the_builder():
    built, report = build_item_topic_map(ITEMS)
    stored = ItemTopicMap.load()
    assert report.problems == [] and report.unused_hints == []
    assert {k: v.dump() for k, v in built.links.items()} == {k: v.dump() for k, v in stored.links.items()}
    assert built.scopes == stored.scopes


@pytest.mark.parametrize("text, key", [("< 5 kWp", "<5"), ("5-7 kWp", "5-7"), ("Detached (> 50 m)", ">50"),
                                       ("20–50 m", "20-50"), ("up to 3 m", "<3"), ("more than 8 m", ">8")])
def test_option_texts_become_ranges(text, key):
    assert band_key(*parse_band(text)) == key


def test_range_edges():
    keys = [">50", "20-50", "10-20", "5-10", "<5"]
    assert [pick_band(v, keys) for v in (3.6, 5, 10, 50, 60)] == ["<5", "5-10", "10-20", "20-50", ">50"]
    assert pick_band(15, ["<5", "5-7", "7-10", "10-15"]) == "10-15" and pick_band(16, ["<5", "10-15"]) is None


# ------------------------------------------------------------------------------------------------- 7. photo categories


def test_photo_categories_are_one_vocabulary():
    cats = set(photo_category_keys())
    announced = set(default_catalog().get("evidence.photo_announced").values)
    assert announced == cats - {"other"}
    catalog = json.loads((REPO_ROOT / "data" / "catalog" / "photos.json").read_text(encoding="utf-8"))
    used = {c for p in catalog for c in (p["category"] if isinstance(p["category"], list) else [p["category"]])}
    assert used <= cats, used - cats


def test_triage_categories_are_checked_and_drive_the_announced_photo_check():
    store = make_store([(10.0, "Speaker 1", "I'll take a photo of the roof from here.")], photos=("roof.jpeg",))
    with pytest.raises(ValueError, match="unknown photo categories"):
        store.context.set_photo_categories({"roof.jpeg": ["roof"]})
    store.context.set_photo_categories({"roof.jpeg": ["roof_overview"]})
    ok(store, talk("evidence.photo_announced", ["roof_overview"], "announced", 0, "I'll take a photo of the roof"))
    assert not [q for q in store.open_questions() if q.reason == "announced_photo_missing"]


# ------------------------------------------------------------------------------------------------- 8. unmapped speakers


def test_unmapped_speaker_does_not_count_but_photos_do():
    segs = [Segment(index=0, time=5.0, speaker="Speaker 3", text="No, no. Not listed.")]
    store = FactStore(VisitContext(visit_id="u", segments=segs, photos={"tile.jpeg"}))
    ok(store, talk("property.listed_building", False, "stated", 0, "Not listed."))
    claim = store.claim("property:main", "property.listed_building")
    assert claim.status == "unknown" and "wait for their speaker" in claim.explanation
    ok(store, {"topic": "roof.tile_type", "value": "pantile", "kind": "observed", "confidence": 0.85,
               "extractedBy": {"stage": "photo_inspector"}, "evidence": [{"type": "photo", "file": "tile.jpeg"}]})
    assert store.claim("roof:main", "roof.tile_type").status == "resolved"
    store.set_speaker("Speaker 3", "other_present")
    assert store.claim("property:main", "property.listed_building").status == "resolved"


# ------------------------------------------------------------------------------------------------- 9. freetext parts

HOT_WATER = [(812.0, "Speaker 2", "Yes, the boiler heats it. That's a hundred and sixty litres, I think.")]  # T1 #114


def hot_water_store() -> FactStore:
    store = make_store(HOT_WATER)
    ok(store, talk("hot_water.system", ["storage_tank"], "stated", 0, "the boiler heats it"))
    ok(store, talk("hot_water.tank_volume_l", "a hundred and sixty", "hedged", 0, "a hundred and sixty litres, I think"))
    return store


def test_freetext_item_is_filled_from_its_settled_parts_and_the_hedge_stays_unconfirmed():
    store = hot_water_store()
    tank = store.claim("hot_water:main", "hot_water.tank_volume_l")
    assert tank.status == "needs_human" and tank.value == 160  # a lone hedge is not an answer
    draft = ItemTopicMap.load().draft(store, item("More information about the hot water")["id"])
    assert draft.status == "filled"  # c-002 expects it filled; the 160 may only appear as unconfirmed
    assert [u["topic"] for u in draft.unsure] == ["hot_water.tank_volume_l"] and draft.unsure[0]["value"] == 160
    assert draft.unsure[0]["factIds"] == tank.fact_ids and not set(tank.fact_ids) & set(draft.fact_ids)
    assert "hot_water.tank_volume_l" not in {c.topic for c in draft.claims} and "Not confirmed" in draft.note


def test_freetext_item_with_only_unsure_parts_still_needs_a_human():
    store = make_store([(900.0, "Speaker 2", "Built around 1980. We moved in when it was built.")])  # T3 #213
    ok(store, talk("property.build_year", 1980, "hedged", 0, "Built around 1980."))
    draft = ItemTopicMap.load().draft(store, item("More information about the building")["id"])
    assert draft.status == "needs_human" and not draft.unsure


def test_choice_items_with_an_unsure_part_stay_needs_human():
    store, link = hot_water_store(), ItemTopicMap.load().get(item("More information about the hot water")["id"])
    assert draft_for_item(store, link.model_copy(update={"item_type": "Checkbox"})).status == "needs_human"


def test_a_conflicting_part_still_makes_the_freetext_item_a_conflict():
    store = hot_water_store()
    store.context.photos.add("tank.jpeg")
    ok(store, {"topic": "hot_water.system", "value": ["instantaneous_heater"], "kind": "observed", "confidence": 0.85,
               "extractedBy": {"stage": "photo_inspector"}, "evidence": [{"type": "photo", "file": "tank.jpeg"}]})
    draft = ItemTopicMap.load().draft(store, item("More information about the hot water")["id"])
    assert draft.status == "conflict" and draft.alternatives and not draft.unsure


# ------------------------------------------------------------------------------------------------- 10. conditional items

MERGED = "If meters are merged: both meter numbers"
ONE_METER = [  # T3 #126, #128-129
    (700.0, "Speaker 1", "The meter number is one, I, T, R, zero zero five seven, two one four eight, six nine."),
    (705.0, "Speaker 1", "Is this the only meter? No second one, night storage or anything?"),
    (707.0, "Speaker 2", "No, just the one."),
]


def meter_store(merge: bool | None) -> FactStore:
    store = make_store(ONE_METER)
    ok(store, talk("meter.number", "1ITR0057214869", "stated", 0, "one, I, T, R, zero zero five seven, two one four eight, six nine"))
    if merge is not None:
        ok(store, talk("meters.merge_needed", merge, "stated", 2, "No, just the one."))
    return store


def test_the_merge_item_is_conditional_in_the_map():
    link = ItemTopicMap.load().get(item(MERGED)["id"])
    assert link.only_if.topic == "meters.merge_needed" and link.only_if.equals is True
    # details of an existing system imply the system: no condition there (they would wait for pv_existing.present)
    details = ItemTopicMap.load().get(item("Details of the existing system (kWp, inverter type, year installed)")["id"])
    assert details.only_if is None


def test_condition_false_suggests_not_applicable_with_its_evidence():
    store, item_map = meter_store(False), ItemTopicMap.load()
    draft = item_map.draft(store, item(MERGED)["id"])  # c-001 mustNotFill
    merge = store.claim("property:main", "meters.merge_needed")
    assert draft.status == "not_applicable" and draft.suggested and draft.fact_ids == merge.fact_ids
    assert "meters.merge_needed" in draft.note


def test_condition_unknown_never_fills_from_facts():
    item_map = ItemTopicMap.load()
    draft = item_map.draft(meter_store(None), item(MERGED)["id"])
    assert draft.status == "needs_human" and "not settled" in draft.note and draft.fact_ids  # shown, not filled
    assert item_map.draft(make_store(), item(MERGED)["id"]).status == "missing"


def test_condition_true_fills_as_before():
    store = make_store([(10.0, "Speaker 1", "Okay, so two active meters. Then we'd merge those into one."),
                        (12.0, "Speaker 1", "One E S Y, one one six one, two zero four nine three seven.")])
    ok(store, talk("meters.merge_needed", True, "stated", 0, "Then we'd merge those into one."))
    ok(store, talk("meter.number", "1ESY1161204937", "stated", 1, "One E S Y, one one six one, two zero four nine three seven."))
    draft = ItemTopicMap.load().draft(store, item(MERGED)["id"])
    assert draft.status != "not_applicable" and "not settled" not in (draft.note or "")
    assert draft.status == draft_for_item(store, ItemTopicMap.load().get(item(MERGED)["id"]).model_copy(
        update={"only_if": None})).status


def test_required_topics_skip_a_conditional_item_whose_condition_is_false():
    link = ItemTopicLink.model_validate({"itemId": "x", "topics": ["meter.number"], "entitySelector": "all meter",
                                         "onlyIf": {"topic": "meters.merge_needed", "equals": True}})
    item_map, items = ItemTopicMap([link]), [{"id": "x", "type": "Freetext", "title": MERGED, "required": True}]
    assert item_map.required_topics(items) == {"meter.number", "meters.merge_needed"}
    assert item_map.required_topics(items, meter_store(None)) == {"meter.number", "meters.merge_needed"}
    assert item_map.required_topics(items, meter_store(False)) == {"meters.merge_needed"}


def test_bad_conditions_are_refused():
    bad = [ItemTopicLink.model_validate({"itemId": item(MERGED)["id"], "topics": ["meter.number"],
                                         "onlyIf": {"topic": t, "equals": v}}) for t, v in
           (("meters.nope", True), ("meters.merge_needed", "yes"))]
    errors = ItemTopicMap(bad[:1]).validate(ITEMS) + ItemTopicMap(bad[1:]).validate(ITEMS)
    assert any("unknown condition topic" in e for e in errors) and any("does not fit" in e for e in errors)
    hint = Hint(title=MERGED, topics=["meter.number"], only_if={"topic": "meters.merge_needed"})
    item_map, report = build_item_topic_map([item(MERGED)], hints=[hint])
    assert item_map.get(item(MERGED)["id"]) is None and any("onlyIf" in p for p in report.problems)
    for wrong in ({"topic": "meters.merge_needed", "equals": "yes"}, {"topic": "meters.nope", "equals": True},
                  {"topic": "meters.merge_needed", "equals": None}):
        item_map, report = build_item_topic_map([item(MERGED)], hints=[Hint(title=MERGED, topics=["meter.number"],
                                                                             only_if=wrong)])
        assert item_map.get(item(MERGED)["id"]) is None, wrong  # a wrong condition drops the link, loudly
        assert any("does not fit" in p for p in report.problems)


# ---------------------------------------------------------------------------------- 11. partial fill is opt-in (#43)


def test_only_catch_all_items_fill_from_their_settled_parts():
    """Review of #43: the passage item asks for both dimensions; a settled width must not hide an unsure height."""
    item_map = ItemTopicMap.load()
    partial = {link.title for link in item_map.links.values() if link.partial_fill}
    assert partial == {"Other customer wishes", "More information about the building",
                       "More information about the hot water", "Anything else noticeable"}
    store = make_store([(600.0, "Speaker 2", "The door is eighty wide. About one ninety high, I think.")])
    ok(store, talk("hp_indoor.passage_width_cm", 80, "stated", 0, "The door is eighty wide."))
    ok(store, talk("hp_indoor.passage_height_cm", 190, "hedged", 0, "About one ninety high, I think."))
    passage = next(link for link in item_map.links.values() if link.topics == ["hp_indoor.passage_width_cm",
                                                                               "hp_indoor.passage_height_cm"])
    draft = draft_for_item(store, passage)
    assert draft.status == "needs_human" and not draft.unsure


def test_both_meter_numbers_item_is_not_filled_with_one_meter():
    """Review of #43: the merge item reads `all meter`; a second meter that is only an unconfirmed photo digit must
    keep the item needs_human, not fill it with the main meter alone."""
    store = meter_store(True)
    store.context.photos.add("meter2.jpeg")
    store.add_entity("meter:second")
    ok(store, {"topic": "meter.number", "entity": "meter:second", "value": "1APA9988776655", "kind": "observed",
               "confidence": 0.85, "extractedBy": {"stage": "photo_inspector"},
               "evidence": [{"type": "photo", "file": "meter2.jpeg"}]})
    assert store.claim("meter:second", "meter.number").status == "needs_human"
    draft = ItemTopicMap.load().draft(store, item(MERGED)["id"])
    assert draft.status == "needs_human" and not draft.unsure
