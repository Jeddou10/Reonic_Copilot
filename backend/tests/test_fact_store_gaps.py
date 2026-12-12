"""Regression tests for four gaps found in the architecture review (2026-12-11):

1. Multi-valued topics: photo and talk naming different values ("a small heater under the sink" vs a photo of a tank)
   must be visible as a disagreement, not silently ticked as "both".
2. A claim decided by precedence against a different source is a `conflict` item with the stronger side preselected;
   a planner's edit settles it.
3. Voice-note quotes are verified against their speech-to-text segments like transcript quotes.
4. A later, weaker statement by the same speaker does not override an earlier, stronger one.
"""
from __future__ import annotations

import json

from copilot.config import settings
from copilot.fusion import FactStore, ItemTopicMap, Segment, VisitContext, draft_for_item

PHOTOS = {"tank.jpeg", "tile.jpeg"}
ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
VOICE = {"segments": [{"timeSeconds": 2.0, "speaker": "Speaker 1", "text": "Note: the house is not listed, the owner confirmed it."}]}


def make_store(lines=(), voice=None) -> FactStore:
    segs = [Segment(index=i, time=t, speaker=spk, text=text) for i, (t, spk, text) in enumerate(lines)]
    ctx = VisitContext(visit_id="gaps", segments=segs, photos=set(PHOTOS))
    for file, data in (voice or {}).items():
        ctx.add_voice_note(file, data)
    store = FactStore(ctx)
    store.set_speaker("Speaker 1", "consultant")
    store.set_speaker("Speaker 2", "homeowner")
    return store


def talk(topic, value, kind, seg, quote, **kw):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
            "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}], **kw}


def photo(topic, value, file, **kw):
    return {"topic": topic, "value": value, "kind": "observed", "extractedBy": {"stage": "photo_inspector"},
            "evidence": [{"type": "photo", "file": file}], "confidence": 0.85, **kw}


def ok(store, fact):
    res = store.record_fact(fact)
    assert res.ok, res.reasons
    return res.fact_id


def link_and_parts(title):
    item = next(i for i in ITEMS if i["title"] == title)
    return ItemTopicMap.load().get(item["id"]), {p["text"]: p["id"] for p in item["parts"]}


# ------------------------------------------------------------------------------------- 1. multi-valued disagreement


def heater_vs_tank() -> FactStore:
    store = make_store([(10.0, "Speaker 2", "We just have a small heater under the sink.")])
    ok(store, talk("hot_water.system", ["instantaneous_heater"], "stated", 0, "a small heater under the sink"))
    ok(store, photo("hot_water.system", ["storage_tank"], "tank.jpeg"))
    return store


def test_photo_and_talk_naming_different_hot_water_systems_is_a_disagreement():
    store = heater_vs_tank()
    claim = store.claim("hot_water:main", "hot_water.system")
    assert claim.value == ["instantaneous_heater", "storage_tank"]  # both stay as the suggestion
    assert claim.cross_source_disagreement and "confirm" in claim.explanation
    q = [q for q in store.open_questions("consultant") if q.topic == "hot_water.system"]
    assert q and q[0].reason == "conflict" and q[0].candidate_photos == ["tank.jpeg"] and q[0].candidate_segments == [0]

    link, parts = link_and_parts("How is hot water supplied?")
    draft = draft_for_item(store, link)
    assert draft.status == "conflict" and draft.suggested
    assert set(draft.part_ids) == {parts["Hot water storage tank"], parts["Instantaneous water heater"]}
    assert {a["source"]: a["value"] for a in draft.alternatives} == {"photo": ["storage_tank"], "talk": ["instantaneous_heater"]}


def test_free_text_notes_from_a_voice_note_and_a_photo_add_up_without_a_dispute():
    """v-001: a memo sentence and a photo description of the boiler room never share a value; both are notes."""
    memo = {"segments": [{"timeSeconds": 16.2, "text": "The narrowest point is the stair, not the door."}]}
    store = make_store(voice={"memo.m4a": memo})
    ok(store, {"topic": "hp_indoor.note", "value": ["The narrowest point is the stair, not the door."],
               "kind": "stated", "extractedBy": {"stage": "transcript_analyst"},
               "evidence": [{"type": "voice_note", "file": "memo.m4a", "segments": [0],
                             "quote": "The narrowest point is the stair, not the door."}]})
    ok(store, photo("hp_indoor.note", ["Basement utility room with open tiled floor."], "tank.jpeg"))
    claim = store.claim("hp_indoor_site:main", "hp_indoor.note")
    assert claim.status == "resolved" and len(claim.value) == 2
    assert not claim.cross_source_disagreement
    assert not [q for q in store.open_questions("consultant") if q.topic == "hp_indoor.note"]


def test_overlapping_hot_water_sources_are_not_a_disagreement():
    store = make_store([(10.0, "Speaker 2", "The tank in the basement, and a little heater in the attic shower.")])
    ok(store, talk("hot_water.system", ["storage_tank", "instantaneous_heater"], "stated", 0,
                   "The tank in the basement, and a little heater in the attic shower."))
    ok(store, photo("hot_water.system", ["storage_tank"], "tank.jpeg"))
    claim = store.claim("hot_water:main", "hot_water.system")
    assert not claim.cross_source_disagreement and claim.status == "resolved"
    link, _ = link_and_parts("How is hot water supplied?")
    assert draft_for_item(store, link).status == "filled"


def test_planner_edit_replaces_the_union_and_settles_the_disagreement():
    store = heater_vs_tank()
    assert store.record_user_correction("hot_water.system", ["storage_tank"], author="planner").ok
    claim = store.claim("hot_water:main", "hot_water.system")
    assert claim.value == ["storage_tank"] and claim.rule == "multi:user" and not claim.cross_source_disagreement
    assert claim.opposing  # the heater statement stays visible as history
    link, parts = link_and_parts("How is hot water supplied?")
    draft = draft_for_item(store, link)
    assert draft.status == "filled" and draft.part_ids == [parts["Hot water storage tank"]] and not draft.alternatives


# ------------------------------------------------------------------------------------- 2. disputed claims are conflicts


def tile_store() -> FactStore:
    store = make_store([(10.0, "Speaker 2", "They're beaver tails, I think.")])
    ok(store, talk("roof.tile_type", "beaver_tail", "hedged", 0, "They're beaver tails, I think."))
    ok(store, photo("roof.tile_type", "frankfurt_pan", "tile.jpeg"))
    return store


def test_photo_beating_talk_is_a_conflict_item_with_the_photo_preselected():
    store = tile_store()
    claim = store.claim("roof:main", "roof.tile_type")
    assert claim.status == "resolved" and claim.value == "frankfurt_pan" and claim.cross_source_disagreement
    link, parts = link_and_parts("Tile type")
    draft = draft_for_item(store, link)
    assert draft.status == "conflict" and draft.suggested and draft.part_ids == [parts["Frankfurt pan tile"]]
    assert draft.alternatives == [{"topic": "roof.tile_type", "entity": "roof:main", "source": "talk",
                                   "factIds": claim.opposing, "value": ["beaver_tail"]}]


def test_planner_edit_turns_the_conflict_into_a_filled_item():
    store = tile_store()
    assert store.record_user_correction("roof.tile_type", "beaver_tail", author="planner").ok
    claim = store.claim("roof:main", "roof.tile_type")
    assert claim.value == "beaver_tail" and not claim.cross_source_disagreement and claim.opposing
    link, parts = link_and_parts("Tile type")
    draft = draft_for_item(store, link)
    assert draft.status == "filled" and draft.part_ids == [parts["Beaver tail"]] and not draft.suggested


def test_the_latest_planner_edit_wins_instead_of_two_edits_tying():
    store = tile_store()
    first = store.record_user_correction("roof.tile_type", "beaver_tail", author="planner").fact_id
    store.record_user_correction("roof.tile_type", "pantile", author="planner")
    claim = store.claim("roof:main", "roof.tile_type")
    assert claim.status == "resolved" and claim.value == "pantile" and first in claim.superseded


def test_equal_sources_disagreeing_stay_a_conflict_without_suggestion():
    store = make_store()
    ok(store, photo("roof.tile_type", "frankfurt_pan", "tile.jpeg"))
    ok(store, photo("roof.tile_type", "pantile", "tank.jpeg"))
    link, _ = link_and_parts("Tile type")
    draft = draft_for_item(store, link)
    assert draft.status == "conflict" and not draft.suggested and draft.part_ids == []


# ------------------------------------------------------------------------------------- 3. voice notes are verified


def test_voice_note_quote_is_verified_and_counts_as_the_consultant():
    store = make_store(voice={"note1.m4a": VOICE})
    res = store.record_fact({"topic": "property.listed_building", "value": False, "kind": "stated",
                             "extractedBy": {"stage": "voice_note"},
                             "evidence": [{"type": "voice_note", "file": "note1.m4a", "segments": [0],
                                           "quote": "the house is not listed"}]})
    assert res.ok, res.reasons
    fact = store.fact(res.fact_id)
    assert fact.speaker_role == "consultant" and "quote_verbatim" in fact.verification.checks
    assert fact.segments == [] and store.facts_for_segment(0) == []  # voice indices never mix with the transcript


def test_invented_voice_note_quote_is_rejected():
    store = make_store(voice={"note1.m4a": VOICE})
    res = store.record_fact({"topic": "property.listed_building", "value": True, "kind": "stated",
                             "extractedBy": {"stage": "voice_note"},
                             "evidence": [{"type": "voice_note", "file": "note1.m4a", "segments": [0],
                                           "quote": "the house is listed"}]})
    assert not res.ok and store.fact(res.fact_id).status == "rejected"
    assert store.claim("property:main", "property.listed_building").status == "unknown"


def test_voice_note_evidence_needs_a_known_file_and_existing_segments():
    store = make_store(voice={"note1.m4a": VOICE})
    base = {"topic": "property.listed_building", "value": False, "kind": "stated", "extractedBy": {"stage": "voice_note"}}
    unknown = store.record_fact({**base, "evidence": [{"type": "voice_note", "file": "other.m4a", "segments": [0], "quote": "x"}]})
    no_segs = store.record_fact({**base, "evidence": [{"type": "voice_note", "file": "note1.m4a", "quote": "not listed"}]})
    bad_seg = store.record_fact({**base, "evidence": [{"type": "voice_note", "file": "note1.m4a", "segments": [3], "quote": "x"}]})
    assert "not in this visit" in " ".join(unknown.reasons)
    assert "segment indices" in " ".join(no_segs.reasons)
    assert "does not exist in voice note" in " ".join(bad_seg.reasons)
    assert not store.facts  # refused facts are not stored


def test_voice_notes_load_from_files(tmp_path):
    stt = tmp_path / "note1.json"
    stt.write_text(json.dumps(VOICE), encoding="utf-8")
    ctx = VisitContext.from_files(None, [], visit_id="v", voice_notes={tmp_path / "note1.m4a": stt})
    assert ctx.voice_text_of("note1.m4a", [0]).startswith("Note: the house is not listed")


# ------------------------------------------------------------------------------------- 4. weaker corrections


def test_a_later_guess_does_not_override_an_earlier_measurement_by_the_same_speaker():
    store = make_store([(10.0, "Speaker 1", "Seven forty. To their back wall."),
                        (20.0, "Speaker 1", "So roughly ten metres, I guess.")])
    measured = ok(store, talk("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", 0, "Seven forty."))
    guess = ok(store, talk("hp_outdoor.distance_to_neighbour_m", 10, "estimated", 1, "So roughly ten metres, I guess."))
    claim = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert claim.value == 7.4 and claim.winner == measured and claim.opposing == [guess] and claim.superseded == []


def test_a_later_stronger_statement_by_the_same_speaker_still_corrects():
    store = make_store([(10.0, "Speaker 2", "The roofer said forty degrees, I think."),
                        (900.0, "Speaker 2", "Here. Thirty-five degrees. Not forty.")])
    hedge = ok(store, talk("roof.pitch_deg", 40, "hedged", 0, "The roofer said forty degrees, I think."))
    ok(store, talk("roof.pitch_deg", 35, "measured", 1, "Thirty-five degrees."))
    claim = store.claim("roof:main", "roof.pitch_deg")
    assert claim.value == 35 and hedge in claim.superseded
