"""Re-check required photo slots against the resolved facts (task C4, DECISIONS 2026-12-12).

Slot assignment (stage 3) runs before the photo and transcript facts are known, so a required slot for a system the
house does not have ("Photos of the solar thermal system" at a house without one) is reported missing. Here, after
the facts are in, a required `missing` slot becomes a **suggested** `not_applicable` when every category it asks for
names a presence topic (`presenceTopic` in contracts/photo_categories.json) and that topic's claim is resolved False
and undisputed. The claim's facts become the slot's evidence, so the missing-photo flag and follow-up disappear.
When no source other than photos says so ("not seen on 2 roof photos"), a follow-up asks the consultant to confirm.

Code only; reads the Fact Store, never writes it. Nothing here knows a checklist id.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from copilot.answering.evidence import fact_evidence
from copilot.fusion import FactStore
from copilot.photos.slots import SlotResult
from copilot.photos.taxonomy import load_categories, presence_topics


@dataclass
class Recheck:
    results: list[SlotResult]
    followups: list[dict] = field(default_factory=list)
    not_applicable: list[str] = field(default_factory=list)
    """Part ids turned into suggested not_applicable."""


def recheck_slots(results: list[SlotResult], store: FactStore) -> Recheck:
    """A copy of the slot results with required missing slots for absent systems set to suggested not_applicable."""
    out = Recheck(copy.deepcopy(results))
    topics_of = presence_topics()
    titles = {c.id: c.title for c in load_categories()}
    for r in out.results:
        cats = r.slot.categories
        if not r.slot.required or r.status != "missing" or r.placements or r.unusable:
            continue
        if not cats or not all(c in topics_of for c in cats):
            continue
        claims = []
        for cat in cats:
            topic = store.catalog.get(topics_of[cat])
            claim = store.claim(topic.default_entity(), topic.key) if topic is not None else None
            if claim is None or claim.status != "resolved" or claim.value is not False or claim.cross_source_disagreement:
                break
            claims.append(claim)
        else:
            what = " or ".join(titles.get(c, c).lower() for c in cats)
            fact_ids = [fid for c in claims for fid in c.fact_ids]
            facts = [f for f in (store.fact(fid) for fid in fact_ids) if f is not None]
            r.status = "not_applicable"
            r.notes = [f"Suggested not applicable: the facts say there is no {what}. Confirm."]
            r.evidence = fact_evidence(store, fact_ids)
            out.not_applicable.append(r.slot.part_id)
            if all(f.source == "photo" for f in facts):
                photos = {e.file for f in facts for e in f.evidence if e.file}
                n = len(photos)
                out.followups.append({"itemIds": [r.slot.item_id], "audience": "consultant",
                                      "question": f"Confirm there is no {what} (not seen on {n} photo{'s' if n != 1 else ''})."})
    return out
