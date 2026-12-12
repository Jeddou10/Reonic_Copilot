"""Offline regression tests for the graph extension, not a second answer writer."""
from __future__ import annotations

import pytest

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.items import ItemTopicMap
from copilot.fusion.models import ItemTopicLink
from copilot.grounding import verify_facts
from copilot.grounding.graph_verifier import domain_error


def make_store(*, map_speaker=True):
    context = VisitContext.from_transcript_json({"segments": [
        {"text": "We have no solar thermal system.", "speaker": "A", "timeSeconds": 1},
    ]}, photos=["solar.jpg"])
    store = FactStore(context)
    if map_speaker:
        store.set_speaker("A", "homeowner")
    return store


def mapping():
    return ItemTopicMap([
        ItemTopicLink(item_id="presence", item_type="Radio", topics=["solar_thermal.present"],
                      value_map={"true": "yes", "false": "no"}),
        ItemTopicLink(item_id="count", item_type="Freetext", topics=["solar_thermal.collector_count"]),
    ])


def record(store, topic, value, kind, evidence, entity=None):
    result = store.record_fact({"topic": topic, "value": value, "kind": kind, "entity": entity,
                                "evidence": [evidence], "confidence": .95, "extractedBy": {"stage": "test"}})
    assert result.ok, result.reasons
    return result.fact_id


def absent(store):
    return record(store, "solar_thermal.present", False, "stated",
                  {"type": "transcript", "segments": [0], "quote": "We have no solar thermal system."})


def collectors(store, entity=None):
    return record(store, "solar_thermal.collector_count", 2, "observed",
                  {"type": "photo", "file": "solar.jpg"}, entity)


def test_graph_flags_both_claims_without_changing_store_or_contract():
    store = make_store()
    a, b = absent(store), collectors(store)
    before = store.snapshot()
    report = verify_facts(store, mapping())
    assert store.snapshot() == before
    assert "evidenceGraph" not in before
    assert len(report.findings) == 1
    assert set(report.findings[0].fact_ids) == {a, b}
    flags, questions = report.flags_and_followups()
    assert len(flags) == len(questions) == 1
    assert set(flags[0]["itemIds"]) == {"presence", "count"}
    assert {e["type"] for e in flags[0]["evidence"]} == {"photo", "transcript"}
    assert report.graph.affected_items([("segment", "transcript", "", "0")]) == ["count", "presence"]


def test_unmapped_conflict_still_emits_flag_and_followup():
    store = make_store()
    absent(store)
    collectors(store)
    flags, followups = verify_facts(store, ItemTopicMap([])).flags_and_followups()
    assert len(flags) == len(followups) == 1
    assert flags[0]["itemIds"] == followups[0]["itemIds"] == []


def test_other_entity_does_not_create_conflict():
    store = make_store()
    absent(store)
    collectors(store, "solar_thermal:annex")
    assert not verify_facts(store, mapping()).findings


def test_rebuild_after_planner_correction_clears_flag():
    store = make_store()
    absent(store)
    collectors(store)
    assert verify_facts(store, mapping()).findings
    assert store.record_user_correction("solar_thermal.present", True, author="planner").ok
    assert not verify_facts(store, mapping()).findings


def test_waiting_speaker_fact_is_not_rejected():
    store = make_store(map_speaker=False)
    fid = absent(store)
    collectors(store)
    assert not verify_facts(store, mapping()).findings
    assert store.fact(fid).status == "active"
    store.set_speaker("A", "homeowner")
    assert verify_facts(store, mapping()).findings


def test_domain_rejection_preserves_history_and_is_idempotent():
    store = make_store()
    fid = record(store, "roof.pitch_deg", 100, "observed", {"type": "photo", "file": "solar.jpg"})
    report = verify_facts(store, mapping())
    assert fid in report.rejected
    assert store.fact(fid).status == "rejected"
    assert not verify_facts(store, mapping()).rejected


@pytest.mark.parametrize(("topic", "value"), [
    ("roof.pitch_deg", 100), ("solar_thermal.collector_count", 1.5),
    ("hp_indoor.passage_height_cm", -1), ("meter.reading_1_8_0", -100),
    ("hp_outdoor.distance_to_neighbour_m", float("inf")),
])
def test_impossible_physical_values(topic, value):
    assert domain_error({"topic": topic, "value": value})
    assert domain_error({"topic": "roof.pitch_deg", "value": 45}) is None


def test_shared_answer_path_checks_graph_flags_and_recomputes_after_edit():
    """Integration without raw organizer files or model calls."""
    from copilot.pipeline import VisitInput, _Timer, answer_and_check

    store = make_store()
    absent(store)
    collectors(store)
    visit = VisitInput("graph-test", {"type": "synthetic", "blocks": []}, [])
    item_map = ItemTopicMap([])
    timer = _Timer()
    checked = answer_and_check(visit, [], item_map, store, [], [], timer)
    assert [s["stage"] for s in timer.stages] == ["fact_verification", "flag_rules", "grounding", "assembly"]
    flags = [f for f in checked.flags if f["id"].startswith("graph-")]
    assert len(flags) == 1
    assert {e["type"] for e in flags[0]["evidence"]} == {"photo", "transcript"}
    assert not any(f["id"].startswith("rule-conflict-") for f in checked.flags)
    assert checked.grounding.summary()["evidenceDropped"] == 0
    assert checked.verification.summary() == {"rejected": 0, "conflicts": 1}

    assert store.record_user_correction("solar_thermal.present", True, author="planner").ok
    updated = answer_and_check(visit, [], item_map, store, [], [], _Timer())
    assert updated.verification.summary()["conflicts"] == 0
    assert not any(f["id"].startswith("graph-") for f in updated.flags)
