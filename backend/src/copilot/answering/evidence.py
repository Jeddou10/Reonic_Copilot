"""Output evidence (contracts/filled_checklist.schema.json) from the facts behind an answer (task C4).

Fact evidence was verified when the fact was written (quotes verbatim, files of this visit); the grounding verifier
(stage 8) checks it again. OCR evidence is shown as photo evidence; a photo gets a note with what it showed.
"""
from __future__ import annotations

from collections.abc import Iterable

from copilot.answering.render import label, value_text
from copilot.fusion import FactStore

MAX_EVIDENCE = 8


def fact_evidence(store: FactStore, fact_ids: Iterable[str], limit: int | None = MAX_EVIDENCE) -> list[dict]:
    """Evidence entries of the given facts, in order, without duplicates. Rejected facts give nothing.
    `limit=None`: every entry (unsure parts must always be cited)."""
    out: list[dict] = []
    for fid in dict.fromkeys(fact_ids):
        f = store.fact(fid)
        if f is None or f.status == "rejected":
            continue
        topic = store.catalog.get(f.topic)
        for ev in f.evidence:
            e = ev.dump()
            if e.get("type") == "ocr":
                e["type"] = "photo"
            if e.get("type") == "photo" and not e.get("note"):
                seen = "not seen" if f.kind == "absent_observed" and f.value in (None, False) else value_text(topic, f.value)
                e["note"] = f"{label(f.topic)}: {seen}"
            if e not in out:
                out.append(e)
    return out if limit is None else out[:limit]
