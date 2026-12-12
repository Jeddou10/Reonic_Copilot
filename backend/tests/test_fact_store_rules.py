"""Fact Store rules from the second review (2026-12-12): each test reproduces a bug found on `main` before the fix.
Plain fact lists, no model calls, no data files."""
from __future__ import annotations

import pytest

from copilot.fusion import FactStore, Segment, VisitContext
from copilot.fusion.topics import Topic, default_catalog

EX = {"stage": "test"}
PHOTOS = {"tile.jpeg", "meter.jpeg"}


def store_with(lines: list[tuple[str, str]], speakers: dict[str, str] | None = None, categories=None) -> FactStore:
    segs = [Segment(index=i, time=float(i * 10), speaker=spk, text=text) for i, (spk, text) in enumerate(lines)]
    store = FactStore(VisitContext(visit_id="rules", segments=segs, photos=set(PHOTOS), photo_categories=categories))
    for label, role in (speakers or {}).items():
        store.set_speaker(label, role)
    return store


def said(topic, value, kind, seg, quote, **kw):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": EX,
            "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}], **kw}


def seen(topic, value, file="tile.jpeg", kind="observed", **kw):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": EX,
            "evidence": [{"type": "photo", "file": file}], "confidence": 0.85, **kw}


def ok(store: FactStore, fact: dict) -> str:
    res = store.record_fact(fact)
    assert res.ok, res.reasons
    return res.fact_id


# ------------------------------------------------------------------------------------------- kind fits evidence


def test_talk_fact_cannot_claim_to_be_seen():
    store = store_with([("Speaker 2", "They are beaver tails.")], {"Speaker 2": "homeowner"})
    res = store.record_fact(said("roof.tile_type", "beaver_tail", "observed", 0, "They are beaver tails."))
    assert not res.ok and "photo or ocr evidence" in " ".join(res.reasons)
    ok(store, seen("roof.tile_type", "frankfurt_pan"))
    ok(store, said("roof.tile_type", "beaver_tail", "stated", 0, "They are beaver tails."))
    claim = store.claim("roof:main", "roof.tile_type")
    assert claim.status == "resolved" and claim.value == "frankfurt_pan"  # the photo wins, no fake tie


def test_photo_fact_cannot_claim_to_be_said():
    store = store_with([])
    res = store.record_fact(seen("roof.tile_type", "frankfurt_pan", kind="stated"))
    assert not res.ok and "transcript, voice_note or email" in " ".join(res.reasons)


def test_measured_may_come_from_talk_or_photo():
    store = store_with([("Speaker 1", "Seven forty. To their back wall.")], {"Speaker 1": "consultant"})
    ok(store, said("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", 0, "Seven forty."))


def test_estimate_by_eye_from_a_photo_is_allowed_and_ranks_below_a_statement():
    # The photo inspector records a distance judged by eye as 'estimated' (B4): never 'observed', never refused.
    store = store_with([("Speaker 1", "About twelve metres to the neighbours.")], {"Speaker 1": "consultant"})
    ok(store, seen("hp_outdoor.distance_to_neighbour_m", 3, file="meter.jpeg", kind="estimated"))
    ok(store, said("hp_outdoor.distance_to_neighbour_m", 12, "stated", 0, "About twelve metres to the neighbours."))
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.value == 12  # the consultant's statement outranks the photo estimate


# ------------------------------------------------------------------------------------------- supersedes


def test_talk_cannot_supersede_a_photo_fact():
    store = store_with([("Speaker 2", "No, the tiles are beaver tails.")], {"Speaker 2": "homeowner"})
    photo_id = ok(store, seen("roof.tile_type", "frankfurt_pan"))
    res = store.record_fact(said("roof.tile_type", "beaver_tail", "stated", 0, "the tiles are beaver tails",
                                 supersedes=photo_id))
    assert not res.ok and "one speaker correcting their own statement" in " ".join(res.reasons)
    assert store.fact(photo_id).status == "active"
    assert store.claim("roof:main", "roof.tile_type").value == "frankfurt_pan"


def test_rejected_correction_gives_the_corrected_value_back():
    store = store_with([("Speaker 2", "The meter is in the cellar."), ("Speaker 2", "No wait, it is in the attic.")],
                       {"Speaker 2": "homeowner"})
    first = ok(store, said("meter.location", "cellar", "stated", 0, "The meter is in the cellar."))
    fix = ok(store, said("meter.location", "attic", "stated", 1, "it is in the attic", supersedes=first,
                         speaker_role="homeowner"))
    assert store.fact(first).status == "superseded"
    store.set_speaker("Speaker 2", "other_present")  # the correction's explicit role no longer matches: rejected
    assert store.fact(fix).status == "rejected" and store.fact(first).status == "active"
    assert store.claim("meter:main", "meter.location").status == "resolved"
    store.set_speaker("Speaker 2", "homeowner")  # mapped back: the correction counts again
    assert store.fact(fix).status == "active" and store.fact(first).status == "superseded"
    assert store.claim("meter:main", "meter.location").value == "attic"


def test_review_rejection_of_a_correction_still_restores():
    store = store_with([("Speaker 2", "Forty degrees."), ("Speaker 2", "No, thirty-five degrees.")],
                       {"Speaker 2": "homeowner"})
    first = ok(store, said("roof.pitch_deg", 40, "stated", 0, "Forty degrees."))
    fix = ok(store, said("roof.pitch_deg", 35, "stated", 1, "thirty-five degrees", supersedes=first))
    store.reject_fact(fix, "reviewer: misheard")
    assert store.fact(first).status == "active"
    assert store.claim("roof:main", "roof.pitch_deg").value == 40
    store.set_speaker("Speaker 2", "other_present")  # re-verification keeps the reviewer's rejection
    assert store.fact(fix).status == "rejected"


def test_rejecting_the_last_correction_of_a_chain_restores_only_the_step_before():
    # gas -> no, a heater -> no, a tank; a reviewer rejects "tank". Only "heater" comes back: "combi boiler" was
    # taken back by the speaker, so it stays superseded (on a multi-valued topic it would otherwise join the answer)
    store = store_with([("Speaker 2", "Hot water comes from the combi boiler."),
                        ("Speaker 2", "No, sorry, a small heater under the sink."),
                        ("Speaker 2", "Actually it is a storage tank in the cellar.")], {"Speaker 2": "homeowner"})
    first = ok(store, said("hot_water.system", "combi_boiler", "stated", 0, "the combi boiler"))
    second = ok(store, said("hot_water.system", "instantaneous_heater", "stated", 1, "a small heater under the sink",
                            supersedes=first))
    third = ok(store, said("hot_water.system", "storage_tank", "stated", 2, "a storage tank in the cellar",
                           supersedes=second))
    store.reject_fact(third, "reviewer: misheard")
    for _ in range(2):  # the same state right after the rejection and after a full re-verification
        assert [store.fact(f).status for f in (first, second, third)] == ["superseded", "active", "rejected"]
        assert store.claim("hot_water:main", "hot_water.system").value == ["instantaneous_heater"]
        store.reverify()


# ------------------------------------------------------------------------------------------- wishes


def test_customer_wish_beats_the_consultants_paraphrase():
    store = store_with([("Speaker 2", "Fifteen."), ("Speaker 1", "So ten kilowatt hours then.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    ok(store, said("customer.battery_wish", "fifteen", "wish", 0, "Fifteen.", unit="kWh"))
    ok(store, said("customer.battery_wish", "ten", "wish", 1, "So ten kilowatt hours then.", unit="kWh"))
    claim = store.claim("customer:main", "customer.battery_wish")
    assert claim.value == 15 and claim.rule.startswith("none:stated:homeowner")


def test_a_wish_only_the_consultant_reports_still_counts():
    store = store_with([("Speaker 1", "They want a fifteen kilowatt hour battery.")], {"Speaker 1": "consultant"})
    ok(store, said("customer.battery_wish", "fifteen", "wish", 0, "a fifteen kilowatt hour battery", unit="kWh"))
    assert store.claim("customer:main", "customer.battery_wish").value == 15


# ------------------------------------------------------------------------------------------- personal data


def test_planner_edit_fills_personal_data():
    store = store_with([("Speaker 1", "hello")])
    assert store.record_user_correction("person.date_of_birth", "1966-03-17", author="planner").ok
    claim = store.claim("person:main", "person.date_of_birth")
    assert claim.status == "resolved" and claim.value == "1966-03-17"


# ------------------------------------------------------------------------------------------- hedges and estimates


def test_lone_hedge_needs_a_human_but_two_hedges_fill():
    lines = [("Speaker 2", "Built in nineteen ninety, I think."), ("Speaker 3", "Nineteen ninety, I believe.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    ok(store, said("property.build_year", "nineteen ninety", "hedged", 0, "Built in nineteen ninety, I think."))
    claim = store.claim("property:main", "property.build_year")
    assert claim.status == "needs_human" and claim.confidence == 0.45
    store.set_speaker("Speaker 3", "other_present")
    ok(store, said("property.build_year", "nineteen ninety", "hedged", 1, "Nineteen ninety, I believe."))
    assert store.claim("property:main", "property.build_year").status == "resolved"


def test_lone_estimate_still_fills_with_low_confidence():
    store = store_with([("Speaker 2", "Ten, twelve metres?")], {"Speaker 2": "homeowner"})
    ok(store, said("hp_outdoor.distance_to_neighbour_m", 11, "estimated", 0, "Ten, twelve metres?"))
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.status == "resolved" and claim.confidence == 0.6


# ------------------------------------------------------------------------------------------- text compare


def test_negated_text_disagrees():
    store = store_with([("Speaker 2", "The meter is in the basement."),
                        ("Speaker 1", "Not in the basement, it is in the garage.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    ok(store, said("meter.location", "in the basement", "stated", 0, "The meter is in the basement."))
    ok(store, said("meter.location", "not in the basement, in the garage", "stated", 1,
                   "Not in the basement, it is in the garage."))
    claim = store.claim("meter:main", "meter.location")
    assert len(claim.opposing) == 1 and "garage" in claim.value


def test_longer_text_without_negation_still_agrees():
    store = store_with([("Speaker 2", "It is a Vaillant."), ("Speaker 1", "Vaillant ecoTEC plus.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    ok(store, said("heating.brand_model", "Vaillant", "stated", 0, "It is a Vaillant."))
    ok(store, said("heating.brand_model", "Vaillant ecoTEC plus", "stated", 1, "Vaillant ecoTEC plus."))
    claim = store.claim("heating_system:main", "heating.brand_model")
    assert not claim.opposing and claim.rule == "text:agree(2)"


# ------------------------------------------------------------------------------------------- announced photos


def test_announced_photo_counts_only_from_an_eligible_speaker():
    store = store_with([("Speaker 4", "I'll take a photo of the nameplate.")], categories={"tile.jpeg": ["other"]})
    ok(store, said("evidence.photo_announced", ["heating_nameplate"], "announced", 0, "I'll take a photo of the nameplate."))

    def missing() -> int:
        return len([q for q in store.open_questions() if q.reason == "announced_photo_missing"])

    assert missing() == 0  # speaker not mapped yet: could be a video
    store.set_speaker("Speaker 4", "media")
    assert missing() == 0
    store.set_speaker("Speaker 4", "consultant")
    assert missing() == 1


# ------------------------------------------------------------------------------------------- units in the value


def test_unit_word_inside_the_value_is_converted():
    store = store_with([("Speaker 1", "It is seventy centimetres to the fence.")], {"Speaker 1": "consultant"})
    fid = ok(store, said("hp_outdoor.distance_to_neighbour_m", "seventy centimetres", "measured", 0, "seventy centimetres"))
    assert store.fact(fid).value == 0.7 and store.fact(fid).unit == "m"


def test_unit_field_still_wins_and_conflicting_units_are_refused():
    store = store_with([("Speaker 1", "Seventy. And the hedge is two metres high, seventy centimetres wide.")],
                       {"Speaker 1": "consultant"})
    fid = ok(store, said("hp_outdoor.distance_to_neighbour_m", "seventy", "measured", 0, "Seventy.", unit="cm"))
    assert store.fact(fid).value == 0.7
    res = store.record_fact(said("roof.pitch_deg", "forty metres", "stated", 0, "Seventy."))
    assert not res.ok and "cannot be converted" in " ".join(res.reasons)


def test_bare_letter_is_not_a_unit_inside_words():
    from copilot.fusion.normalize import unit_in_text

    assert unit_in_text("I'm sure it's seventy") is None
    assert unit_in_text("7.4 m") == "m" and unit_in_text("7.4m") == "m"
    assert unit_in_text("four hundred watt") == "w" and unit_in_text("ten kilowatt hours") == "kwh"
    assert unit_in_text("two metres and seventy centimetres") is None  # several units: do not guess


def test_the_noun_meter_is_not_a_unit():
    """Blocker 2 of the fast check on PR #24: "meter" as a noun was read as metres (60 -> 6000 cm)."""
    from copilot.fusion.normalize import unit_in_text

    assert unit_in_text("the meter is in the cellar") is None
    assert unit_in_text("one metre ninety") == "m" and unit_in_text("one and a half metres") == "m"
    # the device after a count, as said in our transcripts; distances there are spelled "metres"
    for text in ("One meter for the whole house.", "You've got two meters in here.", "There are three meter slots.",
                 "ten meter cabinets", "oh meter reading 48213"):
        assert unit_in_text(text) is None, text
    assert unit_in_text("About two metres wide.") == "m" and unit_in_text("7.4 meter") == "m"
    assert unit_in_text("7 meters") == "m" and unit_in_text("seventy centimetres") == "cm"
    store = store_with([("Speaker 1", "The meter cupboard door is sixty wide."), ("Speaker 1", "Meter reading 48213.")],
                       {"Speaker 1": "consultant"})
    fid = ok(store, said("hp_indoor.passage_width_cm", "meter cupboard door sixty", "measured", 0,
                         "The meter cupboard door is sixty wide."))
    assert store.fact(fid).value == 60
    fid = ok(store, said("meter.reading_1_8_0", "meter reading 48213", "stated", 1, "Meter reading 48213."))
    assert store.fact(fid).value == 48213


# ------------------------------------------------------------------------------------------- number round-trip


def test_round_trip_rescales_only_by_a_real_unit_conversion():
    store = store_with([("Speaker 1", "The pitch is about forty degrees."), ("Speaker 1", "Seventy to the fence.")],
                       {"Speaker 1": "consultant"})
    res = store.record_fact(said("roof.pitch_deg", 4, "stated", 0, "The pitch is about forty degrees."))
    assert res.status == "rejected" and "cannot be derived" in " ".join(res.reasons)
    ok(store, said("roof.pitch_deg", 40, "stated", 0, "The pitch is about forty degrees."))
    ok(store, said("hp_outdoor.distance_to_neighbour_m", 0.7, "measured", 1, "Seventy to the fence."))  # cm -> m


# ------------------------------------------------------------------------------------------- entity merging


def test_merging_entities_moves_facts_recorded_under_the_alias():
    store = store_with([("Speaker 1", "x")])
    ok(store, seen("meter.number", "1ESY1161", file="meter.jpeg", entity="meter:attic"))
    ok(store, {**seen("meter.number", "1ESY1161", file="meter.jpeg", entity="meter:attic"),
               "evidence": [{"type": "ocr", "file": "meter.jpeg"}]})
    assert store.claim("meter:attic", "meter.number").status == "resolved"
    store.add_entity("meter:main", aliases=["meter:attic"])
    claim = store.claim("meter:main", "meter.number")
    assert claim.status == "resolved" and claim.value == "1ESY1161"
    assert {c.entity for c in store.claims(topic="meter.number")} == {"meter:main"}
    assert "meter:attic" not in store.entities
    # new facts that name the alias land on the merged entity
    fid = ok(store, seen("meter.reading_1_8_0", 48312.7, file="meter.jpeg", entity="meter:attic"))
    assert store.fact(fid).entity == "meter:main"


def test_merging_refuses_other_types_and_other_scopes():
    import pytest

    store = store_with([])
    store.add_entity("heating_system:rented_house", scope="other_property")
    with pytest.raises(ValueError, match="different entity types"):
        store.add_entity("meter:main", aliases=["roof:main"])
    with pytest.raises(ValueError, match="other_property"):
        store.add_entity("heating_system:main", aliases=["heating_system:rented_house"])


# ------------------------------------------------------------------------------------------- multi-valued replacements


def test_multi_valued_replacement_needs_supersedes():
    lines = [("Speaker 2", "We have a storage tank for hot water."), ("Speaker 2", "No, sorry, it is an instantaneous heater.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    first = ok(store, said("hot_water.system", ["storage_tank"], "stated", 0, "We have a storage tank for hot water."))
    ok(store, said("hot_water.system", ["instantaneous_heater"], "stated", 1, "it is an instantaneous heater",
                   supersedes=first))
    assert store.claim("hot_water:main", "hot_water.system").value == ["instantaneous_heater"]


# ------------------------------------------------------------------------------------------- fast check majors 3-5


def test_lone_hedge_does_not_fill_a_multi_valued_topic():
    """Major 3: a lone hedge filled roof.obstacle at 0.45 through the union, although single topics need a human."""
    lines = [("Speaker 2", "There is a chimney, I think."), ("Speaker 3", "A chimney, I believe."),
             ("Speaker 2", "And a dormer, I think.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    ok(store, said("roof.obstacle", ["chimney"], "hedged", 0, "There is a chimney, I think."))
    claim = store.claim("roof:main", "roof.obstacle")
    assert claim.status == "needs_human" and claim.value == [] and claim.candidates == ["chimney"]
    assert any(q.reason == "low_quality" and q.topic == "roof.obstacle" for q in store.open_questions())
    store.set_speaker("Speaker 3", "other_present")  # a second, independent hedge fills it, as on single topics
    ok(store, said("roof.obstacle", ["chimney"], "hedged", 1, "A chimney, I believe."))
    assert store.claim("roof:main", "roof.obstacle").status == "resolved"
    # a confident value fills; a lone hedged extra value stays a candidate and is asked about
    ok(store, seen("roof.obstacle", ["chimney"]))
    ok(store, said("roof.obstacle", ["dormer"], "hedged", 2, "And a dormer, I think."))
    claim = store.claim("roof:main", "roof.obstacle")
    assert claim.status == "resolved" and claim.value == ["chimney"] and claim.candidates == ["dormer"]


def test_a_fact_recorded_again_after_a_merge_is_a_duplicate():
    """Major 4: after add_entity(..., aliases=...) the same fact got a second id and its confidence counted twice."""
    store = store_with([])
    fact = {**seen("meter_cabinet.condition_sign", ["screw_fuses"], file="meter.jpeg"), "confidence": 0.45}
    first = ok(store, {**fact, "entity": "meter_cabinet:attic"})
    store.add_entity("meter_cabinet:main", aliases=["meter_cabinet:attic"])
    res = store.record_fact({**fact, "entity": "meter_cabinet:main"})  # e.g. the extractor runs again
    assert res.ok and res.duplicate and res.fact_id == first
    assert len([f for f in store.facts.values() if f.topic == "meter_cabinet.condition_sign"]) == 1
    assert store.claim("meter_cabinet:main", "meter_cabinet.condition_sign").status == "needs_human"  # still 0.45


def test_a_fact_recorded_again_after_a_merge_and_a_reload_is_a_duplicate(tmp_path):
    store = store_with([])
    fact = seen("meter_cabinet.condition_sign", ["screw_fuses"], file="meter.jpeg")
    first = ok(store, {**fact, "entity": "meter_cabinet:attic"})
    store.add_entity("meter_cabinet:main", aliases=["meter_cabinet:attic"])
    loaded = FactStore.load(store.save(tmp_path), context=store.context)
    res = loaded.record_fact({**fact, "entity": "meter_cabinet:main"})
    assert res.duplicate and res.fact_id == first


def test_negations_and_negating_prefixes_disagree():
    """Major 5: "cannot be in the garage" and "uninsulated" used to agree with their positive form."""
    from copilot.fusion.compare import agree
    from copilot.fusion.models import Fact
    from copilot.fusion.topics import default_catalog

    topic = default_catalog().get("meter.location")

    def f(value: str) -> Fact:
        return Fact(id="f_" + value, entity="meter:main", topic=topic.key, value=value, kind="stated", confidence=0.8,
                    extracted_by=EX, evidence=[{"type": "transcript", "segments": [0], "quote": value}])

    for a, b in [("in the garage", "cannot be in the garage"), ("in the garage", "it can't be in the garage"),
                 ("insulated", "uninsulated"), ("in the garage", "neither in the garage nor outside"),
                 ("im keller", "nicht im keller")]:
        assert not agree(topic, f(a), f(b)), (a, b)
    for a, b in [("Vaillant", "Vaillant ecoTEC plus"), ("not insulated", "not insulated at the top"),
                 ("in the garage", "in the garage, left wall")]:
        assert agree(topic, f(a), f(b)), (a, b)


# ------------------------------------------------------------------------------------------- second fast check (PR #24)


def test_rejecting_the_middle_step_of_a_chain_keeps_the_first_value_taken_back():
    """Second fast check, blocker 1: rejecting B in A <- B <- C revived A, which the speaker had taken back."""
    store = store_with([("Speaker 2", "Hot water comes from the combi boiler."),
                        ("Speaker 2", "No, sorry, a small heater under the sink."),
                        ("Speaker 2", "Actually it is a storage tank in the cellar.")], {"Speaker 2": "homeowner"})
    first = ok(store, said("hot_water.system", "combi_boiler", "stated", 0, "the combi boiler"))
    second = ok(store, said("hot_water.system", "instantaneous_heater", "stated", 1, "a small heater under the sink",
                            supersedes=first))
    third = ok(store, said("hot_water.system", "storage_tank", "stated", 2, "a storage tank in the cellar",
                           supersedes=second))
    store.reject_fact(second, "reviewer: misheard")
    for _ in range(2):  # right after the rejection and after a full re-verification
        assert [store.fact(f).status for f in (first, second, third)] == ["superseded", "rejected", "active"]
        assert store.claim("hot_water:main", "hot_water.system").value == ["storage_tank"]
        store.reverify()


def test_a_unit_word_without_a_number_in_front_is_refused_not_guessed():
    """Second fast check, blocker 2: these lost their unit and were read as cm (2, 2, 20)."""
    for value in ("two meters", "Two. Metres.", "a metre twenty"):
        store = store_with([("Speaker 1", value)], {"Speaker 1": "consultant"})
        res = store.record_fact(said("hp_indoor.passage_width_cm", value, "measured", 0, value))
        assert not res.ok and "unit" in " ".join(res.reasons), value
    store = store_with([("Speaker 1", "Two metres."), ("Speaker 1", "The meter cupboard door is sixty wide.")],
                       {"Speaker 1": "consultant"})
    assert store.fact(ok(store, said("hp_indoor.passage_width_cm", "two metres", "measured", 0, "Two metres."))).value == 200
    fid = ok(store, said("hp_indoor.passage_width_cm", "meter cupboard door sixty", "measured", 1,
                         "The meter cupboard door is sixty wide."))
    assert store.fact(fid).value == 60  # the noun alone is still not a unit


def test_megawatt_and_watt_hours_are_converted():
    """Minor 9: "4.8 MWh" and "5000 Wh" were stored as 4.8 and 5000 kWh."""
    store = store_with([("Speaker 2", "About 4.8 MWh a year."), ("Speaker 2", "Only 5000 Wh last month.")],
                       {"Speaker 2": "homeowner"})
    a = ok(store, said("meter.reading_1_8_0", "4.8 MWh", "stated", 0, "About 4.8 MWh a year."))
    b = ok(store, said("meter.reading_1_8_0", "5000 Wh", "stated", 1, "Only 5000 Wh last month."))
    assert (store.fact(a).value, store.fact(b).value) == (4800, 5)


def test_one_speakers_hedge_citing_a_photo_too_is_not_a_second_source():
    """Minor 6: the same speaker's hedge, once with a photo cited, counted as two sources (0.698)."""
    lines = [("Speaker 2", "There is a chimney, I think."), ("Speaker 2", "On that photo, a chimney I think.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    ok(store, said("roof.obstacle", ["chimney"], "hedged", 0, "There is a chimney, I think."))
    ok(store, {**said("roof.obstacle", ["chimney"], "hedged", 1, "On that photo, a chimney I think."),
               "evidence": [{"type": "transcript", "segments": [1], "quote": "On that photo, a chimney I think."},
                            {"type": "photo", "file": "tile.jpeg"}]})
    assert store.claim("roof:main", "roof.obstacle").status == "needs_human"


def test_an_alias_already_merged_elsewhere_is_refused():
    """Minor 7: merging an alias of meter:main into meter:second merged the two whole entities."""
    import pytest

    store = store_with([])
    store.add_entity("meter:main", aliases=["meter:attic"])
    with pytest.raises(ValueError, match="already merged into 'meter:main'"):
        store.add_entity("meter:second", aliases=["meter:attic"])
    assert "meter:main" in store.entities and store.canonical_entity("meter:attic") == "meter:main"


def test_answered_questions_follow_a_merge():
    """Minor 8: an answered question kept the alias as its entity after a merge."""
    store = store_with([])
    qid = store.ask("meter:attic", "meter.number", "missing", "consultant", "Which meter number?", asked_by="cross_check").id
    store.questions[qid] = store.questions[qid].model_copy(update={"status": "answered"})
    store.add_entity("meter:main", aliases=["meter:attic"])
    moved = [q for q in store.questions.values() if q.topic == "meter.number"]
    assert qid not in store.questions and len(moved) == 1  # re-keyed to the merged entity's id (major 4)
    assert moved[0].entity == "meter:main" and moved[0].status == "answered"


def test_consultant_noting_a_different_wish_is_asked_about():
    """Minor 10: the customer's 8 won over the consultant's note of 10 without any question."""
    store = store_with([("Speaker 2", "Eight kilowatt peak would be nice."), ("Speaker 1", "So ten kilowatt peak then.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    ok(store, said("customer.pv_size_wish", 8, "wish", 0, "Eight kilowatt peak"))
    ok(store, said("customer.pv_size_wish", 10, "wish", 1, "ten kilowatt peak"))
    claim = store.claim("customer:main", "customer.pv_size_wish")
    assert claim.status == "resolved" and claim.value == 8
    assert any(q.reason == "conflict" and q.target == "consultant" and q.topic == "customer.pv_size_wish"
               for q in store.open_questions())


def test_a_stray_unit_at_the_topics_own_scale_is_kept():
    """Fast check follow-up: refusing every stray unit word also lost values nothing could misread, like
    "Sixty-six hundred. Kilowatt hours." (transcript 2) on a kWh topic. A stray unit at another scale is still refused."""
    lines = [("Speaker 1", "Sixty-six hundred. Kilowatt hours."), ("Speaker 1", "Fourteen metres."),
             ("Speaker 1", "Two. Metres.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    fid = ok(store, said("meter.reading_1_8_0", "Sixty-six hundred. Kilowatt hours.", "stated", 0, lines[0][1]))
    assert store.fact(fid).value == 6600
    fid = ok(store, said("hp_outdoor.distance_to_neighbour_m", "fourteen metres", "measured", 1, lines[1][1]))
    assert store.fact(fid).value == 14
    res = store.record_fact(said("hp_indoor.passage_height_cm", "Two. Metres.", "measured", 2, lines[2][1]))
    assert not res.ok and "unclear" in " ".join(res.reasons)


def test_meters_after_a_number_word_and_a_unit_before_a_pause_are_refused_at_the_topics_scale():
    """Third fast check, major 3: on an m topic "You've got two meters in here." (transcript 2, the electricity
    meters) was stored as 2 m and "One meter for the whole house." as 1 m. "Metre. Ninety." (a pause written as a
    full stop) was stored as 90 m."""
    lines = [("Speaker 1", "You've got two meters in here."), ("Speaker 1", "One meter for the whole house."),
             ("Speaker 1", "Metre. Ninety."), ("Speaker 1", "Fourteen meters.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    for seg, value in enumerate(["two meters", "One meter", "Metre. Ninety.", "fourteen meters"]):
        res = store.record_fact(said("hp_outdoor.distance_to_neighbour_m", value, "measured", seg, lines[seg][1]))
        assert not res.ok and "unclear" in " ".join(res.reasons), value


def test_a_unit_followed_by_another_number_is_one_value_and_is_refused():
    """Fast check on PR #29 (blocker 1): the same-scale exception let "a metre twenty" on an m topic through as 20 m
    (the neighbour-distance flag was lost); also "metre ninety", "a kilowatt twenty"."""
    lines = [("Speaker 1", "To the neighbour's wall it's a metre twenty, no more."), ("Speaker 1", "Metre ninety."),
             ("Speaker 1", "A kilowatt twenty.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    for seg, (topic, value) in enumerate([("hp_outdoor.distance_to_neighbour_m", "a metre twenty"),
                                          ("hp_outdoor.distance_to_neighbour_m", "metre ninety"),
                                          ("heating.power_kw", "a kilowatt twenty")]):
        res = store.record_fact(said(topic, value, "measured", seg, lines[seg][1]))
        assert not res.ok and "unclear" in " ".join(res.reasons), value
    # known gap, as before: the round-trip cannot derive 1.2 from "a metre twenty" either, so the item stays open


def test_round_trip_rescales_only_by_the_units_the_quote_names():
    """Fast check on PR #29 (blocker 2): with MWh and Wh conversions every kWh quote also verified a value 1000x off
    ("Ten kilowatt hours." as 10000). A quote that names its unit allows only that unit's factor."""
    lines = [("Speaker 2", "Sixty-six hundred. Kilowatt hours."), ("Speaker 2", "Ten kilowatt hours."),
             ("Speaker 1", "Seven metres."), ("Speaker 1", "Seventy centimetres."), ("Speaker 1", "4.8 MWh")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    for topic, value, kind, seg in [("meter.reading_1_8_0", 6600000, "stated", 0), ("meter.reading_1_8_0", 6.6, "stated", 0),
                                    ("customer.battery_wish", 10000, "wish", 1),
                                    ("hp_outdoor.distance_to_neighbour_m", 700, "measured", 2)]:
        res = store.record_fact(said(topic, value, kind, seg, lines[seg][1]))
        assert not res.ok and "cannot be derived" in " ".join(res.reasons), (topic, value)
    assert store.fact(ok(store, said("meter.reading_1_8_0", 6600, "stated", 0, lines[0][1]))).value == 6600
    assert store.fact(ok(store, said("hp_outdoor.distance_to_neighbour_m", 0.7, "measured", 3, lines[3][1]))).value == 0.7
    assert store.fact(ok(store, said("meter.reading_1_8_0", 4800, "stated", 4, lines[4][1]))).value == 4800
    # a quote without a unit word keeps every conversion: the extractor may have declared the unit in `unit`
    store2 = store_with([("Speaker 1", "Seventy.")], {"Speaker 1": "consultant"})
    fid = ok(store2, said("hp_outdoor.distance_to_neighbour_m", "seventy", "measured", 0, "Seventy.", unit="cm"))
    assert store2.fact(fid).value == 0.7


def test_unit_then_number_is_refused_whatever_the_unit_field_or_spelling():
    """Fast check on PR #29 (blockers still on main at 18b0781): "a metre twenty" with `unit: m` was stored as 20 m,
    "a metre ninety" with `unit: m` as 9000 cm, and the spelling "a meter twenty" as 20 m. Sending "twenty" with
    `unit: m` for that quote must not verify either; other numbers in the same quote still do."""
    quote = "To the neighbour's wall it's a metre twenty."
    lines = [("Speaker 1", quote), ("Speaker 1", "A meter and twenty."), ("Speaker 1", "Meter. Ninety."),
             ("Speaker 1", "Fourteen metres to the wall, a metre twenty to the fence."),
             ("Speaker 1", "Thirty-five kilowatt, 1997.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    for topic, value, seg, unit in [("hp_outdoor.distance_to_neighbour_m", "a metre twenty", 0, "m"),
                                    ("hp_indoor.passage_height_cm", "a metre twenty", 0, "m"),
                                    ("heating.power_kw", "a kilowatt twenty", 0, "kw"),
                                    ("hp_outdoor.distance_to_neighbour_m", "a meter and twenty", 1, None),
                                    ("hp_indoor.passage_height_cm", "Meter. Ninety.", 2, None)]:
        kw = {"unit": unit} if unit else {}
        res = store.record_fact(said(topic, value, "measured", seg, lines[seg][1], **kw))
        assert not res.ok, (topic, value, unit)
    res = store.record_fact(said("hp_outdoor.distance_to_neighbour_m", "twenty", "measured", 0, quote, unit="m"))
    assert not res.ok and "cannot be derived" in " ".join(res.reasons)
    fid = ok(store, said("hp_outdoor.distance_to_neighbour_m", 14, "measured", 3, lines[3][1]))
    assert store.fact(fid).value == 14
    fid = ok(store, said("heating.power_kw", "thirty-five kilowatt", "measured", 4, lines[4][1]))  # unit tied to 35
    assert store.fact(fid).value == 35


def test_one_metre_twenty_is_one_value_but_a_meter_reading_keeps_its_number():
    """Fast check on PR #33: "One metre twenty" with `unit: m` and "1 m 20" still stored 20 (the unit is tied to "one",
    so the first guard missed it), while the guard wrongly refused meter readings and years after "meter"/"metres"."""
    lines = [("Speaker 1", "One metre twenty."), ("Speaker 1", "1 m 20"), ("Speaker 1", "Meter 48213"),
             ("Speaker 1", "The meter: 48213."), ("Speaker 2", "In metres? 2019 we built the house."),
             ("Speaker 1", "Boiler kW 24, 2005."), ("Speaker 1", "Meters, two fifty ceiling.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    for value, seg, kw in [(20, 0, {"unit": "m"}), (20, 0, {}), (1, 0, {}), ("one metre twenty", 0, {}),
                           (20, 1, {}), ("1 m 20", 1, {})]:
        res = store.record_fact(said("hp_outdoor.distance_to_neighbour_m", value, "measured", seg, lines[seg][1], **kw))
        assert not res.ok, (value, seg, kw)
    res = store.record_fact(said("hp_indoor.passage_height_cm", 100, "measured", 0, lines[0][1]))
    assert not res.ok
    assert store.fact(ok(store, said("meter.reading_1_8_0", 48213, "stated", 2, lines[2][1]))).value == 48213
    assert store.fact(ok(store, said("meter.reading_1_8_0", "48213", "stated", 3, lines[3][1]))).value == 48213
    assert store.fact(ok(store, said("property.build_year", 2019, "stated", 4, lines[4][1]))).value == 2019
    assert store.fact(ok(store, said("heating.power_kw", 24, "measured", 5, lines[5][1]))).value == 24  # a label
    assert store.fact(ok(store, said("hp_indoor.ceiling_height_cm", 250, "measured", 6, lines[6][1]))).value == 250


def test_a_question_asked_again_after_a_merge_is_the_same_question():
    """Third fast check, major 4: after a merge a question kept the id built from the alias, so asking it on the merged
    entity opened a duplicate. An inspector question escalated as unanswerable was asked again (another paid call),
    and the consultant got two identical follow-ups."""
    store = store_with([])
    q = store.ask("meter:attic", "meter.number", "missing", "inspector", "Read the meter number.", asked_by="cross_check")
    follow = store.mark_unanswerable(q.id, "cover closed")
    store.add_entity("meter:main", aliases=["meter:attic"])
    again = store.ask("meter:main", "meter.number", "missing", "inspector", "Read the meter number.",
                      asked_by="cross_check")
    assert again.status == "unanswerable" and again.entity == "meter:main"
    consultant = [x for x in store.questions.values() if x.target == "consultant" and x.topic == "meter.number"]
    assert len(consultant) == 1 and consultant[0].entity == "meter:main"
    assert consultant[0].asked_by == f"escalated:{again.id}" and follow.id != consultant[0].id
    store.mark_unanswerable(again.id, "cover closed")  # escalating again finds the moved follow-up
    assert len([x for x in store.questions.values() if x.target == "consultant"]) == 1


def test_two_copies_of_a_question_joined_by_a_merge_keep_the_one_further_along():
    """Major 4: when both entities already had the question, the merge keeps one, at its furthest status and rounds."""
    store = store_with([])
    a = store.ask("meter:attic", "meter.number", "missing", "inspector", "Read it.", asked_by="cross_check")
    b = store.ask("meter:main", "meter.number", "missing", "inspector", "Read it.", asked_by="cross_check")
    store.mark_unanswerable(a.id, "cover closed")
    store.questions[b.id].rounds = 1
    store.add_entity("meter:main", aliases=["meter:attic"])
    same = [x for x in store.questions.values() if x.target == "inspector"]
    assert len(same) == 1 and same[0].id == b.id and same[0].status == "unanswerable" and same[0].rounds == 1


def test_a_comma_number_in_mwh_reads_as_a_decimal():
    """Third fast check, minor 5: "48,213 MWh" was read as 48,213 MWh = 48,213,000 kWh; 48.213 MWh (48,213 kWh) is the
    reading a house can have. The other reading stays a candidate."""
    store = store_with([("Speaker 2", "The display says 48,213 MWh."), ("Speaker 2", "Or 48.213 MWh, same thing.")],
                       {"Speaker 2": "homeowner"})
    for seg, value in enumerate(["48,213 MWh", "48.213 MWh"]):
        fact = store.fact(ok(store, said("meter.reading_1_8_0", value, "stated", seg,
                                         store.context.segment(seg).text)))
        assert fact.value == 48213 and 48213000 in (fact.candidates or []), value
    fact = store.fact(ok(store, said("meter.reading_1_8_0", "48,213 kWh", "stated", 0, "48,213")))
    assert fact.value == 48213  # kWh unchanged: the thousands separator stays the first reading


def test_fillers_brackets_and_point_between_a_unit_and_its_second_number_are_refused():
    """PR #33 open items: "a metre, uh, twenty", "a metre (twenty)", "metre/twenty" were stored as 20 m and "a metre point
    two" as 2 m, also with `unit: m`. They are one value (1.20 m, 1.2 m) and are refused like "a metre twenty"."""
    m = "hp_outdoor.distance_to_neighbour_m"
    for value, unit in [("a metre, uh, twenty", None), ("a metre (twenty)", None), ("metre/twenty", None),
                        ("a metre point two", None), ("a metre point two", "m"), ("a metre, um, twenty", "m"),
                        ("one metre point two", None)]:
        store = store_with([("Speaker 1", value + ".")], {"Speaker 1": "consultant"})
        res = store.record_fact(said(m, value, "measured", 0, value + ".", **({"unit": unit} if unit else {})))
        assert not res.ok and "one value" in " ".join(res.reasons), (value, unit)
    store = store_with([("Speaker 1", "One point two metres."), ("Speaker 1", "Three metres, er, from here.")],
                       {"Speaker 1": "consultant"})
    assert store.fact(ok(store, said(m, "one point two metres", "measured", 0, "One point two metres."))).value == 1.2
    assert store.fact(ok(store, said(m, "three metres", "measured", 1, "Three metres, er, from here."))).value == 3


def test_the_noun_meter_does_not_hide_the_declared_unit():
    """#29 check, major 3: "Seventy from the meter box" with `unit: cm` was refused, because the noun "meter" counted as
    a unit the quote names, which dropped the cm conversion. "seven meters" still names metres."""
    store = store_with([("Speaker 1", "Seventy from the meter box."), ("Speaker 1", "Seven meters wide.")],
                       {"Speaker 1": "consultant"})
    fid = ok(store, said("hp_outdoor.distance_to_neighbour_m", "Seventy", "measured", 0, "Seventy from the meter box.",
                         unit="cm"))
    assert store.fact(fid).value == 0.7
    res = store.record_fact(said("hp_indoor.passage_width_cm", 0.7, "measured", 1, "Seven meters wide."))
    assert not res.ok and "cannot be derived" in " ".join(res.reasons)


def test_a_kwp_wish_in_watts_and_a_unit_label_before_digits_are_read():
    """#29 check, minors 4 and 5: "Eight thousand watts" for a kWp wish and "kWh 48213" / "kWh 48312.7" (a label in
    front of the reading) were refused. A label at another scale ("MWh 48.2" on a kWh topic) is still refused."""
    store = store_with([("Speaker 2", "Eight thousand watts would be nice."), ("Speaker 2", "kWh 48213."),
                        ("Speaker 2", "kWh 48312.7"), ("Speaker 2", "MWh 48.2")], {"Speaker 2": "homeowner"})
    fid = ok(store, said("customer.pv_size_wish", "Eight thousand watts", "wish", 0, "Eight thousand watts would be nice."))
    assert store.fact(fid).value == 8
    assert store.fact(ok(store, said("meter.reading_1_8_0", "kWh 48213", "stated", 1, "kWh 48213."))).value == 48213
    assert store.fact(ok(store, said("meter.reading_1_8_0", "kWh 48312.7", "stated", 2, "kWh 48312.7"))).value == 48312.7
    res = store.record_fact(said("meter.reading_1_8_0", "MWh 48.2", "stated", 3, "MWh 48.2"))
    assert not res.ok and "unclear" in " ".join(res.reasons)


def test_a_number_said_with_its_own_unit_verifies_only_through_that_unit():
    """Found while fixing #33's items: the round-trip always allowed factor 1, so 8000 for a kWp wish passed against
    "Eight thousand watts" and 70 on an m topic against "seventy centimetres". A number said with its own unit is now
    rescaled only by that unit; a unit in another clause ("Sixty-six hundred. Kilowatt hours.") still applies."""
    lines = [("Speaker 2", "Eight thousand watts would be nice."), ("Speaker 1", "Seventy centimetres to the wall."),
             ("Speaker 2", "Sixty-six hundred. Kilowatt hours."), ("Speaker 1", "A hundred and sixty litres.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    for topic, value, kind, seg in [("customer.pv_size_wish", 8000, "wish", 0),
                                    ("hp_outdoor.distance_to_neighbour_m", 70, "measured", 1),
                                    ("hp_indoor.passage_width_cm", 160, "measured", 3)]:
        res = store.record_fact(said(topic, value, kind, seg, lines[seg][1]))
        assert not res.ok and "cannot be derived" in " ".join(res.reasons), (topic, value)
    assert store.fact(ok(store, said("customer.pv_size_wish", 8, "wish", 0, lines[0][1]))).value == 8
    assert store.fact(ok(store, said("hp_outdoor.distance_to_neighbour_m", 0.7, "measured", 1, lines[1][1]))).value == 0.7
    assert store.fact(ok(store, said("meter.reading_1_8_0", 6600, "stated", 2, lines[2][1]))).value == 6600


def test_a_unit_binds_only_to_its_own_number():
    """Check on PR #39: a clause with a unit word rescaled every number in it by that unit, so the number said without
    a unit lost its reading (3 m next to "9 kW" was refused). Each unit now binds to the number right before it."""
    cases = [("hp_outdoor.distance_to_neighbour_m", 3, "measured", "About three from the neighbour and the unit is 9 kW"),
             ("hp_indoor.passage_width_cm", 80, "measured", "The door is eighty wide and the hall is two metres long"),
             ("meter.reading_1_8_0", 4500, "stated", "Consumption is about 4500 and the heat pump has 9 kilowatts"),
             ("roof.pitch_deg", 35, "stated", "The roof is about 35 and 10 metres long"),
             ("customer.pv_size_wish", 10, "wish", "about 10 on a roof of 12 metres"),
             ("customer.battery_wish", 10, "wish", "ten for the battery and 8 kWp on the roof"),
             ("heating.power_kw", 24, "stated", "It is 24 and the tank holds 300 litres"),
             ("hot_water.tank_volume_l", 300, "stated", "the tank is 300 and about 1.8 metres tall")]
    store = store_with([("Speaker 2", q) for *_, q in cases], {"Speaker 2": "homeowner"})
    for seg, (topic, value, kind, quote) in enumerate(cases):
        res = store.record_fact(said(topic, value, kind, seg, quote))
        assert res.ok, (topic, value, res.reasons)
        assert store.fact(res.fact_id).value == value


def test_a_number_with_another_unit_or_a_unit_of_another_kind_is_no_reading():
    """Check on PR #39: the clause allowed every unit it named, so 70 m passed against "seventy centimetres so 0.7
    metres"; a unit alone in the next clause ("Seventy. Centimetres.") allowed factor 1; "0.3 cubic metres" passed as
    0.3 l and "about fifty percent" as a 50 deg pitch."""
    cases = [("hp_outdoor.distance_to_neighbour_m", 70, "seventy centimetres so 0.7 metres"),
             ("hp_outdoor.distance_to_neighbour_m", 70, "Seventy centimetres or 0.7 m to the wall"),
             ("hp_outdoor.distance_to_neighbour_m", 70, "Seventy. Centimetres."),
             ("hot_water.tank_volume_l", 0.3, "The tank is 0.3 cubic metres"),
             ("roof.pitch_deg", 50, "about fifty percent")]
    store = store_with([("Speaker 1", q) for *_, q in cases], {"Speaker 1": "consultant"})
    for seg, (topic, value, quote) in enumerate(cases):
        res = store.record_fact(said(topic, value, "measured", seg, quote))
        assert not res.ok and "cannot be derived" in " ".join(res.reasons), (topic, quote)
    assert store.fact(ok(store, said(cases[0][0], 0.7, "measured", 0, cases[0][2]))).value == 0.7
    assert store.fact(ok(store, said(cases[2][0], 0.7, "measured", 2, cases[2][2]))).value == 0.7


def test_binding_units_to_numbers_keeps_the_readings_that_were_right():
    """The cases the per-clause check already got right stay right with units bound per number."""
    lines = [("Speaker 2", "Sixty-six hundred. Kilowatt hours."), ("Speaker 2", "kWh 48213."),
             ("Speaker 2", "The display says 48,213 kWh."), ("Speaker 1", "Boiler kW 24, 2005."),
             ("Speaker 2", "A 24 kW boiler from 2005."), ("Speaker 2", "140 m², built 1995."),
             ("Speaker 1", "Half a metre."), ("Speaker 1", "One metre twenty."),
             ("Speaker 2", "Eight thousand watts would be nice."), ("Speaker 2", "About 6.6 megawatt hours."),
             ("Speaker 1", "Seventy from the meter box.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    for topic, value, kind, seg, kw in [("meter.reading_1_8_0", 6600, "stated", 0, {}),
                                        ("meter.reading_1_8_0", 48213, "stated", 1, {}),
                                        ("meter.reading_1_8_0", 48213, "stated", 2, {}),
                                        ("heating.power_kw", 24, "measured", 3, {}),
                                        ("heating.install_year", 2005, "measured", 3, {}),
                                        ("heating.install_year", 2005, "stated", 4, {}),
                                        ("heating.power_kw", 24, "stated", 4, {}),
                                        ("property.build_year", 1995, "stated", 5, {}),
                                        ("customer.pv_size_wish", 8, "wish", 8, {}),
                                        ("meter.reading_1_8_0", 6600, "stated", 9, {}),
                                        ("hp_outdoor.distance_to_neighbour_m", "Seventy", "measured", 10, {"unit": "cm"})]:
        res = store.record_fact(said(topic, value, kind, seg, lines[seg][1], **kw))
        assert res.ok, (topic, value, res.reasons)
    for topic, value, kind, seg in [("meter.reading_1_8_0", 6.6, "stated", 0), ("heating.install_year", 2024, "stated", 4),
                                    ("property.build_year", 2002, "stated", 5),
                                    ("hp_outdoor.distance_to_neighbour_m", 0.5, "measured", 6),
                                    ("hp_outdoor.distance_to_neighbour_m", 20, "measured", 7),
                                    ("hp_outdoor.distance_to_neighbour_m", 1, "measured", 7),
                                    ("customer.pv_size_wish", 8000, "wish", 8), ("meter.reading_1_8_0", 6.6, "stated", 9)]:
        res = store.record_fact(said(topic, value, kind, seg, lines[seg][1]))
        assert not res.ok, (topic, value, seg)


def test_a_unit_after_two_alternatives_belongs_to_both_and_a_half_thousand_is_one_number():
    """Found by the real-data sweep for the per-number units: "Fourteen or sixteen centimetres" (transcript 1) must not
    verify 14 m, and "Three and a half thousand litres" (transcript 2) was read as 3.5 and 1000."""
    lines = [("Speaker 2", "Fourteen or sixteen centimetres, something like that."),
             ("Speaker 2", "Three and a half thousand litres.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    res = store.record_fact(said("hp_outdoor.distance_to_neighbour_m", 14, "stated", 0, lines[0][1]))
    assert not res.ok and "cannot be derived" in " ".join(res.reasons)
    assert store.fact(ok(store, said("hp_indoor.passage_width_cm", 14, "stated", 0, lines[0][1]))).value == 14
    assert store.fact(ok(store, said("hot_water.tank_volume_l", 3500, "stated", 1, lines[1][1]))).value == 3500
    res = store.record_fact(said("hot_water.tank_volume_l", 3.5, "stated", 1, lines[1][1]))
    assert not res.ok
# ------------------------------------------------------------------------------------------- several measurement points

# transcript 3, the delivery path for the heat pump's indoor unit (Speaker 1 is the consultant)
T3_PATH = {61: ("Speaker 2", "Mind your head at the bottom. The beam."),
           63: ("Speaker 1", "One eighty-five. To the underside of the beam."),
           66: ("Speaker 2", "Through here. The door's about eighty, I'd say. At least."),
           68: ("Speaker 1", "Seventy-one. Seventy-one wide, and one ninety-eight high."),
           70: ("Speaker 1", ("That's fine. The storage tank is the critical part, the rest comes in pieces. "
                              "But seventy-one works. So the lowest point is the beam on the stairs."))}


def t3_store() -> FactStore:
    return store_with([T3_PATH.get(i, ("Speaker 2", "Mm-hmm.")) for i in range(71)],
                      {"Speaker 1": "consultant", "Speaker 2": "homeowner"})


def test_the_lowest_measurement_point_of_a_passage_wins():
    """Transcript 3: the beam on the stairs (185) and the door (198) are two points of one delivery path. The later
    198 used to replace 185 as a correction; on an `aggregate: min` topic the lowest point wins, without a conflict."""
    store = t3_store()
    beam = ok(store, said("hp_indoor.passage_height_cm", 185, "measured", 63, "One eighty-five. To the underside of the beam."))
    door = ok(store, said("hp_indoor.passage_height_cm", 198, "measured", 68, "one ninety-eight high"))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.passage_height_cm")
    assert claim.status == "resolved" and claim.value == 185 and claim.winner == beam
    assert claim.opposing == [door] and claim.superseded == []
    assert claim.rule == "number:min:measured" and "185 (also 198)" in (claim.explanation or "")
    assert not claim.cross_source_disagreement
    assert not [q for q in store.open_questions() if q.topic == "hp_indoor.passage_height_cm"]


def test_points_from_different_people_still_take_the_lowest_but_reach_the_planner():
    """Review of #41: the homeowner's 198 and the consultant's 185 may be the same beam measured twice. The lowest
    wins (the safe side), but the disagreement must reach the planner (crossSourceDisagreement), not vanish."""
    store = store_with([("Speaker 2", "I measured it, one ninety-eight."), ("Speaker 1", "One eighty-five to the beam.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    ok(store, said("hp_indoor.passage_height_cm", 198, "measured", 0, "I measured it, one ninety-eight."))
    beam = ok(store, said("hp_indoor.passage_height_cm", 185, "measured", 1, "One eighty-five to the beam."))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.passage_height_cm")
    assert claim.status == "resolved" and claim.value == 185 and claim.winner == beam
    assert claim.cross_source_disagreement


def test_the_narrowest_measured_width_beats_a_customers_hedge():
    store = t3_store()
    ok(store, said("hp_indoor.passage_width_cm", 80, "hedged", 66, "The door's about eighty, I'd say. At least."))
    door = ok(store, said("hp_indoor.passage_width_cm", 71, "measured", 68, "Seventy-one wide"))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.passage_width_cm")
    assert claim.status == "resolved" and claim.value == 71 and claim.winner == door


def test_a_smaller_value_from_a_weaker_source_does_not_win():
    store = store_with([("Speaker 2", "The door is sixty, I reckon."), ("Speaker 1", "Seventy-one wide.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    guess = ok(store, said("hp_indoor.passage_width_cm", 60, "estimated", 0, "The door is sixty, I reckon."))
    door = ok(store, said("hp_indoor.passage_width_cm", 71, "measured", 1, "Seventy-one wide."))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.passage_width_cm")
    assert claim.status == "resolved" and claim.value == 71 and claim.winner == door and claim.opposing == [guess]


def test_an_explicit_correction_still_replaces_a_measurement_point():
    store = store_with([("Speaker 1", "One eighty-five to the beam."), ("Speaker 1", "Sorry, one ninety, not eighty-five.")],
                       {"Speaker 1": "consultant"})
    first = ok(store, said("hp_indoor.passage_height_cm", 185, "measured", 0, "One eighty-five to the beam."))
    fix = ok(store, said("hp_indoor.passage_height_cm", 190, "measured", 1, "one ninety", supersedes=first))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.passage_height_cm")
    assert claim.status == "resolved" and claim.value == 190 and claim.winner == fix and claim.superseded == [first]


def test_a_topic_without_aggregate_keeps_the_latest_of_one_speaker():
    store = store_with([("Speaker 1", "Two twenty to the ceiling."), ("Speaker 1", "Two forty to the ceiling.")],
                       {"Speaker 1": "consultant"})
    first = ok(store, said("hp_indoor.ceiling_height_cm", 220, "measured", 0, "Two twenty to the ceiling."))
    ok(store, said("hp_indoor.ceiling_height_cm", 240, "measured", 1, "Two forty to the ceiling."))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.ceiling_height_cm")
    assert claim.value == 240 and claim.superseded == [first]


def test_aggregate_is_checked_when_the_catalog_loads():
    assert default_catalog().get("hp_indoor.passage_height_cm").aggregate == "min"
    assert default_catalog().get("hp_indoor.ceiling_height_cm").aggregate is None
    base = default_catalog().get("hp_indoor.passage_width_cm").model_dump(by_alias=True)
    with pytest.raises(ValueError, match="unknown aggregate"):
        Topic.model_validate({**base, "aggregate": "max"})
    with pytest.raises(ValueError, match="single-valued number topic"):
        Topic.model_validate({**base, "aggregate": "min", "cardinality": "multi"})


def test_a_range_or_pair_shares_the_unit_said_after_it():
    """Check on PR #44: with the unit bound only to the last number, the first number of a range fell back to factor 1:
    70 m against "70-80 cm", 10 cm against "10-12 metres", 3 cm against "3x4 m". A bare "and" still does not share
    ("The roof is about 35 and 10 metres long" is a 35 deg pitch), so "70 and 80 cm" stays a known gap."""
    m, cm = "hp_outdoor.distance_to_neighbour_m", "hp_indoor.passage_width_cm"
    cases = [(m, 70, "between seventy and eighty centimetres"), (m, 70, "70-80 cm"), (m, 70, "70 - 80 cm"),
             (m, 70, "70/80 cm"), (m, 70, "70\u201380 cm"), (m, 70, "seventy maybe eighty centimetres"),
             (m, 70, "seventy or maybe eighty centimetres"), (cm, 10, "10-12 metres"), (cm, 3, "3x4 m"),
             (cm, 3, "three by four metres")]
    store = store_with([("Speaker 1", q) for *_, q in cases], {"Speaker 1": "consultant"})
    for seg, (topic, value, quote) in enumerate(cases):
        res = store.record_fact(said(topic, value, "measured", seg, quote))
        assert not res.ok and "cannot be derived" in " ".join(res.reasons), quote
    assert store.fact(ok(store, said(m, 0.7, "measured", 1, cases[1][2]))).value == 0.7
    assert store.fact(ok(store, said(cm, 300, "measured", 8, cases[8][2]))).value == 300
    store2 = store_with([("Speaker 2", "The roof is about 35 and 10 metres long")], {"Speaker 2": "homeowner"})
    assert store2.fact(ok(store2, said("roof.pitch_deg", 35, "stated", 0, "The roof is about 35 and 10 metres long")))


def test_a_year_keeps_its_reading_next_to_a_stray_unit_word_but_not_with_its_own_unit():
    """Check on PR #44: "Installed 2019. Metres?" and "the 2019 meter" (the device) lost the year; "nineteen kilowatts"
    must still not verify 2019."""
    lines = [("Speaker 2", "Installed 2019. Metres?"), ("Speaker 2", "That is the 2019 meter."),
             ("Speaker 1", "Your house needs nineteen kilowatts.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    assert store.fact(ok(store, said("heating.install_year", 2019, "stated", 0, lines[0][1]))).value == 2019
    assert store.fact(ok(store, said("property.build_year", 2019, "stated", 1, lines[1][1]))).value == 2019
    res = store.record_fact(said("heating.install_year", 2019, "stated", 2, lines[2][1]))
    assert not res.ok and "cannot be derived" in " ".join(res.reasons)


def test_a_number_the_speaker_took_back_is_no_reading():
    """Self-corrections (docs/CHALLENGE.md), transcript 3: a pitch of 40 verified against "Thirty-five degrees. Not
    forty." and an install year of 2000 against "end of two thousand, sorry, ... end of 2005"."""
    from copilot.fusion.normalize import roundtrip_readings

    lines = [("Speaker 2", "Here. Thirty-five degrees. Not forty."),
             ("Speaker 2", "My heat pump was put in at the end of two thousand, sorry, my oil heating was put in at "
                           + "the end of 2005."),
             ("Speaker 1", "There is no insulation, 18 cm."), ("Speaker 2", "Two thousand five hundred. Okay.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    for topic, value, seg in [("roof.pitch_deg", 40, 0), ("heating.install_year", 2000, 1)]:
        res = store.record_fact(said(topic, value, "stated", seg, lines[seg][1]))
        assert not res.ok and "cannot be derived" in " ".join(res.reasons), (topic, value)
    for topic, value, seg in [("roof.pitch_deg", 35, 0), ("heating.install_year", 2005, 1),
                              ("hp_indoor.passage_width_cm", 18, 2), ("meter.reading_1_8_0", 2500, 3)]:
        assert store.fact(ok(store, said(topic, value, "stated", seg, lines[seg][1]))).value == value
    assert roundtrip_readings("63 A. No, 50 A.", None) == [({50.0}, {1.0})]
    assert roundtrip_readings("No, nothing.", None) == []


# ------------------------------------------------------------------------------------------- type-repeat entity names


def test_a_name_that_only_repeats_the_type_is_the_main_entity():
    """c-001: photos put 2 collectors on solar_thermal:main, the transcript model put "Three." on
    solar_thermal:solar_thermal; two entities for one system hid the photo-vs-talk dispute."""
    store = store_with([("Speaker 2", "Three. Flat collectors.")], {"Speaker 2": "homeowner"})
    ok(store, seen("solar_thermal.collector_count", 2, entity="solar_thermal:main"))
    fid = ok(store, said("solar_thermal.collector_count", 3, "stated", 0, "Three.", entity="solar_thermal:solar_thermal"))
    assert store.fact(fid).entity == "solar_thermal:main"
    assert {c.entity for c in store.claims(topic="solar_thermal.collector_count")} == {"solar_thermal:main"}
    assert "solar_thermal:solar_thermal" not in store.entities
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.status != "resolved" or claim.cross_source_disagreement  # the dispute is visible now


def test_type_repeat_covers_the_site_suffix_but_not_real_second_objects():
    from copilot.fusion.store import type_repeat_main

    assert type_repeat_main("hp_outdoor_site:hp_outdoor") == "hp_outdoor_site:main"
    assert type_repeat_main("hp_indoor_site:hp_indoor") == "hp_indoor_site:main"
    assert type_repeat_main("solar_thermal:solar_thermal") == "solar_thermal:main"
    for kept in ("meter:attic", "pv_existing:balcony_kit", "hp_indoor_site:beam", "visit:solar_thermal",
                 "hot_water:solar_tank", "roof:main", "property:main"):
        assert type_repeat_main(kept) == kept
