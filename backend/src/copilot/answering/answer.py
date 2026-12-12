"""Stage 7, Item Answerer (task C4): Radio, Checkbox and Freetext answers from the Fact Store. Code only.

Every answer starts from the item's draft (`ItemTopicMap.draft`: declined product, `onlyIf`, claim statuses, option
ids). This stage adds what the output contract needs and the draft does not have:
- **value**: option ids with their labels, or Freetext written from the claim values (copilot.answering.render; no
  model words it, DECISIONS 2026-12-12);
- **evidence** from the facts behind the answer (copilot.answering.evidence);
- **conflicts with both sides** (AGENTS rule 3): `sides_for` groups the claim's facts; the stronger side is the
  suggested value, every other side is an `alternative`, and a tie has value null and at least two alternatives;
  the top-level evidence lists both sides; the note is the resolver's explanation;
- **explicit unknown**: `missing` with a note on who could answer it, once every source that could answer the item
  was analysed. Otherwise (no transcript facts in a cache-only run) it is `needs_human` with that reason, never
  `missing`; an item no topic covers (another checklist's own wording) is `needs_human` too. No item is dropped.
- unsure parts of a catch-all Freetext item are written "not confirmed", cited, and asked as a follow-up;
- an answer that rests only on photos that did not see something ("no PV on these photos") is `needs_human`.

The grounding verifier (stage 8) checks every answer afterwards; checklist assembly (stage 9) applies conditions.
Nothing here knows an item id, option text or answer of any checklist.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from copilot.answering.evidence import fact_evidence
from copilot.answering.render import is_fragment, label, plain, sentence, value_text
from copilot.fusion import Claim, FactStore
from copilot.fusion.items import ItemDraft, ItemTopicMap, is_disputed, sides_for, value_key
from copilot.fusion.models import ItemTopicLink

FILLABLE = ("Radio", "Checkbox", "Freetext")
DEFAULT_CONFIDENCE = 0.7


@dataclass
class AnswerReport:
    statuses: Counter = field(default_factory=Counter)
    left_out: list[dict[str, str]] = field(default_factory=list)
    """{itemId, reason}: items with no topic link, or whose sources were not analysed in this run. They are still
    answered (`needs_human` with the reason); this list says why."""

    def summary(self) -> dict[str, Any]:
        return {"answered": sum(self.statuses.values()), **{k: self.statuses[k] for k in sorted(self.statuses)},
                "leftOut": len(self.left_out)}


@dataclass
class AnswerResult:
    answers: list[dict]
    followups: list[dict]
    report: AnswerReport


def answer_items(items: list[dict], item_map: ItemTopicMap, store: FactStore,
                 analysed: Iterable[str] | None = None) -> AnswerResult:
    """ItemAnswers for the Radio, Checkbox and Freetext items of a flattened checklist (contract shape).

    `analysed`: the sources whose facts this run extracted ('photo', 'talk'); planner edits ('user') always count."""
    looked = set(analysed or ()) | {"user"}
    report = AnswerReport()
    answers: list[dict] = []
    followups: list[dict] = []
    for item in items:
        if item.get("type") not in FILLABLE:
            continue
        link = item_map.get(item["id"])
        draft = item_map.draft(store, item["id"])
        # an item this run cannot answer still gets an honest status: needs_human with the reason, never dropped
        if draft is None or (link is None and draft.status != "not_applicable"):
            report.left_out.append({"itemId": item["id"], "reason": "no topic covers this item"})
            answers.append(unanswerable(item, UNLINKED_NOTE))
            report.statuses["needs_human"] += 1
            continue
        if draft.status == "missing" and link is not None and not _sources_looked(link, store, looked):
            report.left_out.append({"itemId": item["id"], "reason": "its sources were not analysed in this run"})
            answers.append(unanswerable(item, _not_looked_note(link, store, looked)))
            report.statuses["needs_human"] += 1
            continue
        answer, asks = answer_one(item, link, draft, store, looked)
        report.statuses[answer["status"]] += 1
        answers.append(answer)
        followups += asks
    return AnswerResult(answers, followups, report)


def _link_topics(link: ItemTopicLink, store: FactStore) -> list:
    return [store.catalog.get(t) for t in [*link.topics, *([link.only_if.topic] if link.only_if else [])]]


def _sources_looked(link: ItemTopicLink, store: FactStore, looked: set[str]) -> bool:
    # explicit unknown only when every source that could answer the item was looked at
    return all(set(t.sources) <= looked for t in _link_topics(link, store) if t is not None)


UNLINKED_NOTE = ("The copilot cannot read this question from the photos or the conversation (no known topic matches "
                 "it), so it was not answered; please answer it.")
SOURCE_NAMES = {"talk": "the conversation", "photo": "the photos", "document": "the documents"}


def _not_looked_note(link: ItemTopicLink, store: FactStore, looked: set[str]) -> str:
    unread = sorted({s for t in _link_topics(link, store) if t is not None for s in t.sources} - looked)
    names = " and ".join(SOURCE_NAMES.get(s, s) for s in unread) or "its sources"
    return f"Not known yet: {names} {'were' if len(unread) > 1 else 'was'} not analysed in this run; please check it."


def unanswerable(item: dict, note: str) -> dict:
    """The explicit unknown for an item no source of this run can answer: `needs_human`, no value, the reason.
    Not `missing`: nobody looked for it, so "not found" would claim more than we know."""
    return {"itemId": item["id"], "type": item["type"], "status": "needs_human", "value": None, "confidence": None,
            "evidence": [], "note": note, "history": []}


# ------------------------------------------------------------------------------------------------ one item

def answer_one(item: dict, link: ItemTopicLink | None, draft: ItemDraft, store: FactStore,
               looked: set[str] | None = None) -> tuple[dict, list[dict]]:
    """(ItemAnswer, follow-ups) for one item from its draft. `looked`: the sources analysed in this run (None: all)."""
    answer: dict[str, Any] = {"itemId": item["id"], "type": item["type"], "status": draft.status, "value": None,
                              "confidence": None, "evidence": [], "note": draft.note, "history": []}
    asks: list[dict] = []
    if draft.status == "filled":
        _filled(answer, item, link, draft, store, asks, looked)
    elif draft.status == "conflict":
        _conflict(answer, item, link, draft, store)
    elif draft.status == "needs_human":
        _needs_human(answer, draft, store)
    elif draft.status == "not_applicable":
        answer["evidence"] = fact_evidence(store, draft.fact_ids)
    else:  # missing: the explicit unknown
        answer["note"] = _missing_note(link, store, draft.note)
    return answer, asks


def _labels(item: dict, part_ids: list[str]) -> list[str]:
    parts = {p["id"]: p for p in item.get("parts") or []}
    return [parts[p].get("text") or parts[p].get("title") or "" for p in part_ids if p in parts]


def _confidence(claims: list[Claim]) -> float:
    values = [c.confidence for c in claims if c.status == "resolved" and c.confidence is not None]
    return round(min(values), 3) if values else DEFAULT_CONFIDENCE


def only_not_seen(store: FactStore, claims: list[Claim]) -> list[str]:
    """Photo files, when every settled claim rests only on photos that did not see the thing (`absent_observed`).
    A photo shows only its frame: "no PV seen on two roof photos" is not "the house has no PV" (a balcony kit, the
    other roof face). Such an answer is never filled; a person confirms it."""
    known = [c for c in claims if c.status == "resolved"]
    files: list[str] = []
    for c in known:
        facts = [store.fact(fid) for fid in c.fact_ids]
        if not facts or any(f is None or f.kind != "absent_observed" for f in facts):
            return []
        files += [e.file for f in facts for e in f.evidence if e.file and e.file not in files]
    return files


def _not_seen_note(files: list[str]) -> str:
    return f"Not seen on {len(files)} photo{'s' if len(files) > 1 else ''}; a photo shows only part of the house."


def _filled(answer: dict, item: dict, link: ItemTopicLink | None, draft: ItemDraft, store: FactStore,
            asks: list[dict], looked: set[str] | None = None) -> None:
    unseen = only_not_seen(store, draft.claims)
    if unseen:
        answer.update(status="needs_human", value=None, evidence=fact_evidence(store, draft.fact_ids),
                      note=_not_seen_note(unseen) + " Please confirm.")
        return
    if (item["type"] == "Checkbox" and looked is not None and link is not None
            and not _sources_looked(link, store, looked)):
        # ticks from photos alone look complete: an unticked option reads as "no" although nobody was asked
        seen = ", ".join(_labels(item, draft.part_ids)) or "nothing"
        answer.update(status="needs_human", value=None, evidence=fact_evidence(store, draft.fact_ids),
                      note=f"Seen on photos: {seen}; not yet confirmed in the conversation. Please confirm the other "
                           "options.")
        return
    unsure_ids = [fid for u in draft.unsure for fid in u.get("factIds", [])]
    evidence = fact_evidence(store, draft.fact_ids)
    # unsure parts are always cited, whatever the cap on the rest
    answer["evidence"] = evidence + [e for e in fact_evidence(store, unsure_ids, limit=None) if e not in evidence]
    answer["confidence"] = _confidence(draft.claims)
    if item["type"] == "Freetext":
        claims, aside = set_aside_fragments(store, draft.claims)
        answer["value"] = {"text": freetext(store, claims, draft.unsure)}
        if aside:
            extra = "Left out of the text, it only reads with the turn it answers: " + "; ".join(aside) + "."
            answer["note"] = f"{answer['note']} {extra}" if answer.get("note") else extra
        for u in draft.unsure:
            asks.append({"itemIds": [item["id"]], "audience": "consultant",
                         "question": f"Please confirm the {label(u['topic'])}: {_unsure_value(store, u)} (not confirmed)."})
        return
    if item["type"] == "Radio" and len(draft.part_ids) > 1:
        answer.update(status="needs_human", value=None, confidence=None,
                      note=f"Several values ({', '.join(_labels(item, draft.part_ids))}) for a single-choice item: please decide.")
        return
    answer["value"] = {"partIds": list(draft.part_ids), "labels": _labels(item, draft.part_ids)}
    named = sorted({_entity_name(store, c.entity) for c in draft.claims if not c.entity.endswith(":main")})
    if item["type"] == "Radio" and named:
        # the value was given for a named object ("side passage"): the planner checks it is the planned one
        where = f"Given for the {', '.join(named)}; confirm it is the planned spot."
        answer["note"] = f"{answer['note']} {where}" if answer.get("note") else where


def set_aside_fragments(store: FactStore, claims: list[Claim]) -> tuple[list[Claim], list[str]]:
    """(claims for the text, notes). A quoted text that ends in a bare number ("I'd hoped for forty", a reply to
    "we're at around sixty-two thousand") says nothing on its own: it leaves the text and goes to the note with the
    turn it answers, so nothing is dropped. Kept in the text when it is all the item has."""
    kept: list[Claim] = []
    aside: list[str] = []
    for c in claims:
        topic = store.catalog.get(c.topic)
        values = c.value if isinstance(c.value, list) else [c.value]
        if topic is None or topic.value_type != "text" or c.status != "resolved":
            kept.append(c)
            continue
        frags = [v for v in values if isinstance(v, str) and is_fragment(v)]
        rest = [v for v in values if v not in frags]
        if not frags:
            kept.append(c)
            continue
        for v in frags:
            aside.append(_with_context(store, c, v))
        if rest:
            kept.append(c.model_copy(update={"value": rest if isinstance(c.value, list) else rest[0]}))
    if aside and not any(c.value not in (None, "", []) for c in kept if c.status == "resolved"):
        return claims, []  # nothing else to say: the fragment stays, cited
    return kept, aside


def _with_context(store: FactStore, claim: Claim, value: str) -> str:
    for fid in claim.fact_ids:
        f = store.fact(fid)
        if f is not None and f.value == value and f.evidence:
            ev = f.evidence[0]
            quote = f'"{(ev.quote or value).strip()}"'
            note = (ev.note or "").split(": ", 1)
            return f"{quote} (reply to: \"{note[1].strip()}\")" if ev.note and len(note) == 2 else quote
    return f'"{value}"'


def _entity_name(store: FactStore, entity: str) -> str:
    ent = store.entities.get(entity)
    return (ent.label if ent is not None and ent.label else entity.split(":", 1)[-1]).replace("_", " ")


def freetext(store: FactStore, claims: list[Claim], unsure: list[dict] | None = None) -> str:
    """Freetext from resolved claims: the value alone for one topic, 'label: value' pieces for several topics, the
    entity name for several objects ('main: 1ESY…; attic: 1EMH…'). Unsure parts end the text as 'not confirmed'."""
    known = _lowest_points(store, [c for c in claims if c.status == "resolved" and c.value not in (None, "", [])])
    many_topics = len({c.topic for c in known}) > 1 or bool(unsure)
    entities: dict[str, set[str]] = {}
    for c in known:
        entities.setdefault(c.topic, set()).add(c.entity)
    pieces = []
    for c in known:
        text = value_text(store.catalog.get(c.topic), c.value).rstrip(".")
        # the object's name where one topic has several objects ('main: 1ESY…; attic: 1EMH…') or where the value
        # comes from a named point ('passage width: 71 cm at the boiler room door')
        named = len(entities[c.topic]) > 1
        prefix = " ".join(p for p in ((_entity_name(store, c.entity) if named else ""),
                                      (label(c.topic) if many_topics else "")) if p)
        if not named and not c.entity.endswith(":main") and _is_min(store, c.topic):
            text = f"{text} ({_entity_name(store, c.entity)})"
        pieces.append(f"{prefix}: {text}" if prefix else text)
    text = "; ".join(pieces)
    if unsure:
        extra = "; ".join(f"{label(u['topic'])} {_unsure_value(store, u)}" for u in unsure)
        text = f"{text}. Not confirmed: {extra}." if text else f"Not confirmed: {extra}."
    return sentence(text)


def _is_min(store: FactStore, topic_key: str) -> bool:
    topic = store.catalog.get(topic_key)
    return topic is not None and topic.aggregate == "min"


def _lowest_points(store: FactStore, claims: list[Claim]) -> list[Claim]:
    """On `aggregate: min` topics (the narrowest passage) several measured points (the beam, the boiler-room door)
    answer with the lowest one only, as the resolver does within one entity."""
    lowest: dict[str, Claim] = {}
    for c in claims:
        if _is_min(store, c.topic) and isinstance(c.value, (int, float)):
            best = lowest.get(c.topic)
            if best is None or c.value < best.value:
                lowest[c.topic] = c
    return [c for c in claims if c.topic not in lowest or lowest[c.topic] is c]


def _unsure_value(store: FactStore, u: dict) -> str:
    topic = store.catalog.get(u["topic"])
    if u.get("value") not in (None, "", []):
        return value_text(topic, u["value"])
    return " or ".join(value_text(topic, v) for v in u.get("candidates") or []) or "unclear"


# ------------------------------------------------------------------------------------------------ conflicts

def _side_value(item: dict, link: ItemTopicLink | None, store: FactStore, topic_key: str,
                value: Any) -> tuple[list[Any], list[str]]:
    """(values shown, option ids) for one side: option labels when the value maps to options, else the value as text."""
    topic = store.catalog.get(topic_key)
    values = value if isinstance(value, list) else [value]
    part_ids: list[str] = []
    if link is not None and link.value_map:
        for v in values:
            key = value_key(topic, v, link.value_map)
            part = link.value_map.get(key) if key is not None else None
            if part and part not in part_ids:
                part_ids.append(part)
    shown = _labels(item, part_ids) if part_ids else [value_text(topic, v) for v in values]
    return shown, part_ids


def _conflict(answer: dict, item: dict, link: ItemTopicLink | None, draft: ItemDraft, store: FactStore) -> None:
    """Both sides: the suggested value (when one side is stronger) and every other side as an alternative."""
    disputed = [c for c in draft.claims if c.status == "conflict" or is_disputed(c)]
    winners = [c for c in draft.claims if c.status == "resolved"]
    # a side that only did not see the thing never wins: no value is preselected, every side is an alternative
    unseen = only_not_seen(store, [c for c in disputed if c.status == "resolved"]) if draft.suggested else []
    winner_ids = [fid for c in draft.claims if c not in disputed for fid in c.fact_ids]
    alternatives: list[dict] = []
    for claim in disputed:
        sides = sides_for(store, claim)
        others = [s for s in sides if s["role"] != "suggested"]
        if unseen or (not others and is_disputed(claim)):  # also a multi-valued union: every source's values are a side
            others = sides
        winner_ids += [fid for s in sides if s["role"] == "suggested" and s not in others for fid in s["factIds"]]
        for s in others:
            shown, part_ids = _side_value(item, link, store, claim.topic, s["value"])
            alt: dict[str, Any] = {"source": s["source"], "value": shown,
                                   "evidence": fact_evidence(store, s["factIds"])}
            if part_ids:
                alt["partIds"] = part_ids
            alternatives.append(alt)
    evidence = fact_evidence(store, winner_ids)  # both sides at the top level (AGENTS rule 3)
    answer["evidence"] = evidence + [e for a in alternatives for e in a["evidence"] if e not in evidence]
    notes = [sentence(plain(store.catalog.get(c.topic), c.explanation)) for c in disputed if c.explanation]
    if unseen:
        notes.append(_not_seen_note(unseen) + " Please decide.")
    answer["note"] = " ".join(dict.fromkeys(notes)) or draft.note or "Sources disagree; please decide."
    if len(alternatives) < (1 if draft.suggested and not unseen else 2):
        # nothing verifiable on the other side: a person decides, the conflict is not shown as settled
        answer.update(status="needs_human", value=None, note=answer["note"] + " The other side could not be shown.")
        return
    answer["alternatives"] = alternatives
    if not draft.suggested or unseen:
        return  # a tie, or a winner that only did not see it: no value, every side is an alternative
    answer["confidence"] = _confidence(winners)
    if item["type"] == "Freetext":
        answer["value"] = {"text": freetext(store, winners)} if winners else None
    elif item["type"] == "Radio" and len(draft.part_ids) != 1:
        answer["value"] = None
    elif draft.part_ids:
        answer["value"] = {"partIds": list(draft.part_ids), "labels": _labels(item, draft.part_ids)}


# ------------------------------------------------------------------------------------------------ unsure, unknown

def _needs_human(answer: dict, draft: ItemDraft, store: FactStore) -> None:
    """No value (a tick cannot say "maybe"): what was seen goes into the note, its facts into the evidence."""
    ids = [fid for c in draft.claims for fid in (*c.fact_ids, *c.opposing)]
    answer["evidence"] = fact_evidence(store, ids)
    seen = []
    for c in draft.claims:
        if c.status == "unknown":
            continue
        topic = store.catalog.get(c.topic)
        vals = [v for v in [c.value, *(c.candidates or [])] if v not in (None, "", [])]
        if vals:
            seen.append(f"{label(c.topic)}: {' or '.join(dict.fromkeys(value_text(topic, v) for v in vals))}")
    parts = [draft.note] if draft.note else []
    if seen:
        parts.append("Seen: " + "; ".join(seen) + ".")
    answer["note"] = " ".join(parts) or "The evidence is not strong enough; please confirm."


WHO = {"inspector": "a photo may show it", "transcript": "the conversation may mention it",
       "consultant": "ask the consultant", "homeowner": "ask the homeowner", "planner": "the planner decides"}


def _missing_note(link: ItemTopicLink | None, store: FactStore, note: str | None) -> str:
    topics = set(link.topics) if link is not None else set()
    targets = [q.target for q in store.open_questions() if q.topic in topics]
    text = "Not found in the photos or the conversation."
    if targets:
        text += f" Next: {WHO.get(targets[0], targets[0])}."
    return f"{note} {text}" if note else text
