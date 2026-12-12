"""Stage 6 Cross-Check as a pipeline step (copilot.fusion.crosscheck): resolve, close what the transcript cannot
answer, summarise the disputes for run.json. The dispute rules themselves are tested in test_cross_check_rules.py."""
from __future__ import annotations

import pytest

from copilot.fusion import FactStore, Segment, VisitContext, crosscheck

EX = {"stage": "test"}
READ_ALL = [{"stage": "transcript_facts", "status": "done", "windows": 3, "completedWindows": 3, "errors": 0}]


def store_with(lines: list[tuple[str, str]], photos: set[str] | None = None, required: tuple[str, ...] = ()) -> FactStore:
    segs = [Segment(index=i, time=float(i * 10), speaker=spk, text=text) for i, (spk, text) in enumerate(lines)]
    store = FactStore(VisitContext(visit_id="cc", segments=segs, photos=photos or set()), required_topics=required)
    store.set_speaker("Speaker 2", "homeowner")
    return store


@pytest.mark.parametrize("stages, expected", [
    (READ_ALL, True),
    ([{**READ_ALL[0], "completedWindows": 2}], False),                     # a window failed
    ([{**READ_ALL[0], "errors": 1}], False),                               # an error (e.g. no verified speakers)
    ([{**READ_ALL[0], "windows": 0, "completedWindows": 0}], False),       # nothing was read
    ([{"stage": "transcript_facts", "status": "skipped"}], False),         # offline or no transcript
    ([*READ_ALL, {"stage": "transcript_facts", "status": "reused"}], False),  # refine: not read again
    ([], False),
])
def test_transcript_read_fully(stages, expected):
    assert crosscheck.transcript_read_fully(stages) is expected


def test_a_gap_the_fully_read_transcript_cannot_fill_goes_to_the_consultant():
    store = store_with([("Speaker 2", "Hello.")], required=("customer.timeline",))
    assert [q.target for q in store.open_questions()] == ["transcript"]
    summary = crosscheck.run(store, READ_ALL)
    assert summary["closedTranscriptQuestions"] == 1
    assert summary["openQuestions"] == {"consultant": 1}
    follow = store.open_questions("consultant")[0]
    assert follow.topic == "customer.timeline" and crosscheck.NOTE in follow.question


def test_the_planner_answering_the_follow_up_closes_it():
    """Review of #76: the escalated consultant question must not stay open once the planner fills the gap."""
    store = store_with([("Speaker 2", "Hello.")], required=("customer.timeline",))
    crosscheck.run(store, READ_ALL)
    assert store.record_user_correction("customer.timeline", "asap", author="planner").ok
    summary = crosscheck.run(store, [{"stage": "transcript_facts", "status": "reused"}])
    assert summary["openQuestions"] == {} and summary["closedTranscriptQuestions"] == 0
    assert crosscheck.stage_info(summary) == {"conflicts": 0, "closedTranscriptQuestions": 0}


def test_a_partly_read_transcript_keeps_its_questions_open():
    store = store_with([("Speaker 2", "Hello.")], required=("customer.timeline",))
    summary = crosscheck.run(store, [{**READ_ALL[0], "completedWindows": 2}])
    assert summary["closedTranscriptQuestions"] == 0 and summary["openQuestions"] == {"transcript": 1}


def test_summary_lists_photo_vs_talk_disputes_and_ties():
    store = store_with([("Speaker 2", "They're beaver tails, I think.")], photos={"tile.jpeg", "a.jpeg", "b.jpeg"})
    store.record_fact({"topic": "roof.tile_type", "value": "frankfurt_pan", "kind": "observed", "extractedBy": EX,
                       "evidence": [{"type": "photo", "file": "tile.jpeg"}], "confidence": 0.85})
    store.record_fact({"topic": "roof.tile_type", "value": "beaver_tail", "kind": "hedged", "extractedBy": EX,
                       "evidence": [{"type": "transcript", "segments": [0], "quote": "They're beaver tails, I think."}]})
    for file, n in (("a.jpeg", 2), ("b.jpeg", 3)):
        store.record_fact({"topic": "solar_thermal.collector_count", "value": n, "kind": "observed", "extractedBy": EX,
                           "evidence": [{"type": "photo", "file": file}], "confidence": 0.85})
    summary = crosscheck.run(store, [])
    rows = {r["topic"]: r for r in summary["conflicts"]}
    # `sides` counts distinct values: a photo-vs-photo tie has two as well (c-002 tile, review of #76)
    assert rows["roof.tile_type"]["kind"] == "dispute" and rows["roof.tile_type"]["sides"] == 2
    assert rows["solar_thermal.collector_count"]["kind"] == "tie" and rows["solar_thermal.collector_count"]["sides"] == 2
    assert all(r["explanation"] for r in summary["conflicts"])
