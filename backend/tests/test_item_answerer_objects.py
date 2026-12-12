"""Items that read every object of one kind (`entitySelector: "all <type>"`, C4 answer accuracy, 2026-12-12).

Found on the cached eval: the transcript analyst puts facts on named objects (`hot_water:solar_tank`,
`hot_water:attic_shower`, `hp_indoor_site:boiler_room_door`, `hp_outdoor_site:side_passage`) while these items read
only `<type>:main`, so a 300 l solar tank, an attic instantaneous heater, a measured door or a measured distance to the
neighbours never reached the checklist.
"""
from __future__ import annotations

import json

from copilot.answering import answer_items
from copilot.config import settings
from copilot.fusion import FactStore, Segment, VisitContext
from copilot.fusion.mapping import build_item_topic_map

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
ITEM_MAP, _ = build_item_topic_map(ITEMS)
LINES = [(0.0, "Speaker 2", "The solar tank under the stairs holds three hundred litres."),
         (4.0, "Speaker 2", "Up in the attic there is a little instantaneous water heater."),
         (8.0, "Speaker 1", "One eighty-five to the underside of the beam."),
         (12.0, "Speaker 1", "The boiler room door is seventy-one wide and one ninety-eight high."),
         (16.0, "Speaker 1", "Three sixty to the neighbour's kitchen window, measured."),
         (20.0, "Speaker 1", "The neighbours' own heat pump stands two metres from their wall.")]


def store() -> FactStore:
    s = FactStore(VisitContext(visit_id="objects", segments=[Segment(i, t, spk, x) for i, (t, spk, x) in enumerate(LINES)],
                               photos={"garden.jpg"}))
    s.set_speaker("Speaker 1", "consultant")
    s.set_speaker("Speaker 2", "homeowner")
    return s


def talk(s: FactStore, topic, value, seg, quote, entity, kind="stated"):
    res = s.record_fact({"topic": topic, "value": value, "kind": kind, "entity": entity,
                         "extractedBy": {"stage": "transcript_analyst"},
                         "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]})
    assert res.ok, res.reasons


def photo_guess(s: FactStore, value: float) -> None:
    res = s.record_fact({"topic": "hp_outdoor.distance_to_neighbour_m", "value": value, "kind": "estimated",
                         "confidence": 0.2, "extractedBy": {"stage": "photo_inspector"},
                         "evidence": [{"type": "photo", "file": "garden.jpg"}]})
    assert res.ok, res.reasons
    assert s.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m").status == "needs_human"


def item(title: str) -> dict:
    return next(i for i in ITEMS if i["title"].startswith(title))


def answer(s: FactStore, title: str) -> dict:
    it = item(title)
    return next(a for a in answer_items([it], ITEM_MAP, s, {"photo", "talk"}).answers if a["itemId"] == it["id"])


def option(it: dict, text: str) -> str:
    return next(p["id"] for p in it["parts"] if p["text"].startswith(text))


def test_hot_water_supply_ticks_every_object_of_the_house():
    s = store()
    talk(s, "hot_water.system", "storage_tank", 0, "The solar tank under the stairs", "hot_water:solar_tank")
    talk(s, "hot_water.system", "instantaneous_heater", 1, "a little instantaneous water heater", "hot_water:attic")
    it = item("How is hot water supplied?")
    a = answer(s, "How is hot water supplied?")
    assert a["status"] == "filled"
    assert set(a["value"]["partIds"]) == {option(it, "Hot water storage tank"), option(it, "Instantaneous")}
    assert {tuple(e["segments"]) for e in a["evidence"]} == {(0,), (1,)}


def test_more_hot_water_names_the_tank_the_volume_belongs_to():
    s = store()
    talk(s, "hot_water.tank_volume_l", 300, 0, "holds three hundred litres", "hot_water:solar_tank")
    a = answer(s, "More information about the hot water")
    assert a["status"] == "filled" and "300" in a["value"]["text"]


def test_narrowest_passage_is_the_lowest_point_across_named_points():
    s = store()
    talk(s, "hp_indoor.passage_height_cm", 185, 2, "One eighty-five to the underside of the beam",
         "hp_indoor_site:beam", kind="measured")
    talk(s, "hp_indoor.passage_width_cm", 71, 3, "seventy-one wide", "hp_indoor_site:boiler_room_door", kind="measured")
    talk(s, "hp_indoor.passage_height_cm", 198, 3, "one ninety-eight high", "hp_indoor_site:boiler_room_door",
         kind="measured")
    a = answer(s, "What are the dimensions of the narrowest")
    assert a["status"] == "filled"
    text = a["value"]["text"]
    assert "71 cm" in text and "185 cm" in text and "198" not in text, text
    assert "beam" in text and "boiler room door" in text  # the point each value was measured at


def test_a_photo_guess_on_the_site_does_not_block_a_measurement_in_the_same_option():
    s = store()
    photo_guess(s, 3.0)
    talk(s, "hp_outdoor.distance_to_neighbour_m", 3.6, 4, "Three sixty to the neighbour's kitchen window, measured",
         "hp_outdoor_site:side_passage", kind="measured")
    it = item("How far is the heat pump's location from neighbouring buildings?")
    a = answer(s, "How far is the heat pump's location from neighbouring buildings?")
    assert a["status"] == "filled" and a["value"]["partIds"] == [option(it, "<")], a


def test_a_photo_guess_in_another_option_still_goes_to_a_person():
    s = store()
    photo_guess(s, 8.0)
    talk(s, "hp_outdoor.distance_to_neighbour_m", 3.6, 4, "Three sixty to the neighbour's kitchen window, measured",
         "hp_outdoor_site:side_passage", kind="measured")
    a = answer(s, "How far is the heat pump's location from neighbouring buildings?")
    assert a["status"] == "needs_human" and a["value"] is None


def test_objects_of_another_property_are_never_read():
    s = store()
    s.add_entity("hp_outdoor_site:neighbours", scope="other_property")
    talk(s, "hp_outdoor.distance_to_neighbour_m", 2, 5, "two metres from their wall", "hp_outdoor_site:neighbours")
    a = answer(s, "How far is the heat pump's location from neighbouring buildings?")
    assert a["status"] == "missing" and a["value"] is None


# ------------------------------------------------------------------------------------- flags see what the item shows

def flag_ids(s: FactStore) -> set[str]:
    from copilot.flags import rules

    flags, _ = rules.run(s, ITEM_MAP)
    return {f["id"] for f in flags}


def test_flags_read_every_object_the_item_reads():
    """Review finding: with facts on named objects only, the passage reminder said "not measured", the neighbour
    warning was missing and "no hot water tank" fired, while the items showed 71 cm, < 5 m and a storage tank."""
    s = store()
    talk(s, "hp_indoor.passage_width_cm", 71, 3, "seventy-one wide", "hp_indoor_site:boiler_room_door", kind="measured")
    talk(s, "hp_indoor.passage_height_cm", 185, 2, "One eighty-five to the underside of the beam",
         "hp_indoor_site:beam", kind="measured")
    talk(s, "hp_outdoor.distance_to_neighbour_m", 3.6, 4, "Three sixty to the neighbour's kitchen window, measured",
         "hp_outdoor_site:side_passage", kind="measured")
    talk(s, "hot_water.system", "instantaneous_heater", 1, "a little instantaneous water heater", "hot_water:main")
    talk(s, "hot_water.system", "storage_tank", 0, "The solar tank under the stairs", "hot_water:solar_tank")
    ids = flag_ids(s)
    assert "rule-outdoor_unit_close_to_neighbour" in ids
    assert "rule-no_hot_water_tank" not in ids
    assert "rule-access_too_narrow" not in ids  # measured and wide enough: no "not measured" reminder either


def test_the_narrowest_point_on_any_object_raises_the_passage_warning():
    s = FactStore(VisitContext(visit_id="narrow", segments=[Segment(0, 0.0, "Speaker 1", "The door is sixty wide.")],
                               photos=set()))
    s.set_speaker("Speaker 1", "consultant")
    talk(s, "hp_indoor.passage_width_cm", 60, 0, "The door is sixty wide", "hp_indoor_site:door", kind="measured")
    assert "rule-access_too_narrow" in flag_ids(s)


# ------------------------------------------------------------------------------------- quoted wishes read cleanly

def test_quoted_texts_join_cleanly_and_a_bare_number_reply_moves_to_the_note():
    """Demo finding (c-002): "Other wish: The cooker we'd like to keep., I'd hoped for forty" on screen."""
    from copilot.answering.render import is_fragment, value_text

    topic = store().catalog.get("customer.other_wish")
    assert value_text(topic, ["The cooker we'd like to keep.", "No heat pump on the front"]) == \
        "The cooker we'd like to keep; No heat pump on the front"
    assert is_fragment("I'd hoped for forty") and is_fragment("Honestly, 40.")
    assert not is_fragment("Keep the old one.") and not is_fragment("The cooker we'd like to keep.")

    s = FactStore(VisitContext(visit_id="wish", photos=set(), segments=[
        Segment(0, 0.0, "Speaker 1", "So all in, we're at around sixty-two thousand."),
        Segment(1, 4.0, "Speaker 2", "Honestly, I'd hoped for forty."),
        Segment(2, 8.0, "Speaker 1", "And the gas stays for the cooker?"),
        Segment(3, 12.0, "Speaker 2", "Well, yes. The cooker we'd like to keep.")]))
    s.set_speaker("Speaker 1", "consultant")
    s.set_speaker("Speaker 2", "homeowner")
    for seg, quote, value in ((1, "Honestly, I'd hoped for forty", "I'd hoped for forty"),
                              (3, "The cooker we'd like to keep", "The cooker we'd like to keep")):
        res = s.record_fact({"topic": "customer.other_wish", "value": value, "kind": "wish",
                             "extractedBy": {"stage": "transcript_analyst"},
                             "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]})
        assert res.ok, res.reasons
    it = item("Other customer wishes")
    a = next(x for x in answer_items([it], ITEM_MAP, s, {"photo", "talk"}).answers)
    assert a["status"] == "filled" and "forty" not in a["value"]["text"] and "cooker" in a["value"]["text"]
    assert "I'd hoped for forty" in a["note"]
    assert any("forty" in (e.get("quote") or "") for e in a["evidence"])  # still cited
