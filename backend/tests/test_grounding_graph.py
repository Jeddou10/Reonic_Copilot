"""Offline graph and grounding regressions. All data below is fictional."""
from __future__ import annotations

import pytest

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.items import ItemTopicMap
from copilot.fusion.models import ItemTopicLink
from copilot.grounding import verify_answers, verify_facts
from copilot.grounding.graph import EvidenceGraph
from copilot.grounding.graph_verifier import source_error


def fixture():
    ctx = VisitContext.from_transcript_json({"segments": [
        {"text": "We have no solar thermal system.", "speaker": "A", "timeSeconds": 1},
        {"text": "I want a heat pump.", "speaker": "A", "timeSeconds": 2},
        {"text": "The roof has tiles.", "speaker": "A", "timeSeconds": 3},
    ]}, photos=["solar.jpg", "roof.jpg"])
    store = FactStore(ctx)
    store.set_speaker("A", "homeowner")
    items = [
        {"id": "presence", "type": "Radio", "parts": [{"id": "yes", "text": "Yes"}, {"id": "no", "text": "No"}]},
        {"id": "count", "type": "Freetext", "parts": []},
        {"id": "hp", "type": "Radio", "parts": [{"id": "hp-yes", "text": "Yes"}, {"id": "hp-no", "text": "No"}]},
        {"id": "photos", "type": "Image", "parts": [{"id": "roof-slot", "text": "Roof"}]},
        {"id": "signature", "type": "Signature", "parts": []},
    ]
    mapping = ItemTopicMap([
        ItemTopicLink(item_id="presence", item_type="Radio", topics=["solar_thermal.present"],
                      value_map={"true": "yes", "false": "no"}),
        ItemTopicLink(item_id="count", item_type="Freetext", topics=["solar_thermal.collector_count"]),
        ItemTopicLink(item_id="hp", item_type="Radio", topics=["customer.wants_heat_pump"],
                      value_map={"true": "hp-yes", "false": "hp-no"}),
    ], scopes={"photos": "customer.wants_heat_pump"})
    return store, items, mapping


def record(store, topic, value, kind, evidence, entity=None):
    r = store.record_fact({"topic": topic, "value": value, "kind": kind, "entity": entity,
                           "evidence": [evidence], "confidence": 0.95, "extractedBy": {"stage": "test"}})
    assert r.ok, r.reasons
    return r.fact_id


def talk(index, quote):
    return {"type": "transcript", "segments": [index], "quote": quote}


def absent(store):
    return record(store, "solar_thermal.present", False, "stated", talk(0, "We have no solar thermal system."))


def collectors(store, entity=None):
    return record(store, "solar_thermal.collector_count", 2, "observed",
                  {"type": "photo", "file": "solar.jpg"}, entity)


def test_graph_evidence_path_and_incremental_dependencies():
    store, _, mapping = fixture()
    fid = absent(store)
    report = verify_facts(store, mapping)
    paths = report.graph.evidence_paths("solar_thermal:main", "solar_thermal.present")
    assert paths == [{"source": ["transcript", "", "0"], "factId": fid,
                      "claim": ["solar_thermal:main", "solar_thermal.present"], "role": "selected"}]
    assert report.graph.affected_items([("segment", "transcript", "", "0")]) == ["count", "presence"]
    assert report.graph.affected_items([("topic", "customer.wants_heat_pump")]) == ["hp", "photos"]
    assert report.graph.dump() == verify_facts(store, mapping).graph.dump()


def test_cross_topic_conflict_keeps_both_sources_and_blocks_c4():
    store, items, mapping = fixture()
    a, b = absent(store), collectors(store)
    report = verify_facts(store, mapping)
    assert len(report.findings) == 1
    assert set(report.findings[0].fact_ids) == {a, b}
    draft = report.draft(store, mapping, "presence")
    assert draft.status == "conflict" and not draft.part_ids
    flags, questions = report.flags_and_followups()
    assert len(flags) == len(questions) == 1
    assert set(flags[0]["itemIds"]) == {"presence", "count"}
    assert {e["type"] for e in flags[0]["evidence"]} == {"photo", "transcript"}
    answer = {"itemId": "presence", "type": "Radio", "status": "filled",
              "value": {"partIds": ["no"], "labels": ["No"]}, "evidence": [talk(0, "We have no solar thermal system.")]}
    final = verify_answers([answer], items, store, mapping, report)[0]
    assert final["status"] == "conflict" and final["value"] is None
    assert {e["type"] for e in final["evidence"]} == {"photo", "transcript"}


def test_different_entities_do_not_create_cross_topic_conflict():
    store, _, mapping = fixture()
    absent(store)
    collectors(store, "solar_thermal:annex")
    assert not verify_facts(store, mapping).findings


def test_correction_removes_conflict_and_rebuilds_graph():
    store, _, mapping = fixture()
    absent(store)
    collectors(store)
    assert verify_facts(store, mapping).findings
    r = store.record_user_correction("solar_thermal.present", True, author="planner")
    assert r.ok, r.reasons
    report = verify_facts(store, mapping)
    assert not report.findings
    assert report.draft(store, mapping, "presence").status == "filled"


@pytest.mark.parametrize("evidence", [
    {"type": "transcript", "segments": [0, 2], "quote": "We have no solar thermal system."},
    {"type": "transcript", "segments": [0], "quote": "We have a solar thermal system."},
    {"type": "transcript", "segments": [99], "quote": "missing"},
    {"type": "photo", "file": "other.jpg"},
    {"type": "photo", "file": "roof.jpg", "region": {"x": .9, "y": .9, "w": .3, "h": .2}},
    {"type": "user"},
    {"type": "email", "file": "unknown.txt"},
])
def test_bad_sources_fail_closed(evidence):
    store, _, _ = fixture()
    assert source_error(evidence, store.context) is not None


def test_voice_note_and_meeting_segment_are_not_interchangeable():
    store, _, _ = fixture()
    store.context.add_voice_note("note.wav", {"segments": [{"text": "Meter cabinet checked."}]})
    ev = {"type": "voice_note", "file": "note.wav", "segments": [0], "quote": "Meter cabinet checked."}
    assert source_error(ev, store.context) is None
    assert source_error({**ev, "file": "wrong.wav"}, store.context)
    assert source_error({**ev, "type": "transcript"}, store.context)


def test_loaded_fact_with_missing_source_is_rejected_not_deleted():
    store, _, mapping = fixture()
    fid = collectors(store)
    store.context.photos.remove("solar.jpg")
    report = verify_facts(store, mapping)
    assert fid in report.rejected
    assert store.fact(fid).status == "rejected"
    assert not report.graph.evidence_paths("solar_thermal:main", "solar_thermal.collector_count")


def test_semantic_review_and_model_failure_do_not_approve():
    store, _, mapping = fixture()
    fid = absent(store)
    report = verify_facts(store, mapping, judge=lambda premise, fact: "contradicted")
    assert fid in report.review and report.semantic_checked == 1
    assert report.draft(store, mapping, "presence").status == "needs_human"
    def unavailable(*args):
        raise RuntimeError("offline")
    assert fid in verify_facts(store, mapping, judge=unavailable).review
    accepted = verify_facts(store, mapping, judge=lambda premise, fact: "supported")
    assert not accepted.review
    assert accepted.draft(store, mapping, "presence").status == "filled"


def test_photo_description_is_not_treated_as_original_image():
    store, _, mapping = fixture()
    fid = record(store, "solar_thermal.present", True, "observed", {"type": "photo", "file": "solar.jpg"})
    seen = []
    def judge(premise, fact):
        seen.append(premise)
        return "unknown"
    report = verify_facts(store, mapping, photo_descriptions={"solar.jpg": "Roof visible."}, judge=judge)
    assert seen == ["Roof visible."] and fid in report.review
    assert store.fact(fid).status == "active"  # not silently rejected based on a lossy caption


def test_answer_gate_rejects_wrong_option_unrelated_quote_and_signature():
    store, items, mapping = fixture()
    absent(store)
    report = verify_facts(store, mapping)
    ev = talk(0, "We have no solar thermal system.")
    answer = {"itemId": "presence", "type": "Radio", "status": "filled",
              "value": {"partIds": ["no"], "labels": ["fabricated label"]}, "evidence": [ev]}
    correct = verify_answers([answer], items, store, mapping, report)[0]
    assert correct["status"] == "filled" and correct["value"]["labels"] == ["No"]
    wrong = {**answer, "value": {"partIds": ["yes"], "labels": ["Yes"]}}
    unrelated = {**answer, "evidence": [talk(2, "The roof has tiles.")]}
    signature = {**answer, "itemId": "signature", "type": "Signature"}
    result = verify_answers([wrong, unrelated, signature], items, store, mapping, report)
    assert all(a["status"] == "needs_human" and a["value"] is None for a in result)
    assert result[-1]["evidence"] == []
    assert answer["value"]["labels"] == ["fabricated label"]  # no input mutation


def test_image_slots_are_filtered_and_partial_missing_is_preserved():
    store, items, mapping = fixture()
    report = verify_facts(store, mapping)
    a = {"itemId": "photos", "type": "Image", "status": "missing",
         "value": {"slots": {"roof-slot": ["roof.jpg"]}},
         "evidence": [{"type": "photo", "file": "roof.jpg"}]}
    assert verify_answers([a], items, store, mapping, report)[0] == a
    a["status"] = "filled"
    a["value"]["slots"]["invalid-slot"] = ["other.jpg"]
    out = verify_answers([a], items, store, mapping, report)[0]
    assert out["status"] == "needs_human" and out["value"]["slots"] == {"roof-slot": ["roof.jpg"]}


def test_reachability_terminates_on_cycle_and_finds_conditions():
    graph = EvidenceGraph({"facts": [], "claims": []}, [
        {"itemId": "conditional", "topics": ["a"], "onlyIf": {"topic": "b", "equals": True}}
    ])
    graph.add(("topic", "b"), ("topic", "c"), "test")
    graph.add(("topic", "c"), ("topic", "b"), "test")
    assert graph.affected_items([("topic", "b")]) == ["conditional"]


@pytest.mark.parametrize("topic,value", [
    ("roof.pitch_deg", 100), ("solar_thermal.collector_count", 1.5),
    ("hp_indoor.passage_height_cm", -1), ("meter.reading_1_8_0", -100),
    ("hp_outdoor.distance_to_neighbour_m", float("inf")),
])
def test_impossible_physical_values(topic, value):
    from copilot.grounding.graph_verifier import domain_error
    assert domain_error({"topic": topic, "value": value})
    assert domain_error({"topic": "roof.pitch_deg", "value": 45}) is None


def test_nli_routing_and_hypotheses():
    from copilot.grounding.semantic import NLIJudge, hypothesis
    fact = {"entity": "customer:main", "topic": "customer.wants_heat_pump", "value": True}
    assert "wants" in hypothesis(fact)  # not an installed heat pump
    assert hypothesis({**fact, "entity": "customer:other"}) is None
    assert hypothesis({"entity": "roof:main", "topic": "roof.pitch_deg", "value": 35}) is None
    for scores, expected in [
        ({"entailment": .95, "contradiction": .02, "neutral": .03}, "supported"),
        ({"entailment": .02, "contradiction": .95, "neutral": .03}, "contradicted"),
        ({"entailment": .45, "contradiction": .40, "neutral": .15}, "unknown"),
        ({"entailment": .01, "contradiction": .01, "neutral": .98}, "unknown"),
        ({"LABEL_0": .99}, "unknown"),
    ]:
        assert NLIJudge(lambda p, h: scores)("source", fact) == expected
    with pytest.raises(ValueError):
        NLIJudge(lambda p, h: {}, threshold=.1)


def test_same_topic_disagreement_keeps_both_evidence_sides():
    store, items, mapping = fixture()
    absent(store)
    record(store, "solar_thermal.present", True, "observed", {"type": "photo", "file": "solar.jpg"})
    report = verify_facts(store, mapping)
    answer = {"itemId": "presence", "type": "Radio", "status": "filled",
              "value": {"partIds": ["yes"], "labels": ["Yes"]},
              "evidence": [{"type": "photo", "file": "solar.jpg"}]}
    out = verify_answers([answer], items, store, mapping, report)[0]
    assert out["status"] == "conflict"
    assert {e["type"] for e in out["evidence"]} == {"photo", "transcript"}


def test_freetext_invention_is_not_auto_accepted():
    store, items, mapping = fixture()
    collectors(store)
    report = verify_facts(store, mapping)
    answer = {"itemId": "count", "type": "Freetext", "status": "filled",
              "value": {"text": "There are 15 collectors and a new gas boiler."},
              "evidence": [{"type": "photo", "file": "solar.jpg"}]}
    out = verify_answers([answer], items, store, mapping, report)[0]
    assert out["status"] == "needs_human" and out["value"] is None
    answer["value"]["text"] = "solar_thermal.collector_count: 2"
    assert verify_answers([answer], items, store, mapping, report)[0]["status"] == "filled"


def test_case_and_whitespace_normalized_quote():
    store, _, _ = fixture()
    assert source_error(talk(0, "we   have no solar thermal system."), store.context) is None


def test_live_updates_retract_filled_fields_and_recover_after_correction():
    from copilot.grounding import LiveVerifier
    store, items, mapping = fixture()
    live = LiveVerifier(store, mapping, items)
    first = live.submit_fact({"topic": "solar_thermal.present", "value": False, "kind": "stated",
                              "evidence": [talk(0, "We have no solar thermal system.")],
                              "confidence": .95, "extractedBy": {"stage": "test"}})
    assert first["write"]["ok"] and first["items"]["presence"]["status"] == "filled"
    second = live.submit_fact({"topic": "solar_thermal.collector_count", "value": 2, "kind": "observed",
                               "evidence": [{"type": "photo", "file": "solar.jpg"}],
                               "confidence": .95, "extractedBy": {"stage": "test"}})
    assert second["revision"] == first["revision"] + 1
    assert second["items"]["presence"]["status"] == "conflict"
    assert second["items"]["count"]["status"] == "conflict"
    assert second["items"]["presence"]["value"] is None
    assert len(second["flags"]) == 1
    third = live.submit_correction("solar_thermal.present", True, author="planner")
    assert third["items"]["presence"]["status"] == "filled"
    assert third["items"]["count"]["status"] == "filled"
    assert third["flags"] == []
    assert live.snapshot()["revision"] == third["revision"]
    assert live.refresh()["items"] == {}


def test_streaming_writer_preserves_extractor_contract_and_caches_judge():
    from copilot.grounding import LiveVerifier, StreamingFactWriter
    store, items, mapping = fixture()
    calls, events = [], []
    def judge(premise, fact):
        calls.append(premise)
        return "supported"
    live = LiveVerifier(store, mapping, items, judge=judge)
    writer = StreamingFactWriter(live, events.append)
    result = writer.record_fact({"topic": "solar_thermal.present", "value": False, "kind": "stated",
                                 "evidence": [talk(0, "We have no solar thermal system.")],
                                 "confidence": .95, "extractedBy": {"stage": "test"}})
    assert result.ok and events[-1]["items"]["presence"]["status"] == "filled"
    live.refresh()
    assert len(calls) == 1
    assert writer.context is store.context


def test_store_owns_graph_and_rebuilds_after_loading(tmp_path):
    import json
    from copilot.config import REPO_ROOT
    import jsonschema

    store, _, mapping = fixture()
    absent(store)
    report = verify_facts(store, mapping)
    assert store.evidence_graph.dump() == report.graph.dump()
    collectors(store)
    new = store.evidence_graph
    assert len(new.facts) == 2
    snapshot = store.snapshot()
    assert snapshot["evidenceGraph"]["edges"] == new.dump()["edges"]
    schema = json.loads((REPO_ROOT / "contracts" / "fact_store.schema.json").read_text())
    jsonschema.validate(snapshot, schema)
    path = store.save(tmp_path)
    restored = FactStore.load(path, context=store.context)
    assert restored.evidence_graph.dump() == new.dump()
    assert restored.evidence_graph.affected_items([("topic", "customer.wants_heat_pump")]) == ["hp", "photos"]


def test_new_source_and_fact_are_visible_in_live_graph():
    from copilot.grounding import LiveVerifier
    store, items, mapping = fixture()
    live = LiveVerifier(store, mapping, items)
    i = live.append_segment("There is no solar thermal system.", "A", 4)
    event = live.submit_fact({"topic": "solar_thermal.present", "value": False, "kind": "stated",
                              "evidence": [talk(i, "There is no solar thermal system.")],
                              "confidence": .95, "extractedBy": {"stage": "test"}})
    assert event["items"]["presence"]["status"] == "filled"
    assert store.evidence_graph.affected_items([("segment", "transcript", "", str(i))]) == ["count", "presence"]
    assert live.register_photo("new.jpg")["revision"] > event["revision"]
    assert store.context.has_photo("new.jpg")
