"""Re-check required photo slots against the resolved facts (task C4, DECISIONS 2026-12-12).

Slot assignment (stage 3) runs before the photo and transcript facts are known, so a required slot for a system the
house does not have ("Photos of the solar thermal system" at a house without one) is reported missing. Here, after
the facts are in, a required `missing` slot becomes `not_applicable` only when someone **said** there is no such
system and nothing points the other way. For each category the slot asks for (its `presenceTopic` in
contracts/photo_categories.json), all of these must hold:

(a) a non-photo fact supports False: the planner (`user`), or a talk fact of kind stated, measured or observed;
(b) every claim of the topic, on every entity, is resolved False, undisputed and with nothing in `opposing`
    (a blurry photo that shows the system, a garage system, a hedge all keep the slot);
(c) no talk fact on the topic waits for its speaker to be mapped.

Photos that did not see the system never make a slot not applicable: a photo shows only its frame. Then the slot
stays missing (flag and follow-up stay) with a note asking to confirm. Code only; reads the Fact Store, never writes
it. Nothing here knows a checklist id.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

from copilot.answering.evidence import fact_evidence
from copilot.answering.render import label
from copilot.fusion import Claim, FactStore
from copilot.fusion.resolve import waits_for_speaker
from copilot.photos.slots import SlotResult
from copilot.photos.taxonomy import presence_topics

STRONG_TALK = {"stated", "measured", "observed"}
"""Talk fact kinds that may say "there is none"; estimated and hedged ones may not."""


@dataclass
class Recheck:
    results: list[SlotResult]
    not_applicable: list[str] = field(default_factory=list)
    """Part ids turned into not_applicable."""


@dataclass
class _Absence:
    claims: list[Claim]
    by_user: bool
    said: bool
    """(a) and (b) and (c) hold: someone said there is none, nothing points the other way."""
    not_seen: list[str]
    """Photo files that did not see the system (for the note on a slot that stays missing)."""


def _absence(store: FactStore, topic: str) -> _Absence | None:
    claims = store.claims(topic=topic)
    if not claims:
        return None
    facts = [f for c in claims for f in (store.fact(fid) for fid in c.fact_ids) if f is not None]
    not_seen = sorted({e.file for f in facts if f.source == "photo" and f.kind == "absent_observed"
                       for e in f.evidence if e.file})
    settled = all(c.status == "resolved" and c.value is False and not c.cross_source_disagreement and not c.opposing
                  for c in claims)
    waiting = any(f.topic == topic and f.status == "active" and waits_for_speaker(f) for f in store.facts.values())
    users = [f for f in facts if f.source == "user" and f.value is False]
    talk = [f for f in facts if f.source == "talk" and f.kind in STRONG_TALK and f.value is False]
    return _Absence(claims, bool(users), settled and not waiting and bool(users or talk), not_seen)


def recheck_slots(results: list[SlotResult], store: FactStore) -> Recheck:
    """A copy of the slot results where required missing slots for a system someone said is not there are
    `not_applicable`, with the facts as evidence. The input is not changed (Refine reuses it)."""
    out = Recheck(copy.deepcopy(results))
    topics_of = presence_topics()
    for r in out.results:
        cats = r.slot.categories
        if not r.slot.required or r.status != "missing" or r.placements or r.unusable:
            continue
        if not cats or not all(c in topics_of for c in cats):
            continue
        found = [_absence(store, topics_of[c]) for c in cats]
        what = " or ".join(label(topics_of[c]) + " system" for c in cats)
        if all(a is not None and a.said for a in found):
            r.status = "not_applicable"
            r.evidence = fact_evidence(store, [fid for a in found for c in a.claims for fid in c.fact_ids])
            r.notes = ([f"Not applicable: the planner said there is no {what}."] if all(a.by_user for a in found)
                       else [f"Suggested not applicable: the conversation says there is no {what}. Confirm."])
            out.not_applicable.append(r.slot.part_id)
            continue
        files = sorted({f for a in found if a is not None for f in a.not_seen})
        if files:
            n = len(files)
            r.notes = [*r.notes, f"Not seen on {n} photo{'s' if n != 1 else ''}; confirm whether there is a {what}."]
    return out
