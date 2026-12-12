"""Cross-Check rules in the resolver (stage 6, docs/research/cross-check.md, decisions D2-D4).

Each test is one case from our visits, as plain fact lists (no model calls, no data files):
- A  a source disputes a claim only when its own strongest fact lost (c-001 distance: an agreeing photo estimate
     must not turn "measured beats a guess" into a photo-vs-talk conflict);
- D2 a winning measurement against losers that are only estimates or hedges is not a dispute (p-002);
- D3 a speaker who later hedges the opposite of their own statement leaves the claim to a human (a-001 #59/#60);
- B/D4 "not seen on a photo" does not dispute a stated system on topics with `absenceIsLocal` (c-003 balcony kit).
"""
from __future__ import annotations

import pytest

from copilot.flags import rules as flag_rules
from copilot.fusion import FactStore, Segment, VisitContext
from copilot.fusion.items import ItemTopicMap
from copilot.fusion.models import ItemTopicLink
from copilot.fusion.topics import Topic, default_catalog

EX = {"stage": "test"}
PHOTOS = {"roof1.jpeg", "roof2.jpeg", "garden.jpeg", "tile.jpeg"}


def store_with(lines: list[tuple[str, str]], speakers: dict[str, str]) -> FactStore:
    segs = [Segment(index=i, time=float(i * 10), speaker=spk, text=text) for i, (spk, text) in enumerate(lines)]
    store = FactStore(VisitContext(visit_id="xcheck", segments=segs, photos=set(PHOTOS)))
    for label, role in speakers.items():
        store.set_speaker(label, role)
    return store


def said(store: FactStore, topic, value, kind, seg, quote) -> str:
    res = store.record_fact({"topic": topic, "value": value, "kind": kind, "extractedBy": EX,
                             "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}]})
    assert res.ok and res.status == "active", res.reasons
    return res.fact_id


def seen(store: FactStore, topic, value, file, kind="observed", confidence=0.85) -> str:
    res = store.record_fact({"topic": topic, "value": value, "kind": kind, "extractedBy": EX,
                             "evidence": [{"type": "photo", "file": file}], "confidence": confidence})
    assert res.ok, res.reasons
    return res.fact_id


# ------------------------------------------------------------------------------------------- A: strongest per source


def test_agreeing_photo_does_not_turn_a_talk_correction_into_a_conflict():
    """c-001 #167-#169: the homeowner guesses six, the consultant measures 3.60, a photo estimate says about 3."""
    store = store_with([("Speaker 2", "Six metres at least, I'd say."),
                        ("Speaker 1", "Three sixty. To the neighbour's kitchen window.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    guess = said(store, "hp_outdoor.distance_to_neighbour_m", 6, "estimated", 0, "Six metres at least, I'd say.")
    said(store, "hp_outdoor.distance_to_neighbour_m", 3.6, "measured", 1, "Three sixty.")
    seen(store, "hp_outdoor.distance_to_neighbour_m", 3, "garden.jpeg", kind="estimated", confidence=0.45)
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.status == "resolved" and claim.value == 3.6
    assert not claim.cross_source_disagreement and guess in claim.opposing


def test_photo_against_a_homeowner_hedge_is_still_a_dispute():
    """p-001 / s-002: the tile close-up beats "They're beaver tails, I think." and the planner must see both."""
    store = store_with([("Speaker 2", "They're beaver tails, I think.")], {"Speaker 2": "homeowner"})
    seen(store, "roof.tile_type", "frankfurt_pan", "tile.jpeg")
    hedge = said(store, "roof.tile_type", "beaver_tail", "hedged", 0, "They're beaver tails, I think.")
    claim = store.claim("roof:main", "roof.tile_type")
    assert claim.value == "frankfurt_pan" and claim.cross_source_disagreement and hedge in claim.opposing


def test_photo_count_against_a_stated_count_is_a_dispute():
    """c-001 #183: two collectors on both roof photos, the homeowner says three."""
    store = store_with([("Speaker 2", "Three. Flat collectors.")], {"Speaker 2": "homeowner"})
    seen(store, "solar_thermal.collector_count", 2, "roof1.jpeg")
    seen(store, "solar_thermal.collector_count", 2, "roof2.jpeg")
    said(store, "solar_thermal.collector_count", 3, "stated", 0, "Three.")
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.value == 2 and claim.cross_source_disagreement


def test_talks_strongest_statement_losing_is_a_dispute_even_if_a_weaker_one_agrees():
    store = store_with([("Speaker 2", "Three collectors."), ("Speaker 3", "Two, I think.")],
                       {"Speaker 2": "homeowner", "Speaker 3": "other_present"})
    seen(store, "solar_thermal.collector_count", 2, "roof1.jpeg")
    said(store, "solar_thermal.collector_count", 3, "stated", 0, "Three collectors.")
    said(store, "solar_thermal.collector_count", 2, "hedged", 1, "Two, I think.")
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.value == 2 and claim.cross_source_disagreement


def test_one_speaker_agreeing_with_the_photo_does_not_hide_another_speaker():
    """Review of #71: photo 2 collectors, the consultant says 2, the homeowner says 3: the homeowner still disputes."""
    store = store_with([("Speaker 1", "Two collectors."), ("Speaker 2", "Three.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    seen(store, "solar_thermal.collector_count", 2, "roof1.jpeg")
    said(store, "solar_thermal.collector_count", 2, "stated", 0, "Two collectors.")
    three = said(store, "solar_thermal.collector_count", 3, "stated", 1, "Three.")
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.value == 2 and claim.cross_source_disagreement and three in claim.opposing


def test_two_speakers_alone_are_no_cross_source_dispute():
    """Consultant against homeowner with no photo: precedence decides, as before Cross-Check (talk vs talk)."""
    store = store_with([("Speaker 1", "Two collectors."), ("Speaker 2", "Three.")],
                       {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    said(store, "solar_thermal.collector_count", 2, "stated", 0, "Two collectors.")
    said(store, "solar_thermal.collector_count", 3, "stated", 1, "Three.")
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.value == 2 and not claim.cross_source_disagreement


def test_one_photo_agreeing_with_a_measurement_does_not_hide_another_photo():
    """Review of #71: measured 3.6, garden.jpeg sees 3.6, roof1.jpeg sees 8: roof1.jpeg still disputes."""
    store = store_with([("Speaker 1", "Three sixty.")], {"Speaker 1": "consultant"})
    said(store, "hp_outdoor.distance_to_neighbour_m", 3.6, "measured", 0, "Three sixty.")
    seen(store, "hp_outdoor.distance_to_neighbour_m", 3.6, "garden.jpeg", confidence=0.9)
    far = seen(store, "hp_outdoor.distance_to_neighbour_m", 8, "roof1.jpeg", confidence=0.6)
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.value == 3.6 and claim.cross_source_disagreement and far in claim.opposing


# ------------------------------------------------------------------------------------------- D2: measured vs guesses


def test_measurement_beating_only_a_photo_estimate_is_not_a_dispute():
    """p-002: the consultant measures 6.20 m, a photo estimate says about 3 m. The key wants 5-10 m filled, and the
    neighbour flag must not say "not confirmed"."""
    store = store_with([("Speaker 1", "Six twenty. To the neighbour's kitchen window.")], {"Speaker 1": "consultant"})
    said(store, "hp_outdoor.distance_to_neighbour_m", 6.2, "measured", 0, "Six twenty.")
    estimate = seen(store, "hp_outdoor.distance_to_neighbour_m", 3, "garden.jpeg", kind="estimated", confidence=0.45)
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.status == "resolved" and claim.value == 6.2
    assert claim.cross_source_disagreement is False and estimate in claim.opposing
    assert "measurement" in claim.explanation and "estimate" in claim.explanation
    link = ItemTopicLink(item_id="dist", topics=["hp_outdoor.distance_to_neighbour_m"], item_type="Radio")
    flags, _ = flag_rules.run(store, ItemTopicMap([link]))
    near = next(f for f in flags if f["id"] == "rule-outdoor_unit_close_to_neighbour")
    assert "not confirmed" not in near["text"]


def test_measurement_against_a_stated_value_from_another_source_is_still_a_dispute():
    ctx = VisitContext(visit_id="xcheck", segments=[Segment(0, 0.0, "I", "I measured 40 degrees.")])
    ctx.add_voice_note("memo.wav", {"segments": [{"text": "The roof is 30 degrees."}]})
    store = FactStore(ctx)
    store.set_speaker("I", "consultant")
    said(store, "roof.pitch_deg", 40, "measured", 0, "I measured 40 degrees.")
    res = store.record_fact({"topic": "roof.pitch_deg", "kind": "stated", "value": 30, "extractedBy": EX,
                             "evidence": [{"type": "voice_note", "file": "memo.wav", "segments": [0],
                                           "quote": "The roof is 30 degrees."}]})
    assert res.ok, res.reasons
    claim = store.claim("roof:main", "roof.pitch_deg")
    assert claim.value == 40 and claim.cross_source_disagreement


# ------------------------------------------------------------------------------------------- D3: hedge retraction


def test_a_hedge_of_the_opposite_value_takes_back_the_speakers_own_statement():
    """a-001 #59/#60: "No, we don't have panels." then "I think he took it down again? Or it's still up there."."""
    store = store_with([("Speaker 2", "No, we don't have panels."),
                        ("Speaker 2", "Oh, the balcony panel. I think it's still up there.")],
                       {"Speaker 2": "homeowner"})
    said(store, "pv_existing.present", False, "stated", 0, "No, we don't have panels.")
    said(store, "pv_existing.present", True, "hedged", 1, "I think it's still up there.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "needs_human" and "took back" in claim.explanation
    assert any(q.topic == "pv_existing.present" and q.target == "consultant" for q in store.open_questions())


def test_a_planner_edit_settles_a_taken_back_statement():
    """A user edit beats everything (Refine relies on it): the planner confirming "no panels" fills the item."""
    store = store_with([("Speaker 2", "No, we don't have panels."),
                        ("Speaker 2", "Oh, the balcony panel. I think it's still up there.")],
                       {"Speaker 2": "homeowner"})
    said(store, "pv_existing.present", False, "stated", 0, "No, we don't have panels.")
    said(store, "pv_existing.present", True, "hedged", 1, "I think it's still up there.")
    assert store.claim("pv_existing:main", "pv_existing.present").status == "needs_human"
    assert store.record_user_correction("pv_existing.present", False, author="planner").ok
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "resolved" and claim.value is False and not claim.cross_source_disagreement


def test_a_later_hedge_of_the_same_value_does_not_downgrade_a_statement():
    store = store_with([("Speaker 2", "No, we don't have panels."), ("Speaker 2", "Nothing on the roof, I think.")],
                       {"Speaker 2": "homeowner"})
    said(store, "pv_existing.present", False, "stated", 0, "No, we don't have panels.")
    said(store, "pv_existing.present", False, "hedged", 1, "Nothing on the roof, I think.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "resolved" and claim.value is False


def test_a_self_correction_still_supersedes():
    """c-003 #82-#84: "No, nothing." then, reminded of the balcony kit, "Right, yes, I forgot about that."."""
    store = store_with([("Speaker 3", "No, nothing."), ("Speaker 3", "Right, yes, I forgot about that.")],
                       {"Speaker 3": "homeowner"})
    no = said(store, "pv_existing.present", False, "stated", 0, "No, nothing.")
    said(store, "pv_existing.present", True, "stated", 1, "Right, yes, I forgot about that.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "resolved" and claim.value is True and no in claim.superseded


def test_a_photo_behind_the_statement_outweighs_the_speakers_later_hedge():
    """Review of #71: a photo sees 2, the homeowner says 2, then "Three, I think.": filled 2, the dispute shown."""
    store = store_with([("Speaker 2", "Two collectors."), ("Speaker 2", "Three, I think.")], {"Speaker 2": "homeowner"})
    seen(store, "solar_thermal.collector_count", 2, "roof1.jpeg")
    said(store, "solar_thermal.collector_count", 2, "stated", 0, "Two collectors.")
    hedge = said(store, "solar_thermal.collector_count", 3, "hedged", 1, "Three, I think.")
    claim = store.claim("solar_thermal:main", "solar_thermal.collector_count")
    assert claim.status == "resolved" and claim.value == 2
    assert claim.cross_source_disagreement and hedge in claim.opposing and "later hedged" in claim.explanation


def test_another_speakers_hedge_is_not_a_retraction():
    store = store_with([("Speaker 2", "No, we don't have panels."), ("Speaker 3", "Maybe the balcony one, I think.")],
                       {"Speaker 2": "homeowner", "Speaker 3": "other_present"})
    said(store, "pv_existing.present", False, "stated", 0, "No, we don't have panels.")
    said(store, "pv_existing.present", True, "hedged", 1, "Maybe the balcony one, I think.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "resolved" and claim.value is False


# ------------------------------------------------------------------------------------------- B/D4: absence is local


def test_roof_photos_not_showing_pv_do_not_dispute_a_stated_balcony_kit():
    """c-003 #83: the roof photos show no PV, the homeowner says there is a plug-in kit on the balcony."""
    store = store_with([("Speaker 2", "Jonas has that plug-in thing on his balcony.")], {"Speaker 2": "homeowner"})
    a = seen(store, "pv_existing.present", False, "roof1.jpeg", kind="absent_observed")
    b = seen(store, "pv_existing.present", False, "roof2.jpeg", kind="absent_observed")
    said(store, "pv_existing.present", True, "stated", 0, "Jonas has that plug-in thing on his balcony.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.status == "resolved" and claim.value is True and not claim.cross_source_disagreement
    assert {a, b} <= set(claim.opposing) and "roof1.jpeg" in claim.explanation


def test_a_stated_balcony_kit_with_only_roof_photos_is_still_flagged_as_undocumented():
    """Review of #71: the roof photo that did not see the kit documents nothing, so the "no photo shows it" flag
    still fires (it was the generic disagreement flag before rule B)."""
    store = store_with([("Speaker 2", "Jonas has that plug-in thing on his balcony.")], {"Speaker 2": "homeowner"})
    seen(store, "pv_existing.present", False, "roof1.jpeg", kind="absent_observed")
    said(store, "pv_existing.present", True, "stated", 0, "Jonas has that plug-in thing on his balcony.")
    link = ItemTopicLink(item_id="pv", topics=["pv_existing.present"], item_type="Radio")
    flags, _ = flag_rules.run(store, ItemTopicMap([link]))
    assert any(f["id"] == "rule-existing_system_undocumented" for f in flags), [f["id"] for f in flags]


def test_a_roof_photo_that_shows_the_system_documents_it():
    store = store_with([("Speaker 2", "We have panels on the roof.")], {"Speaker 2": "homeowner"})
    seen(store, "pv_existing.present", True, "roof1.jpeg")
    said(store, "pv_existing.present", True, "stated", 0, "We have panels on the roof.")
    link = ItemTopicLink(item_id="pv", topics=["pv_existing.present"], item_type="Radio")
    flags, _ = flag_rules.run(store, ItemTopicMap([link]))
    assert not any(f["id"] == "rule-existing_system_undocumented" for f in flags)


def test_a_hedged_presence_does_not_outrank_photos_that_saw_nothing():
    store = store_with([("Speaker 2", "There might be a panel up there, I think.")], {"Speaker 2": "homeowner"})
    seen(store, "pv_existing.present", False, "roof1.jpeg", kind="absent_observed")
    seen(store, "pv_existing.present", False, "roof2.jpeg", kind="absent_observed")
    said(store, "pv_existing.present", True, "hedged", 0, "There might be a panel up there, I think.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.value is False and claim.cross_source_disagreement


def test_a_photo_that_sees_the_system_still_disputes_a_no():
    store = store_with([("Speaker 2", "No, we have no solar.")], {"Speaker 2": "homeowner"})
    seen(store, "pv_existing.present", True, "roof1.jpeg")
    said(store, "pv_existing.present", False, "stated", 0, "No, we have no solar.")
    claim = store.claim("pv_existing:main", "pv_existing.present")
    assert claim.value is True and claim.cross_source_disagreement


def test_absence_is_not_local_on_a_material_seen_on_the_photo():
    """roof.asbestos_suspect has no `absenceIsLocal`: a tile close-up does show the material."""
    store = store_with([("Speaker 2", "The roof is asbestos sheets.")], {"Speaker 2": "homeowner"})
    seen(store, "roof.asbestos_suspect", False, "tile.jpeg", kind="absent_observed")
    said(store, "roof.asbestos_suspect", True, "stated", 0, "The roof is asbestos sheets.")
    claim = store.claim("roof:main", "roof.asbestos_suspect")
    assert claim.value is False and claim.cross_source_disagreement


def test_absence_is_local_only_on_presence_topics():
    catalog = default_catalog()
    assert {t.key for t in catalog.topics.values() if t.absence_is_local} == {
        "pv_existing.present", "solar_thermal.present", "wallbox_existing.present"}
    base = {"key": "x.count", "entity": "x", "valueType": "number", "sources": ["photo"], "compare": "number",
            "eligibleKinds": ["observed"], "cardinality": "single", "absenceIsLocal": True}
    with pytest.raises(ValueError, match="absenceIsLocal"):
        Topic.model_validate(base)
