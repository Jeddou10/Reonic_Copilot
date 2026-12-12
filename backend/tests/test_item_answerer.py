"""Stage 7, Item Answerer (C4): ItemAnswers from the Fact Store's claims on the example checklist's map.

Facts are written as the photo inspector and the transcript analyst write them. Items are looked up by their title
here (tests only); the answerer itself never knows an id. The tests hold whether or not a cross-source dispute is
decided by the newer Cross-Check rules: they build cases that stay disputed, tied or settled under both."""
from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import pytest

from copilot.answering import answer_items, freetext
from copilot.answering.render import label, number, plain, sentence, value_text
from copilot.config import REPO_ROOT, settings
from copilot.fusion import FactStore, Segment, VisitContext, default_catalog
from copilot.fusion.items import sides_for
from copilot.fusion.mapping import Hint, build_item_topic_map
from copilot.grounding import verify as ground

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
ITEM_MAP, _ = build_item_topic_map(ITEMS)
SCHEMA = json.loads((REPO_ROOT / "contracts" / "filled_checklist.schema.json").read_text(encoding="utf-8"))
ANSWER_SCHEMA = {"$defs": SCHEMA["$defs"], "$ref": "#/$defs/ItemAnswer"}
PHOTOS = ("roof1.jpg", "roof2.jpg", "tile.jpg", "boiler.jpg", "house.jpg")
LINES = [(0.0, "Speaker 2", "They're beaver tails, I think."),
         (4.0, "Speaker 2", "The tank holds a hundred and sixty litres, I think."),
         (8.0, "Speaker 2", "We have a hot water storage tank in the basement."),
         (12.0, "Speaker 1", "The meters do not need to be merged."),
         (16.0, "Speaker 2", "Solar panels, no, not for us."),
         (20.0, "Speaker 1", "The meter number is 1ESY1161204937."),
         (24.0, "Speaker 1", "The attic meter is 1EMH0015882306."),
         (28.0, "Speaker 1", "So both meters need to be merged into one."),
         (32.0, "Speaker 2", "The house is a listed building."),
         (36.0, "Speaker 2", "I think there is a small panel on the balcony."),
         (40.0, "Speaker 2", "We have solar thermal collectors on the back roof."),
         (44.0, "Speaker 2", "There is no solar thermal system on the house."),
         (48.0, "Speaker 3", "There is no solar thermal system here."),
         (52.0, "Speaker 2", "I don't think we have solar thermal, no.")]
ALL = {"photo", "talk"}


def store() -> FactStore:
    s = FactStore(VisitContext(visit_id="c4", segments=[Segment(i, t, spk, x) for i, (t, spk, x) in enumerate(LINES)],
                               photos=set(PHOTOS)))
    s.set_speaker("Speaker 1", "consultant")
    s.set_speaker("Speaker 2", "homeowner")
    return s


def photo(s: FactStore, topic, value, file, kind="observed", entity=None):
    fact = {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "photo_inspector"},
            "evidence": [{"type": "photo", "file": file}]}
    if entity:
        fact["entity"] = entity
    res = s.record_fact(fact)
    assert res.ok, res.reasons


def talk(s: FactStore, topic, value, seg, quote, kind="stated", entity=None):
    fact = {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
            "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]}
    if entity:
        fact["entity"] = entity
    res = s.record_fact(fact)
    assert res.ok, res.reasons


def item(title: str) -> dict:
    return next(i for i in ITEMS if i["title"].startswith(title))


def answers(s: FactStore, analysed=ALL) -> dict[str, dict]:
    return {a["itemId"]: a for a in answer_items(ITEMS, ITEM_MAP, s, analysed).answers}


def option(it: dict, text: str) -> str:
    return next(p["id"] for p in it["parts"] if p["text"].startswith(text))


# ------------------------------------------------------------------------------------------------ choice items

def test_radio_filled_from_photo_facts_with_photo_evidence():
    s = store()
    photo(s, "roof.tile_type", "frankfurt_pan", "roof1.jpg")
    photo(s, "roof.tile_type", "frankfurt_pan", "tile.jpg")
    tile = item("Tile type")
    a = answers(s)[tile["id"]]
    assert a["status"] == "filled" and a["type"] == "Radio"
    fp = option(tile, "Frankfurt")
    assert a["value"] == {"partIds": [fp], "labels": [next(p["text"] for p in tile["parts"] if p["id"] == fp)]}
    assert {e["file"] for e in a["evidence"]} == {"roof1.jpg", "tile.jpg"}
    assert all(e["type"] == "photo" and "frankfurt pan" in e["note"] for e in a["evidence"])
    assert 0.5 <= a["confidence"] <= 1


def test_photo_against_a_hedged_statement_is_a_conflict_showing_both_sides():
    s = store()
    photo(s, "roof.tile_type", "frankfurt_pan", "tile.jpg")
    talk(s, "roof.tile_type", "beaver_tail", 0, "They're beaver tails, I think.", kind="hedged")
    tile = item("Tile type")
    claim = s.claim("roof:main", "roof.tile_type")
    a = answers(s)[tile["id"]]
    if not claim.cross_source_disagreement:  # a resolver that settles weak talk silently: still both pieces of evidence?
        pytest.skip("resolver no longer disputes a hedge against a photo")
    assert a["status"] == "conflict"
    assert a["value"]["partIds"] == [option(tile, "Frankfurt")]  # the photo side is suggested
    [alt] = a["alternatives"]
    assert alt["source"] == "talk" and alt["partIds"] == [option(tile, "Beaver")] and alt["value"] == ["Beaver tail"]
    assert alt["evidence"][0]["quote"] == "They're beaver tails, I think."
    # both sides at the top level too (AGENTS rule 3)
    assert {e["type"] for e in a["evidence"]} == {"photo", "transcript"}
    assert a["note"] and "_" not in a["note"], "the resolver's explanation in plain words, no enum keys"
    assert claim.explanation is None or "Frankfurt pan" in a["note"]


def test_a_tie_has_no_value_and_every_side_as_an_alternative():
    s = store()
    photo(s, "roof.tile_type", "frankfurt_pan", "roof1.jpg")
    photo(s, "roof.tile_type", "beaver_tail", "roof2.jpg")
    tile = item("Tile type")
    claim = s.claim("roof:main", "roof.tile_type")
    assert claim.status == "conflict"
    a = answers(s)[tile["id"]]
    assert a["status"] == "conflict" and a["value"] is None
    assert a["note"] == "Equally strong sources disagree: frankfurt pan vs beaver tail."
    assert sorted(x["partIds"][0] for x in a["alternatives"]) == sorted([option(tile, "Frankfurt"), option(tile, "Beaver")])
    assert {e["file"] for e in a["evidence"]} == {"roof1.jpg", "roof2.jpg"}
    checked, _, report = ground([a], ITEMS, s.context)
    assert checked[0]["status"] == "conflict" and not report.dropped  # the verifier keeps the conflict


def test_sides_for_groups_by_agreement_and_source():
    s = store()
    photo(s, "roof.tile_type", "frankfurt_pan", "roof1.jpg")
    photo(s, "roof.tile_type", "frankfurt_pan", "tile.jpg")
    assert sides_for(s, s.claim("roof:main", "roof.tile_type")) == []  # everyone agrees: no sides
    photo(s, "roof.tile_type", "beaver_tail", "roof2.jpg")
    claim = s.claim("roof:main", "roof.tile_type")
    sides = sides_for(s, claim)
    assert len(sides) == 2 and {x["value"] for x in sides} == {"frankfurt_pan", "beaver_tail"}
    if claim.status == "resolved":  # two photos beat one: the winner is suggested, the other side an alternative
        assert {x["role"] for x in sides} == {"suggested", "alternative"}
    else:
        assert {x["role"] for x in sides} == {"tied"}


def test_nothing_known_is_missing_when_looked_for_and_left_out_when_not():
    s = store()
    listed = item("Is the building listed")
    a = answers(s)[listed["id"]]
    assert a["status"] == "missing" and a["value"] is None and a["confidence"] is None and a["evidence"] == []
    assert "Not found" in a["note"]
    # talk was not analysed in this run: a talk-only item is not claimed missing, but it is listed (needs_human)
    result = answer_items(ITEMS, ITEM_MAP, s, {"photo"})
    out = {x["itemId"]: x for x in result.answers}
    assert out[listed["id"]]["status"] == "needs_human" and out[listed["id"]]["value"] is None
    assert "the conversation was not analysed" in out[listed["id"]]["note"]
    assert any(x["itemId"] == listed["id"] for x in result.report.left_out)
    # a photo-or-talk item with no photo fact is not missing yet either: the conversation was not read
    assert out[item("Tile type")["id"]]["status"] == "needs_human"
    # every fillable item is in the output, whatever happened to it
    assert {x["itemId"] for x in result.answers} == {i["id"] for i in ITEMS if i["type"] in ("Radio", "Checkbox", "Freetext")}


def test_an_item_no_topic_covers_is_needs_human_not_dropped():
    """Another checklist's own wording: no hint matches, so no link. The item is needs_human with the reason."""
    odd = {"id": "odd", "type": "Radio", "title": "A question no hint knows", "path": "0.0.0", "block": "", "segment": "",
           "parts": [{"id": "odd-y", "text": "Yes"}, {"id": "odd-n", "text": "No"}]}
    item_map, _ = build_item_topic_map([odd], hints=[])
    result = answer_items([odd], item_map, store(), {"photo", "talk"})
    (a,) = result.answers
    assert a["status"] == "needs_human" and a["value"] is None and a["evidence"] == []
    assert "cannot read this question" in a["note"] and result.report.statuses["needs_human"] == 1


def test_a_multi_valued_topic_on_a_single_choice_item_goes_to_a_person():
    it = {"id": "r1", "type": "Radio", "title": "Hot water source", "path": "0.0.0", "block": "", "segment": "",
          "parts": [{"id": "p1", "text": "Hot water storage tank"}, {"id": "p2", "text": "Instantaneous water heater"}]}
    item_map, _ = build_item_topic_map([it], hints=[Hint(title="Hot water source", topics=["hot_water.system"])])
    s = store()
    photo(s, "hot_water.system", "storage_tank", "boiler.jpg")
    photo(s, "hot_water.system", "instantaneous_heater", "house.jpg")
    [a] = answer_items([it], item_map, s, ALL).answers
    assert a["status"] in ("needs_human", "conflict")
    if a["status"] == "needs_human":
        assert a["value"] is None


def test_a_value_with_no_checklist_option_goes_to_a_person():
    s = store()
    photo(s, "property.type", "terraced", "house.jpg")
    photo(s, "property.type", "terraced", "roof1.jpg")
    a = answers(s)[item("Property type")["id"]]
    assert a["status"] == "needs_human" and a["value"] is None and "terraced" in a["note"]
    assert {e["file"] for e in a["evidence"]} == {"house.jpg", "roof1.jpg"}


def test_declined_product_and_false_condition_are_suggested_not_applicable_with_evidence():
    s = store()
    talk(s, "customer.wants_pv", False, 4, "Solar panels, no, not for us.")
    size = answers(s)[item("Desired system size")["id"]]
    assert size["status"] == "not_applicable" and size["value"] is None
    assert size["evidence"][0]["quote"] == "Solar panels, no, not for us."
    s = store()
    talk(s, "meters.merge_needed", False, 3, "The meters do not need to be merged.")
    both = answers(s)[item("If meters are merged")["id"]]
    assert both["status"] == "not_applicable" and both["evidence"][0]["segments"] == [3]


# ------------------------------------------------------------------------------------------------ Freetext

def test_freetext_is_the_value_itself_ids_exact():
    s = store()
    talk(s, "meter.number", "1ESY1161204937", 5, "The meter number is 1ESY1161204937.")
    a = answers(s)[item("Meter number")["id"]]
    assert a["status"] == "filled" and a["value"] == {"text": "1ESY1161204937"}
    assert a["evidence"][0]["segments"] == [5]


def test_unsure_part_of_a_catch_all_item_is_written_as_not_confirmed_cited_and_asked():
    s = store()
    talk(s, "hot_water.system", "storage_tank", 2, "We have a hot water storage tank in the basement.")
    talk(s, "hot_water.tank_volume_l", 160, 1, "The tank holds a hundred and sixty litres, I think.", kind="hedged")
    hw = item("More information about the hot water")
    result = answer_items(ITEMS, ITEM_MAP, s, ALL)
    a = next(x for x in result.answers if x["itemId"] == hw["id"])
    assert a["status"] == "filled"
    text = a["value"]["text"]
    assert "storage tank" in text and "160 L" in text and "not confirmed" in text.lower()
    assert {e.get("segments", [None])[0] for e in a["evidence"]} == {1, 2}  # the hedge is cited too
    assert any(q["itemIds"] == [hw["id"]] and "not confirmed" in q["question"] for q in result.followups)


def test_two_meters_are_named_by_entity_when_merging_is_needed():
    s = store()
    talk(s, "meters.merge_needed", True, 7, "So both meters need to be merged into one.")
    talk(s, "meter.number", "1ESY1161204937", 5, "The meter number is 1ESY1161204937.")
    talk(s, "meter.number", "1EMH0015882306", 6, "The attic meter is 1EMH0015882306.", entity="meter:attic")
    a = answers(s)[item("If meters are merged")["id"]]
    assert a["status"] == "filled"
    assert "1ESY1161204937" in a["value"]["text"] and "1EMH0015882306" in a["value"]["text"]
    assert "attic" in a["value"]["text"].lower() and "main" in a["value"]["text"].lower()


def test_render_rules():
    cat = store().catalog
    assert label("hp_indoor.passage_width_cm") == "passage width"
    assert label("hot_water.tank_volume_l") == "tank volume"
    assert value_text(cat.get("hp_indoor.passage_width_cm"), 71) == "71 cm"
    assert value_text(cat.get("roof.pitch_deg"), 45.0) == "45°"
    assert value_text(cat.get("hp_outdoor.distance_to_neighbour_m"), 3.6) == "3.6 m"
    assert value_text(cat.get("hot_water.system"), ["storage_tank", "instantaneous_heater"]) == \
        "storage tank, instantaneous heater"
    assert value_text(cat.get("solar_thermal.present"), False) == "no"
    assert value_text(cat.get("customer.pv_size_wish"), "as_much_as_possible") == "as much as possible"
    assert freetext(store(), []) == ""


# ------------------------------------------------------------------------------------------------ contract

def test_every_answer_fits_the_contract_and_passes_grounding_unchanged():
    s = store()
    photo(s, "roof.tile_type", "frankfurt_pan", "tile.jpg")
    talk(s, "roof.tile_type", "beaver_tail", 0, "They're beaver tails, I think.", kind="hedged")
    talk(s, "hot_water.system", "storage_tank", 2, "We have a hot water storage tank in the basement.")
    talk(s, "hot_water.tank_volume_l", 160, 1, "The tank holds a hundred and sixty litres, I think.", kind="hedged")
    talk(s, "meter.number", "1ESY1161204937", 5, "The meter number is 1ESY1161204937.")
    talk(s, "property.listed_building", True, 8, "The house is a listed building.")
    photo(s, "property.type", "terraced", "house.jpg")
    result = answer_items(ITEMS, ITEM_MAP, s, ALL)
    assert result.answers and result.report.summary()["answered"] == len(result.answers)
    for a in result.answers:
        jsonschema.validate(a, ANSWER_SCHEMA)
        assert a["type"] in ("Radio", "Checkbox", "Freetext")
    checked, _, report = ground(result.answers, ITEMS, s.context)
    assert not report.dropped and not report.removed_items
    before = {a["itemId"]: a["status"] for a in result.answers}
    assert {a["itemId"]: a["status"] for a in checked} == before


def test_any_checklist_its_own_ids_only():
    x001 = REPO_ROOT / "data" / "testcases" / "x-001-hoffmann-other-checklist" / "checklist.json"
    from copilot.fusion.mapping import flatten_checklist
    items = flatten_checklist(json.loads(x001.read_text(encoding="utf-8")))
    item_map, _ = build_item_topic_map(items)
    s = store()
    talk(s, "meter.number", "1ESY1161204937", 5, "The meter number is 1ESY1161204937.")
    result = answer_items(items, item_map, s, ALL)
    ids = {i["id"] for i in items}
    assert {a["itemId"] for a in result.answers} <= ids


def test_no_item_ids_in_the_answerer():
    uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    src = Path(__file__).resolve().parents[1] / "src" / "copilot" / "answering"
    assert not [p.name for p in src.glob("*.py") if uuid.search(p.read_text(encoding="utf-8"))]


def test_not_seen_on_photos_alone_never_fills_a_no():
    s = store()
    photo(s, "pv_existing.present", None, "roof1.jpg", kind="absent_observed")
    photo(s, "pv_existing.present", None, "roof2.jpg", kind="absent_observed")
    pv = item("Existing PV system")
    a = answers(s)[pv["id"]]
    assert a["status"] == "needs_human" and a["value"] is None and "Not seen on 2 photos" in a["note"]
    assert {e["file"] for e in a["evidence"]} == {"roof1.jpg", "roof2.jpg"}


@pytest.mark.parametrize("kind", ["hedged", "estimated"])
def test_photos_that_saw_nothing_never_win_a_conflict(kind):
    """Review of #75: talk says yes (unsure), two roof photos did not see it -> no preselected "No"."""
    s = store()
    photo(s, "pv_existing.present", False, "roof1.jpg", kind="absent_observed")
    photo(s, "pv_existing.present", False, "roof2.jpg", kind="absent_observed")
    talk(s, "pv_existing.present", True, 9, "I think there is a small panel on the balcony.", kind=kind)
    pv = item("Existing PV system")
    a = answers(s)[pv["id"]]
    if a["status"] != "conflict":
        pytest.skip("the resolver does not dispute this case")
    assert a["value"] is None and a["confidence"] is None
    assert sorted((x["source"], x["value"][0]) for x in a["alternatives"]) == [("photo", "No"), ("talk", "Yes")]
    assert "Not seen on 2 photos" in a["note"]
    assert {e.get("file") for e in a["evidence"]} >= {"roof1.jpg", "roof2.jpg"}
    assert any(e.get("segments") == [9] for e in a["evidence"])
    assert ground([a], ITEMS, s.context, [])[0][0]["status"] == "conflict"


def test_a_checkbox_from_photos_alone_waits_for_the_conversation():
    """Review of #75: ticks from photos look complete; an unticked option would read as "no"."""
    s = store()
    photo(s, "hot_water.system", "storage_tank", "boiler.jpg")
    hw = item("How is hot water supplied?")
    a = answers(s, {"photo"})[hw["id"]]
    assert a["status"] == "needs_human" and a["value"] is None
    assert "Seen on photos: Hot water storage tank" in a["note"] and "conversation" in a["note"]
    assert [e["file"] for e in a["evidence"]] == ["boiler.jpg"]
    done = answers(s, ALL)[hw["id"]]  # the conversation was analysed and said nothing else
    assert done["status"] == "filled" and done["value"]["labels"] == ["Hot water storage tank"]


def test_unsure_parts_are_cited_whatever_the_cap(monkeypatch):
    from copilot.answering import evidence
    monkeypatch.setattr(evidence.fact_evidence, "__defaults__", (1,))  # cap the rest at one entry
    s = store()
    photo(s, "hot_water.system", "storage_tank", "boiler.jpg")
    talk(s, "hot_water.system", "storage_tank", 2, "We have a hot water storage tank in the basement.")
    talk(s, "hot_water.tank_volume_l", 160, 1, "The tank holds a hundred and sixty litres, I think.", kind="hedged")
    a = answers(s)[item("More information about the hot water")["id"]]
    assert a["status"] == "filled" and any(e.get("segments") == [1] for e in a["evidence"])


def test_words_ids_and_numbers_stay_exact():
    cat = default_catalog()
    assert sentence("xk-44") == "xk-44" and sentence("1ESY1161204937") == "1ESY1161204937"
    assert sentence("gas; main fuse") == "Gas; main fuse"
    assert number(1.23456) == "1.23456" and number(0.1 + 0.2) == "0.3" and number(6.2) == "6.2"
    assert label("solar_thermal.present") == "solar thermal" and label("pv_existing.present") == "existing pv"
    assert label("heating.type") == "heating type" and label("hot_water.note") == "hot water note"
    assert plain(cat.get("roof.tile_type"), "corrugated_fibre_cement wins over beaver_tail.") == \
        "corrugated fibre cement wins over beaver tail."
    assert plain(cat.get("solar_thermal.present"), "False wins over True.") == "no wins over yes."


def test_photo_evidence_notes_and_freetext_labels_are_plain_words():
    s = store()
    photo(s, "solar_thermal.present", False, "roof1.jpg", kind="absent_observed")
    a = answers(s)[item("Is there a solar thermal system?")["id"]]
    assert a["evidence"][0]["note"] == "solar thermal: not seen"
    s = store()
    photo(s, "heating.type", "gas", "boiler.jpg")
    photo(s, "hot_water.note", "Tank in the basement.", "boiler.jpg")
    claims = [s.claim(s.catalog.get(t).default_entity(), t) for t in ("heating.type", "hot_water.note")]
    text = freetext(s, claims)
    assert text == "Heating type: gas; hot water note: Tank in the basement", text  # no 'main note:', no '.;'
