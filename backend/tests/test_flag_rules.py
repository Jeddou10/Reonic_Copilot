"""Flag rules (C5): planner warnings and follow-ups from the Fact Store's claims, on the example checklist's
item-topic map. Photo facts as the inspector writes them; talk facts as C2 will."""
from __future__ import annotations

import json

import jsonschema
import pytest

from copilot.config import REPO_ROOT, settings
from copilot.flags import rules as R
from copilot.fusion import FactStore, Segment, VisitContext
from copilot.fusion.mapping import build_item_topic_map

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
ITEM_MAP, _ = build_item_topic_map(ITEMS)
SCHEMA = json.loads((REPO_ROOT / "contracts" / "filled_checklist.schema.json").read_text(encoding="utf-8"))
PHOTOS = ("cab.jpg", "scb.jpg", "roof1.jpg", "roof2.jpg", "garden.jpg", "boiler.jpg")
LINES = [(0.0, "Speaker 2", "The heat pump, yes, we want that."),
         (5.0, "Speaker 2", "No heat pump for us, we keep the gas boiler."),
         (9.0, "Speaker 2", "The house is a listed building."),
         (12.0, "Speaker 1", "It is not a listed building, I checked."),
         (15.0, "Speaker 2", "The roof is asbestos sheets."),
         (18.0, "Speaker 2", "We have a tank somewhere I think."),
         (21.0, "Speaker 2", "And we want a wallbox for the car."),
         (24.0, "Speaker 2", "Solar panels, no, not for us."),
         (27.0, "Speaker 2", "Three. Flat collectors."),
         (30.0, "Speaker 2", "Three metres to the neighbour, I guess."),
         (33.0, "Speaker 1", "Six twenty to the neighbour, I measured it.")]


def store() -> FactStore:
    s = FactStore(VisitContext(visit_id="flags", segments=[Segment(i, t, spk, x) for i, (t, spk, x) in
                                                            enumerate(LINES)], photos=set(PHOTOS)))
    s.set_speaker("Speaker 1", "consultant")
    s.set_speaker("Speaker 2", "homeowner")
    return s


def photo(s: FactStore, topic, value, file, kind="observed"):
    res = s.record_fact({"topic": topic, "value": value, "kind": kind,
                         "extractedBy": {"stage": "photo_inspector", "promptVersion": "t", "model": "m"},
                         "evidence": [{"type": "photo", "file": file, "note": "seen"}]})
    assert res.ok, res.reasons


def talk(s: FactStore, topic, value, seg, quote, kind="stated"):
    res = s.record_fact({"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
                         "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]})
    assert res.ok, res.reasons


def flags_of(s: FactStore) -> dict[str, dict]:
    flags, _ = R.run(s, ITEM_MAP)
    return {f["id"]: f for f in flags}


def test_nothing_known_gives_only_the_reminders_for_what_nobody_checked():
    flags, followups = R.run(store(), ITEM_MAP)
    assert {f["id"] for f in flags} == {"rule-main_fuse_unknown", "rule-access_too_narrow"}
    assert all(f["level"] in ("medium", "low") for f in flags) and followups


def test_meter_cabinet_signs_raise_a_high_replacement_flag_with_photo_evidence():
    s = store()
    photo(s, "meter_cabinet.condition_sign", ["screw_fuses", "ferraris_meter"], "cab.jpg")
    photo(s, "meter_cabinet.replacement_needed", "yes", "cab.jpg", kind="inferred")
    f = flags_of(s)["rule-meter_cabinet_replacement"]
    assert f["level"] == "high" and "screw fuses" in f["text"] and "Meter cabinet" in f["text"]
    assert f["evidence"][0]["type"] == "photo" and f["evidence"][0]["file"] == "cab.jpg" and f["itemIds"]


def test_main_fuse_behind_a_closed_cover_is_flagged_while_a_heat_pump_is_planned():
    s = store()
    photo(s, "scb.cover_closed", True, "scb.jpg")
    f = flags_of(s)["rule-main_fuse_unknown"]
    assert "closed" in f["text"] and f["evidence"][0]["file"] == "scb.jpg"
    _, followups = R.run(s, ITEM_MAP)
    assert any("main fuse" in q["question"] for q in followups)


def test_a_read_main_fuse_or_a_declined_heat_pump_raises_no_fuse_flag():
    s = store()
    photo(s, "scb.main_fuse_rating", "3x35A", "scb.jpg")
    text = flags_of(s)["rule-main_fuse_unknown"]["text"]
    assert "not confirmed" in text and "from a photo" in text  # one photo read: not confirmed yet
    res = s.record_fact({"topic": "scb.main_fuse_rating", "value": "3x35A", "kind": "observed",
                         "extractedBy": {"stage": "photo_inspector:second_read", "promptVersion": "t", "model": "m"},
                         "evidence": [{"type": "ocr", "file": "scb.jpg", "note": "second read"}]})
    assert res.ok and "rule-main_fuse_unknown" not in flags_of(s)  # confirmed by a second read
    s2 = store()
    talk(s2, "customer.wants_heat_pump", False, 1, "No heat pump for us")
    assert ITEM_MAP.scopes and "rule-main_fuse_unknown" not in flags_of(s2)


def test_outdoor_unit_close_to_neighbours():
    s = store()
    photo(s, "hp_outdoor.distance_to_neighbour_m", 3, "garden.jpg", kind="estimated")
    f = flags_of(s)["rule-outdoor_unit_close_to_neighbour"]
    assert "about 3 m" in f["text"] and "neighbour" in f["text"]
    s2 = store()
    photo(s2, "hp_outdoor.distance_to_neighbour_m", 15, "garden.jpg")
    assert "rule-outdoor_unit_close_to_neighbour" not in flags_of(s2)


def test_neighbour_distance_uses_the_winning_measurement_not_a_losing_guess():
    """p-002: the homeowner guesses 3 m, the consultant measures 6.20 m. The claim is 6.2 (measured beats a guess),
    so the flag must say 6.2, not the smallest value anyone gave."""
    s = store()
    talk(s, "hp_outdoor.distance_to_neighbour_m", 3, 9, "Three metres to the neighbour, I guess.", kind="estimated")
    talk(s, "hp_outdoor.distance_to_neighbour_m", 6.2, 10, "Six twenty to the neighbour, I measured it.",
         kind="measured")
    claim = s.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.status == "resolved" and claim.value == 6.2 and not claim.cross_source_disagreement
    f = flags_of(s)["rule-outdoor_unit_close_to_neighbour"]
    assert "about 6.2 m" in f["text"] and "about 3 m" not in f["text"] and "not confirmed" not in f["text"]


def test_disputed_distance_keeps_the_safe_smallest_value():
    s = store()
    photo(s, "hp_outdoor.distance_to_neighbour_m", 3, "garden.jpg")
    talk(s, "hp_outdoor.distance_to_neighbour_m", 6.2, 10, "Six twenty to the neighbour, I measured it.",
         kind="measured")
    claim = s.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert R._disputed(claim)  # an observed photo distance against a measurement: photo vs talk
    text = flags_of(s)["rule-outdoor_unit_close_to_neighbour"]["text"]
    # both values with their source, so the number never contradicts the quote shown next to it (c-002: 8 vs 14)
    assert "3 m seen on a photo vs 6.2 m measured in the conversation (not confirmed)" in text


def test_settled_distance_keeps_one_number():
    s = store()
    talk(s, "hp_outdoor.distance_to_neighbour_m", 6.2, 10, "Six twenty to the neighbour, I measured it.",
         kind="measured")
    assert "about 6.2 m. Noise" in flags_of(s)["rule-outdoor_unit_close_to_neighbour"]["text"]


def test_rule_questions_use_unit_free_labels():
    assert R._label("hot_water.tank_volume_l") == "tank volume"
    assert R._label("hp_indoor.passage_width_cm") == "passage width"


def test_asbestos_is_a_high_safety_flag():
    s = store()
    photo(s, "roof.asbestos_suspect", True, "roof1.jpg")
    f = flags_of(s)["rule-asbestos"]
    assert (f["level"], f["category"]) == ("high", "safety") and "asbestos" in f["text"].lower()


def test_photos_that_disagree_on_asbestos_still_raise_the_safety_flag():
    s = store()
    photo(s, "roof.asbestos_suspect", True, "roof1.jpg")
    photo(s, "roof.asbestos_suspect", False, "roof2.jpg", kind="absent_observed")
    f = flags_of(s).get("rule-asbestos")
    assert f is not None and f["level"] == "high"


def test_no_hot_water_tank_only_without_a_storage_tank():
    s = store()
    photo(s, "hot_water.system", ["instantaneous_heater"], "boiler.jpg")
    assert "instantaneous heater" in flags_of(s)["rule-no_hot_water_tank"]["text"]
    s2 = store()
    photo(s2, "hot_water.system", ["storage_tank"], "boiler.jpg")
    assert "rule-no_hot_water_tank" not in flags_of(s2)


def test_passage_reminder_and_too_narrow():
    s = store()
    assert flags_of(s)["rule-access_too_narrow"]["level"] == "low"  # nobody measured
    n = len(s.context.segments)
    s.context.segments.append(Segment(n, 30.0, "Speaker 1", "The door down there is sixty centimetres wide."))
    talk(s, "hp_indoor.passage_width_cm", 60, n, "sixty centimetres wide", kind="measured")
    f = flags_of(s)["rule-access_too_narrow"]
    assert f["level"] == "medium" and "width 60 cm" in f["text"] and "passage" in f["text"]


def test_listed_building_from_talk():
    s = store()
    talk(s, "property.listed_building", True, 2, "The house is a listed building")
    f = flags_of(s)["rule-listed_building"]
    assert f["level"] == "high" and f["evidence"][0]["type"] == "transcript"


def test_sources_that_disagree_get_a_conflict_flag_naming_the_topic():
    s = store()
    photo(s, "roof.tile_type", "beaver_tail", "roof1.jpg")
    photo(s, "roof.tile_type", "frankfurt_pan", "roof2.jpg")
    conflicts = [f for f in flags_of(s).values() if f["category"] == "conflict"]
    assert len(conflicts) == 1 and "tile" in conflicts[0]["text"]
    assert {e["file"] for e in conflicts[0]["evidence"]} == {"roof1.jpg", "roof2.jpg"}  # both sides


def test_output_matches_the_contract():
    s = store()
    photo(s, "scb.cover_closed", True, "scb.jpg")
    photo(s, "roof.asbestos_suspect", True, "roof1.jpg")
    flags, followups = R.run(s, ITEM_MAP)
    defs = SCHEMA["$defs"]
    for f in flags:
        jsonschema.validate(f, {"$defs": defs, "$ref": "#/$defs/Flag"})
    for q in followups:
        jsonschema.validate(q, {"$defs": defs, "$ref": "#/$defs/FollowUp"})
    assert len({f["id"] for f in flags}) == len(flags)


def test_a_flag_is_also_linked_to_the_photo_items_of_its_evidence():
    s = store()
    photo(s, "scb.cover_closed", True, "scb.jpg")
    flags, _ = R.run(s, ITEM_MAP, {"scb.jpg": ["item-service-box-photo"]})
    assert "item-service-box-photo" in next(f for f in flags if f["id"] == "rule-main_fuse_unknown")["itemIds"]


# ------------------------------------------------------------------ review findings (C5 audit)

def test_a_safety_signal_on_one_side_of_a_dispute_still_raises_the_flag():
    s = store()
    photo(s, "roof.asbestos_suspect", False, "roof1.jpg", kind="absent_observed")
    talk(s, "roof.asbestos_suspect", True, 4, "The roof is asbestos sheets")
    f = flags_of(s).get("rule-asbestos")
    assert f is not None and "not confirmed" in f["text"]


def test_listed_building_said_by_one_person_is_flagged_as_not_confirmed():
    s = store()
    talk(s, "property.listed_building", True, 2, "The house is a listed building")
    talk(s, "property.listed_building", False, 3, "It is not a listed building")
    f = flags_of(s).get("rule-listed_building")
    assert f is not None and "not confirmed" in f["text"]


def test_disputed_distances_still_warn_about_the_closer_one():
    s = store()
    photo(s, "hp_outdoor.distance_to_neighbour_m", 3, "garden.jpg", kind="estimated")
    photo(s, "hp_outdoor.distance_to_neighbour_m", 15, "roof1.jpg", kind="estimated")
    f = flags_of(s)["rule-outdoor_unit_close_to_neighbour"]
    assert "3 m estimated on a photo vs 15 m estimated on a photo" in f["text"]


def test_main_fuse_readings_that_disagree_are_named():
    s = store()
    photo(s, "scb.main_fuse_rating", "3x35A", "scb.jpg")
    photo(s, "scb.main_fuse_rating", "3x63A", "cab.jpg")
    text = flags_of(s)["rule-main_fuse_unknown"]["text"]
    assert "disagree" in text and "35" in text and "63" in text


def test_nothing_recorded_never_claims_a_photo_is_missing():
    assert "recorded" in flags_of(store())["rule-main_fuse_unknown"]["text"]


def test_meter_cabinet_flag_survives_a_declined_pv_when_a_heat_pump_is_wanted():
    s = store()
    talk(s, "customer.wants_pv", False, 7, "Solar panels, no, not for us")
    photo(s, "meter_cabinet.replacement_needed", "yes", "cab.jpg", kind="inferred")
    assert "rule-meter_cabinet_replacement" in flags_of(s)


def test_a_wallbox_wish_alone_makes_the_main_fuse_matter():
    s = store()
    talk(s, "customer.wants_heat_pump", False, 1, "No heat pump for us")
    talk(s, "customer.wallbox_wish", True, 6, "we want a wallbox", kind="wish")
    assert "rule-main_fuse_unknown" in flags_of(s)


def test_no_tank_is_not_stated_as_fact_when_someone_mentions_a_tank():
    s = store()
    photo(s, "hot_water.system", ["instantaneous_heater"], "boiler.jpg")
    talk(s, "hot_water.system", ["storage_tank"], 5, "We have a tank somewhere I think", kind="hedged")
    f = flags_of(s).get("rule-no_hot_water_tank")
    assert f is None or ("Possibly" in f["text"] and "not confirmed" in f["text"])


def test_missing_evidence_questions_are_not_turned_into_follow_ups_yet():
    _, followups = R.run(store(), ITEM_MAP)
    assert not any("No evidence yet" in q["question"] for q in followups)


def test_follow_ups_from_store_questions_use_planner_wording():
    s = store()
    photo(s, "roof.tile_type", "beaver_tail", "roof1.jpg")
    photo(s, "roof.tile_type", "frankfurt_pan", "roof2.jpg")
    _, followups = R.run(s, ITEM_MAP)
    assert any(q["question"] == "The sources disagree on the tile type: which is right?" for q in followups)
    assert not any("below 0.5" in q["question"] or "Equally strong" in q["question"] for q in followups)


# ------------------------------------------------------------------------------------------- disputes on unlinked topics


def test_photo_vs_talk_dispute_on_a_topic_no_item_asks_is_flagged_on_the_same_kind_of_item():
    """c-001: two collectors on both roof photos, the homeowner says "Three." No item asks the collector count, but
    the "Solar thermal" item asks about solar_thermal, so the dispute goes there with both sides as evidence."""
    s = store()
    photo(s, "solar_thermal.collector_count", 2, "roof1.jpg")
    photo(s, "solar_thermal.collector_count", 2, "roof2.jpg")
    talk(s, "solar_thermal.collector_count", 3, 8, "Three.")
    assert "solar_thermal.collector_count" not in {t for link in ITEM_MAP.links.values() for t in link.topics}
    f = flags_of(s)["rule-conflict-solar_thermal.collector_count"]
    solar_items = {i for i, link in ITEM_MAP.links.items() if "solar_thermal.present" in link.topics}
    assert "collector count" in f["text"] and "2" in f["text"] and "3" in f["text"]
    assert solar_items and solar_items <= set(f["itemIds"])
    types = {e["type"] for e in f["evidence"]}
    assert types == {"photo", "transcript"}  # both sides, so the grounding verifier keeps the flag
    jsonschema.validate({"flags": [f]}, {"type": "object", "properties": {"flags": {"type": "array",
                         "items": SCHEMA["$defs"]["Flag"]}}, "$defs": SCHEMA["$defs"]})


def test_photo_vs_photo_tie_on_an_unlinked_topic_stays_quiet():
    s = store()
    photo(s, "solar_thermal.collector_count", 2, "roof1.jpg")
    photo(s, "solar_thermal.collector_count", 3, "roof2.jpg")
    assert "rule-conflict-solar_thermal.collector_count" not in flags_of(s)


def test_dispute_on_a_kind_of_thing_no_item_asks_about_stays_quiet():
    s = store()
    photo(s, "wallbox_existing.present", True, "garden.jpg")
    talk(s, "wallbox_existing.present", False, 6, "And we want a wallbox for the car.")
    assert "rule-conflict-wallbox_existing.present" not in flags_of(s)


# ------------------------------------------------------------------------------------------- after a Refine edit

NEIGHBOUR = "hp_outdoor.distance_to_neighbour_m"
PASSAGE = ("hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm")


def asking(*topics: str) -> list[str]:
    return [i for i, link in ITEM_MAP.links.items() if set(link.topics) & set(topics)]


def answer(item_id: str, status: str = "filled", band: str | None = None, text: str | None = None) -> dict:
    value = {"partIds": [ITEM_MAP.get(item_id).value_map[band]]} if band else {"text": text or "x"}
    return {"itemId": item_id, "status": status, "value": value if status == "filled" else None}


def after_edit(s: FactStore, answers: list[dict]) -> tuple[dict[str, dict], list[dict]]:
    flags, followups = R.run(s, ITEM_MAP, planner_answers={a["itemId"]: a for a in answers})
    return {f["id"]: f for f in flags}, followups


def close_neighbour() -> FactStore:
    s = store()
    photo(s, NEIGHBOUR, 3, "garden.jpg", kind="estimated")
    assert "rule-outdoor_unit_close_to_neighbour" in flags_of(s)
    return s


def test_a_far_band_the_store_cannot_hold_settles_the_neighbour_warning_and_its_question():
    """Live c-001: the planner answers "Detached (> 50 m)", a band and no number, so the store keeps "about 3 m": the
    warning and its question must not contradict the planner's answer."""
    s = close_neighbour()
    flags, followups = after_edit(s, [answer(i, band=">50") for i in asking(NEIGHBOUR)])
    assert "rule-outdoor_unit_close_to_neighbour" not in flags
    assert not any("neighbour" in q["question"] for q in followups)


@pytest.mark.parametrize("band", ["<5", "5-10"])
def test_a_close_band_confirms_the_neighbour_warning(band):
    """Review of #95: the planner confirming the unit is close must not silence "noise limits may apply"."""
    flags, _ = after_edit(close_neighbour(), [answer(i, band=band) for i in asking(NEIGHBOUR)])
    assert "rule-outdoor_unit_close_to_neighbour" in flags


def test_a_not_applicable_answer_settles_nothing():
    s = close_neighbour()
    talk(s, "property.listed_building", True, 2, "The house is a listed building")
    items = asking(NEIGHBOUR, "property.listed_building")
    flags, _ = after_edit(s, [answer(i, status="not_applicable") for i in items])
    assert {"rule-outdoor_unit_close_to_neighbour", "rule-listed_building"} <= set(flags)


def test_the_listed_building_flag_only_follows_the_store():
    s = store()
    talk(s, "property.listed_building", True, 2, "The house is a listed building")
    flags, _ = after_edit(s, [answer(i, band="false") for i in asking("property.listed_building")
                              if ITEM_MAP.get(i).value_map and "false" in ITEM_MAP.get(i).value_map])
    assert "rule-listed_building" in flags  # an answer that did not reach the store settles no safety flag


def test_a_planner_value_that_reached_the_store_keeps_the_rule_on_that_value():
    s = store()
    photo(s, NEIGHBOUR, 15, "garden.jpg", kind="estimated")
    assert s.record_user_correction(NEIGHBOUR, 4, author="Planner").ok
    flags, _ = after_edit(s, [answer(i, band=">50") for i in asking(NEIGHBOUR)])
    assert "about 4 m" in flags["rule-outdoor_unit_close_to_neighbour"]["text"]


def test_a_passage_answer_settles_only_the_not_measured_reminder():
    s = store()
    assert flags_of(s)["rule-access_too_narrow"]["category"] == "missing"
    flags, _ = after_edit(s, [answer(i, text="75 cm wide, 190 cm high") for i in asking(*PASSAGE)])
    assert "rule-access_too_narrow" not in flags
    photo(s, "hp_indoor.passage_width_cm", 60, "boiler.jpg", kind="measured")
    flags, _ = after_edit(s, [answer(i, text="60 cm wide, 200 cm high") for i in asking(*PASSAGE)])
    assert flags["rule-access_too_narrow"]["level"] == "medium"  # too narrow stays: free text is not parsed


def test_a_conflict_on_an_item_the_planner_answered_is_settled():
    """The tile type's 'other' option is no store value: the planner's choice still settles the dispute."""
    s = store()
    photo(s, "roof.tile_type", "beaver_tail", "roof1.jpg")
    photo(s, "roof.tile_type", "frankfurt_pan", "roof2.jpg")
    flags, _ = after_edit(s, [answer(i, band="other") for i in asking("roof.tile_type")])
    assert not [f for f in flags.values() if f["category"] == "conflict"]
    flags, _ = after_edit(s, [])
    assert [f for f in flags.values() if f["category"] == "conflict"]


def test_a_safety_flag_no_item_asks_about_is_never_settled_by_an_edit():
    s = store()
    talk(s, "roof.asbestos_suspect", True, 4, "The roof is asbestos sheets.")
    flags, _ = after_edit(s, [answer(i) for i in ITEM_MAP.links])  # the planner answered every item
    assert "rule-asbestos" in flags


# ------------------------------------------------------------------------------------------- existing systems and PV

PV_LINES = [(0.0, "Speaker 1", "That's your son's balcony kit. Photo of that as well."),
            (5.0, "Speaker 2", "So instead I just put a solar thermal system up there."),
            (9.0, "Speaker 2", "Solar panels, no, not for us.")]


def pv_store() -> FactStore:
    s = FactStore(VisitContext(visit_id="pv", segments=[Segment(i, t, spk, x) for i, (t, spk, x) in
                                                         enumerate(PV_LINES)], photos=set(PHOTOS)))
    s.set_speaker("Speaker 1", "consultant")
    s.set_speaker("Speaker 2", "homeowner")
    return s


def test_undocumented_pv_names_the_detail_that_was_said():
    """c-003: "The existing PV system was mentioned" did not say it is the son's balcony kit."""
    s = pv_store()
    talk(s, "pv_existing.present", True, 0, "That's your son's balcony kit.")
    talk(s, "pv_existing.detail", "balcony kit", 0, "That's your son's balcony kit.")
    f = flags_of(s)["rule-existing_system_undocumented"]
    assert "existing PV system (balcony kit)" in f["text"]
    assert any(e.get("type") == "transcript" for e in f["evidence"])


def test_undocumented_pv_without_detail_keeps_the_plain_wording():
    s = pv_store()
    talk(s, "pv_existing.present", True, 0, "That's your son's balcony kit.")
    assert "The existing PV system was mentioned" in flags_of(s)["rule-existing_system_undocumented"]["text"]


def test_solar_thermal_on_a_roof_that_gets_pv_must_be_decided():
    """Transcript 2: the old solar thermal competes with the planned PV; its pipes must be capped if it comes off."""
    s = pv_store()
    photo(s, "solar_thermal.present", True, "roof1.jpg")
    talk(s, "solar_thermal.present", True, 1, "So instead I just put a solar thermal system up there.")
    f = flags_of(s)["rule-solar_thermal_with_pv"]
    assert "solar thermal" in f["text"] and f["category"] == "overlooked"
    solar_items = {i for i, link in ITEM_MAP.links.items() if "solar_thermal.present" in link.topics}
    assert solar_items & set(f["itemIds"])


def test_no_solar_thermal_flag_when_pv_is_declined_or_there_is_no_solar_thermal():
    s = pv_store()
    photo(s, "solar_thermal.present", False, "roof1.jpg", kind="absent_observed")
    assert "rule-solar_thermal_with_pv" not in flags_of(s)
    s = pv_store()
    photo(s, "solar_thermal.present", True, "roof1.jpg")
    talk(s, "customer.wants_pv", False, 2, "Solar panels, no, not for us.", kind="wish")
    assert "rule-solar_thermal_with_pv" not in flags_of(s)


def test_same_text_flags_and_questions_are_merged_once():
    from copilot.pipeline import dedupe_followups, merge_same_text
    flags = merge_same_text([{"id": "a", "text": "Retake meter photo", "itemIds": ["i1"], "evidence": [{"file": "x"}]},
                             {"id": "b", "text": "Retake meter photo", "itemIds": ["i2"], "evidence": [{"file": "x"}]},
                             {"id": "c", "text": "Other", "itemIds": ["i3"], "evidence": []}], "text")
    assert [f["id"] for f in flags] == ["a", "c"] and flags[0]["itemIds"] == ["i1", "i2"]
    assert flags[0]["evidence"] == [{"file": "x"}]
    qs = dedupe_followups([
        {"itemIds": ["y"], "audience": "consultant", "question": "Please confirm the build year: 1959 (not confirmed)."},
        {"itemIds": ["y"], "audience": "consultant",
         "question": "Please confirm the build year: the evidence is weak (a poor photo or a hedged statement)."},
        {"itemIds": ["z"], "audience": "consultant",
         "question": "Please confirm the build year: the evidence is weak (a poor photo or a hedged statement)."}])
    assert [q["question"].split(":")[1].strip()[:4] for q in qs] == ["1959", "the "]
    assert qs[1]["itemIds"] == ["z"]


def test_dedupe_keeps_one_specific_question_per_object():
    from copilot.pipeline import dedupe_followups
    qs = dedupe_followups([
        {"itemIds": ["m"], "audience": "consultant", "question": "Please confirm the meter number: 1ESY1 (not confirmed)."},
        {"itemIds": ["m"], "audience": "consultant", "question": "Please confirm the meter number: 7EBZ2 (not confirmed)."},
        {"itemIds": ["m"], "audience": "consultant",
         "question": "Please confirm the meter number: it could be read in more than one way."}])
    assert [q["question"].split(": ")[1][:5] for q in qs] == ["1ESY1", "7EBZ2"]  # both meters asked, generic dropped
