"""Checklist engine and assembly (task A2). Code only: reads the checklist at runtime, never hardcoded ids.

- **Index:** blocks, segments and items in document order, with each element's `conditionalAction`
  (data/raw/checklist/checklist.types.ts).
- **Visibility:** a `show`/`hide` condition on an earlier Radio or Checkbox part (Image parts count too: filled when
  they hold an upload) is evaluated in document order. A hidden block hides its segments and items; a hidden item's
  parts count as not filled, which can cascade. A condition is decided only when its item has a final answer:
  `filled` gives the checked parts; `missing`, `not_applicable` or hidden mean nothing is checked. An item without an
  answer, or `needs_human` / `conflict`, leaves the condition undecided: nothing is hidden or shown on a guess.
- **Assembly:** hidden items become `not_applicable` (value null, a note naming the condition), and flags and
  follow-ups that only concern hidden items are dropped. Signature items are always `needs_human` with value null
  (OUTPUT_CONTRACT: given by a person on the device). A required item that is `missing` gets a follow-up when it has
  none. Items are returned in document order.
- **Progress:** per segment, the required tasks (Radio/Freetext/Signature item, Checkbox/Image required part) that
  are done; a segment is complete when all of its visible required tasks are done (types.ts: "completed as a whole").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

FILLABLE = ("Radio", "Checkbox", "Freetext", "Image")
"""Item types that carry an answer (Signature is signed on the device; Title and Description are text)."""
FINAL_EMPTY = {"missing", "not_applicable"}
"""Answer statuses that mean "nothing checked here" for a condition."""


@dataclass
class Node:
    kind: str  # block | segment | item
    name: str
    condition: dict | None
    item: dict | None = None
    children: list[Node] = field(default_factory=list)


def index(checklist: dict) -> list[Node]:
    """Blocks -> segments -> items, in display order, with their conditionalAction."""
    blocks = []
    for b in checklist.get("blocks", []):
        bn = Node("block", b.get("name", ""), b.get("conditionalAction"))
        for s in b.get("segments", []):
            sn = Node("segment", s.get("name", ""), s.get("conditionalAction"))
            sn.children = [Node("item", i.get("title") or i.get("type", ""), i.get("conditionalAction"), item=i)
                           for i in s.get("items", [])]
            bn.children.append(sn)
        blocks.append(bn)
    return blocks


def _plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


# ------------------------------------------------------------------------------------------------ visibility

def _part_state(answer: dict | None, part_id: str, hidden: bool) -> bool | None:
    """Is the part filled? None when it cannot be decided yet."""
    if hidden:
        return False
    if answer is None:
        return None
    status, value = answer.get("status"), answer.get("value") or {}
    if status == "missing" and "slots" in value:  # an Image item is missing when one required part is empty
        return bool((value.get("slots") or {}).get(part_id))
    if status in FINAL_EMPTY:
        return False
    if status != "filled":
        return None
    if "partIds" in value:
        return part_id in (value.get("partIds") or [])
    if "slots" in value:
        return bool((value.get("slots") or {}).get(part_id))
    return None


def _decide(condition: dict | None, answers: dict[str, dict], hidden_items: set[str],
            undecided_items: set[str] = frozenset()) -> tuple[bool | None, str]:
    """(visible, reason). visible is None when the condition cannot be decided yet. A controller whose own visibility
    is undecided may still turn out hidden (its parts then count as not filled), so "filled" on it is not final."""
    if not condition:
        return True, ""
    c = condition.get("condition") or {}
    if c.get("type") != "partFilled":
        return None, f"unknown condition type {c.get('type')!r}"
    state = _part_state(answers.get(c.get("itemId")), c.get("partId"), c.get("itemId") in hidden_items)
    if state is None:
        return None, "depends on an item that is not answered yet"
    if state and c.get("itemId") in undecided_items:
        return None, f"depends on item {c.get('itemId')}, whose own condition is not decided yet"
    holds = state == bool(c.get("filled"))
    visible = holds if condition.get("action") == "show" else not holds
    return visible, f"{condition.get('action')} condition on item {c.get('itemId')} {'holds' if holds else 'does not hold'}"


@dataclass
class Visibility:
    hidden: dict[str, str] = field(default_factory=dict)
    """Item id -> why it is hidden."""
    undecided: dict[str, str] = field(default_factory=dict)
    """Item id -> why its visibility is not known yet."""


def visibility(blocks: list[Node], answers: dict[str, dict]) -> Visibility:
    vis = Visibility()
    for b in blocks:
        b_vis, b_why = _decide(b.condition, answers, set(vis.hidden), set(vis.undecided))
        for s in b.children:
            s_vis, s_why = (False, b_why) if b_vis is False else _decide(s.condition, answers, set(vis.hidden), set(vis.undecided))
            for n in s.children:
                iid = n.item["id"]
                if b_vis is False or s_vis is False:
                    vis.hidden[iid] = (f"its block is hidden ({b_why})" if b_vis is False else f"its segment is hidden ({s_why})")
                    continue
                i_vis, i_why = _decide(n.condition, answers, set(vis.hidden), set(vis.undecided))
                if i_vis is False:
                    vis.hidden[iid] = i_why
                elif None in (b_vis, s_vis, i_vis):
                    vis.undecided[iid] = (i_why if i_vis is None else s_why if s_vis is None else b_why)
    return vis


# ------------------------------------------------------------------------------------------------ required tasks

def tasks(item: dict) -> list[str]:
    """Required task keys of an item: the item itself (Radio, Freetext, Signature) or each required part."""
    kind = item.get("type")
    if kind in ("Radio", "Freetext", "Signature"):
        return [item["id"]] if item.get("required") else []
    if kind in ("Checkbox", "Image"):
        return [p["id"] for p in item.get("parts", []) if p.get("required")]
    return []


def _done(item: dict, task: str, answer: dict | None) -> bool:
    if answer is None:
        return False
    status, value = answer.get("status"), answer.get("value") or {}
    if status == "not_applicable":
        return True
    if status == "missing" and task != item["id"]:  # parts of a missing Image item may still hold photos
        return bool((value.get("slots") or {}).get(task))
    if status != "filled":
        return False
    if task == item["id"]:
        return True
    return task in (value.get("partIds") or []) or bool((value.get("slots") or {}).get(task))


def progress(blocks: list[Node], answers: dict[str, dict], vis: Visibility) -> list[dict]:
    out = []
    for b in blocks:
        for s in b.children:
            req = done = 0
            for n in s.children:
                if n.item["id"] in vis.hidden:
                    continue
                for t in tasks(n.item):
                    req += 1
                    done += _done(n.item, t, answers.get(n.item["id"]))
            if s.children and all(n.item["id"] in vis.hidden for n in s.children):
                continue
            out.append({"block": b.name, "segment": s.name, "requiredTasks": req, "done": done,
                        "complete": done == req})
    return out


# ------------------------------------------------------------------------------------------------ assembly

@dataclass
class Assembly:
    items: dict[str, dict]
    flags: list[dict]
    followups: list[dict]
    visibility: Visibility
    progress: list[dict]
    unanswered: list[str] = field(default_factory=list)
    """Visible fillable items no stage answered; assembly gave them `needs_human` (a safety net, normally empty)."""

    def summary(self) -> dict[str, Any]:
        return {"hidden": len(self.visibility.hidden), "undecided": len(self.visibility.undecided),
                "segments": len(self.progress), "segmentsComplete": sum(p["complete"] for p in self.progress),
                "requiredTasks": sum(p["requiredTasks"] for p in self.progress),
                "requiredDone": sum(p["done"] for p in self.progress), "unanswered": len(self.unanswered)}


def _signature_note(item: dict) -> str:
    who = {"User": "the consultant", "Customer": "the customer"}.get(item.get("signingPersonType", ""), "a person")
    return f"Signed on the device by {who}; never filled from collected data."


def assemble(checklist: dict, answers: list[dict], flags: list[dict], followups: list[dict]) -> Assembly:
    blocks = index(checklist)
    by_id = {a["itemId"]: a for a in answers}
    vis = visibility(blocks, by_id)
    items: dict[str, dict] = {}
    unanswered: list[str] = []
    for b in blocks:
        for s in b.children:
            for n in s.children:
                item, iid = n.item, n.item["id"]
                if iid in vis.hidden and item.get("type") in ("Radio", "Checkbox", "Freetext", "Image", "Signature"):
                    prev = by_id.get(iid)
                    note = f"Hidden by the checklist: {vis.hidden[iid]}."
                    if prev is not None and prev.get("status") not in FINAL_EMPTY:
                        note += f" It was {prev['status']} before the condition was applied."
                    items[iid] = {"itemId": iid, "type": item["type"], "status": "not_applicable", "value": None,
                                  "confidence": None, "evidence": [], "note": note, "history": []}
                elif item.get("type") == "Signature":
                    items[iid] = {"itemId": iid, "type": "Signature", "status": "needs_human", "value": None,
                                  "confidence": None, "evidence": [], "note": _signature_note(item), "history": []}
                elif iid in by_id:
                    items[iid] = by_id[iid]
                elif item.get("type") in FILLABLE:
                    # no stage answered this visible item: never drop it silently, a person answers it
                    why = f" It is shown only if {vis.undecided[iid]}." if iid in vis.undecided else ""
                    items[iid] = {"itemId": iid, "type": item["type"], "status": "needs_human", "value": None,
                                  "confidence": None, "evidence": [], "history": [],
                                  "note": "No source of this visit answered this item; please answer it." + why}
                    unanswered.append(iid)
    for a in answers:  # answers for items the checklist does not know are kept as they were (grounding removes them)
        items.setdefault(a["itemId"], a)

    hidden = set(vis.hidden)
    def concerns_visible(entry: dict) -> bool:
        ids = entry.get("itemIds") or []
        return not ids or any(i not in hidden for i in ids)
    flags = [f for f in flags if concerns_visible(f)]
    followups = [q for q in followups if concerns_visible(q)]

    asked = {i for q in followups for i in q.get("itemIds") or []}
    for b in blocks:
        for s in b.children:
            for n in s.children:
                item, iid = n.item, n.item["id"]
                a = items.get(iid)
                if a is None or iid in asked or not tasks(item) or not (a["status"] == "missing" or _unread(a)):
                    continue
                followups.append({"itemIds": [iid], "audience": "consultant",
                                  "question": f"Could you provide: {_plain(item.get('title', '')).rstrip(' ?')}?"})
                asked.add(iid)
    return Assembly(items, flags, followups, vis, progress(blocks, items, vis), unanswered)


def _unread(answer: dict) -> bool:
    """A required item only a person can answer because no source said anything about it: `needs_human` with no
    evidence and no value (not a Signature, which is signed on the device). It gets a follow-up like `missing`."""
    value = answer.get("value") or {}
    empty = not (value.get("partIds") or (value.get("text") or "").strip() or any((value.get("slots") or {}).values()))
    return (answer["status"] == "needs_human" and answer.get("type") != "Signature" and not answer.get("evidence")
            and empty)
