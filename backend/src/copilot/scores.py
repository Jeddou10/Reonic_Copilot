"""Online evaluation: quality signals of each visit, sent as Langfuse scores on the visit's trace.

Code only, no model call, $0. Each score is named after what it measures (Langfuse skill, user-feedback guide):

- `evidence_dropped`, `answers_removed` (NUMERIC): the grounding verifier removed evidence that did not hold up, or a
  whole answer. Near-inventions caught at the last step; should stay 0, a rise means an earlier stage got worse.
- `contract_errors` (NUMERIC): the output breaks the FilledChecklist or Fact Store snapshot contract. Must be 0.
- `items_open_share` (NUMERIC 0-1): share of the items that apply (not `not_applicable`, signatures left out because
  they always wait for the customer) still `missing`, `needs_human` or `conflict`: the work left for the planner.
  Lower is not always better: an honest `needs_human` beats a wrong answer.
- `sources_incomplete` (BOOLEAN): a transcript window, photo or voice note could not be analysed, so the visit was
  read only in part. The comment says which.
- `answer_corrected` (BOOLEAN, from Refine): the planner's first edit of an item changed our answer (1) or kept it
  (0). The real-world quality signal. Metadata says what the item was before, so "we left it open" and "we were
  wrong" can be told apart.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

OPEN = {"missing", "needs_human", "conflict"}
log = logging.getLogger(__name__)


@dataclass
class Score:
    name: str
    value: float
    data_type: Literal["NUMERIC", "BOOLEAN"] = "NUMERIC"
    comment: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def safe_scores(fn: Callable[..., list[Score]], *args: Any) -> list[Score]:
    """Run a score function; a bug in it is logged and gives no scores, never a failed visit or refine."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001 - scoring is a side channel, the finished run must stand
        log.warning("online scores skipped (%s: %s)", type(e).__name__, e)
        return []


def visit_scores(run: dict, filled: dict) -> list[Score]:
    """The P0 signals of one pipeline run (run.json and the FilledChecklist)."""
    grounding = run.get("grounding") or {}
    applies = [a for a in filled.get("items", {}).values()
               if a.get("type") != "Signature" and a.get("status") != "not_applicable"]
    still_open = [a for a in applies if a.get("status") in OPEN]
    gaps = incomplete_sources(run)
    return [
        Score("evidence_dropped", float(grounding.get("evidenceDropped", 0)),
              comment=f"{grounding.get('evidenceChecked', 0)} pieces of evidence checked"),
        Score("answers_removed", float(grounding.get("answersRemoved", 0))),
        Score("contract_errors", float(len(run.get("contractErrors") or [])),
              comment="; ".join(run.get("contractErrors") or [])[:500] or None),
        Score("items_open_share", round(len(still_open) / len(applies), 4) if applies else 0.0,
              comment=f"{len(still_open)} of {len(applies)} applicable items open (signatures left out)",
              metadata={"open": len(still_open), "applicable": len(applies)}),
        Score("sources_incomplete", 1.0 if gaps else 0.0, "BOOLEAN", comment="; ".join(gaps) or None),
    ]


def incomplete_sources(run: dict) -> list[str]:
    """Why the visit was read only in part, or [] when every source given was analysed."""
    gaps = []
    for stage in run.get("stages") or []:
        if stage.get("stage") == "transcript_facts" and stage.get("errors"):
            gaps.append(f"transcript: {stage.get('completedWindows', 0)} of {stage.get('windows', '?')} windows read")
    failed = (run.get("photoFacts") or {}).get("failed") or []
    if failed:
        gaps.append(f"photo facts failed on {len(failed)} photo(s)")
    model_failed = (run.get("photos") or {}).get("modelFailed") or []
    if model_failed:
        gaps.append(f"triage failed on {len(model_failed)} photo(s)")
    notes = [n for n in run.get("voiceNotes") or [] if n.get("status") != "ready"]
    if notes:
        gaps.append(f"{len(notes)} voice note(s) not transcribed")
    return gaps


def answer_key(answer: dict | None) -> tuple[str | None, str]:
    """What the planner sees of an answer: status and value. Labels follow from the part ids, so they are left out."""
    if not answer:
        return None, "null"
    value = {k: v for k, v in (answer.get("value") or {}).items() if k != "labels"}
    if isinstance(value.get("partIds"), list):
        value["partIds"] = sorted(value["partIds"])
    if isinstance(value.get("text"), str):
        value["text"] = " ".join(value["text"].split())
    if isinstance(value.get("slots"), dict):
        value["slots"] = {k: sorted(v) for k, v in value["slots"].items() if v}
    return answer.get("status"), json.dumps(value or None, sort_keys=True, ensure_ascii=False)


def correction_scores(computed: dict[str, dict], earlier_edits: set[str], planner: dict[str, dict],
                      edited: list[str], items: dict[str, dict]) -> list[Score]:
    """P1: one `answer_corrected` per item the planner edits for the first time in this refine. `computed` holds the
    pipeline's answers, `earlier_edits` the items the planner had already set before (their re-edits are the planner
    changing their own mind, not a signal about the pipeline), `planner` the planner's answers after this refine."""
    out, seen = [], set()
    for item_id in edited:
        if item_id in seen or item_id in earlier_edits or item_id not in planner:
            continue
        seen.add(item_id)
        before, after = computed.get(item_id), planner[item_id]
        changed = answer_key(before) != answer_key(after)
        item = items.get(item_id, {})
        before_status = (before or {}).get("status")
        out.append(Score(
            "answer_corrected", 1.0 if changed else 0.0, "BOOLEAN",
            comment=f"{item.get('title', item_id)}: {before_status or 'no answer'} -> {after.get('status')}"
                    + ("" if changed else " (kept our answer)"),
            metadata={"itemId": item_id, "itemType": item.get("type"), "before": before_status,
                      "after": after.get("status")}))
    return out
