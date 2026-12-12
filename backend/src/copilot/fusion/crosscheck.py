"""Stage 6, Cross-Check: photo vs. talk, after both extractors wrote their facts (docs/research/cross-check.md).

The rules themselves live in the resolver (`resolve.py`: who disputes a claim, a measurement over guesses, a speaker
taking back a statement, `absenceIsLocal`). This stage only makes the step explicit in the pipeline:

1. resolve every claim once, now that photo facts and transcript facts are both in;
2. close `transcript` questions when the transcript analyst read every window and still found nothing: they become
   consultant follow-ups (as the inspector does for photos it cannot read);
3. return a small summary for `run.json`: the disputes and ties, and the open questions per target.

No model calls and no new outputs: items are answered from the Fact Store by the item answerer, as before.
"""
from __future__ import annotations

from typing import Any

from copilot.fusion.compare import agree
from copilot.fusion.models import Claim
from copilot.fusion.store import FactStore

NOTE = "The transcript analyst read every window; no usable fact on this was recorded."


def transcript_read_fully(stages: list[dict[str, Any]]) -> bool:
    """True when the last transcript-facts stage ran (not reused or skipped) and completed every window."""
    runs = [s for s in stages if s.get("stage") == "transcript_facts"]
    if not runs or runs[-1].get("status") != "done":
        return False
    last = runs[-1]
    return last.get("windows", 0) > 0 and last.get("completedWindows") == last.get("windows") and not last.get("errors")


def close_transcript_questions(store: FactStore) -> list[dict[str, str]]:
    """Open `transcript` questions without any talk fact on that entity and topic become consultant follow-ups."""
    closed = []
    for q in store.open_questions("transcript"):
        if any(f.source == "talk" and f.status == "active" for f in store.facts_for(q.entity, q.topic)):
            continue
        store.mark_unanswerable(q.id, NOTE)
        closed.append({"question": q.id, "topic": q.topic})
    return closed


def run(store: FactStore, stages: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve, close what the transcript cannot answer, and summarise the disputes for `run.json`."""
    store.resolve()
    closed = close_transcript_questions(store) if transcript_read_fully(stages) else []
    conflicts = []
    for c in store.claims():
        if c.status != "conflict" and not c.cross_source_disagreement:
            continue
        conflicts.append({"entity": c.entity, "topic": c.topic, "kind": "tie" if c.status == "conflict" else "dispute",
                          "explanation": c.explanation, "sides": distinct_values(store, c)})
    targets: dict[str, int] = {}
    for q in store.open_questions():
        targets[q.target] = targets.get(q.target, 0) + 1
    return {"conflicts": conflicts, "openQuestions": targets, "closedTranscriptQuestions": len(closed)}


def stage_info(summary: dict[str, Any]) -> dict[str, int]:
    """The counts on the `cross_check` entry of `run.json.stages` (run_visit and refine alike)."""
    return {"conflicts": len(summary["conflicts"]), "closedTranscriptQuestions": summary["closedTranscriptQuestions"]}


def distinct_values(store: FactStore, claim: Claim) -> int:
    """How many different values the claim's facts give (`factIds` and `opposing`, rejected facts left out), grouped
    with the topic's own compare method: two photos that read 2 and 3 are 2 values, as are a photo and a speaker."""
    topic = store.catalog.get(claim.topic)
    groups: list = []
    for fid in dict.fromkeys([*claim.fact_ids, *claim.opposing]):
        f = store.fact(fid)
        if f is None or f.status == "rejected" or topic is None:
            continue
        if not any(agree(topic, g, f) for g in groups):
            groups.append(f)
    return len(groups)
