"""Build the item-topic map for any checklist built from the same blocks (docs/FACT_STORE.md, "Any checklist").

Nothing here knows item ids. For every fillable item of a checklist:

1. **Title hints** (`data/catalog/item_topic_hints.json`): a hint whose title matches exactly or closely names the
   topics. Close means a long hint title that starts the item title, or a high string similarity; for another
   checklist's own wording, the one same-type hint whose content words the title contains (copilot.fusion.wording).
2. **Proposer** (optional): for items no hint matches, a callable proposes topics and an option map. In the pipeline it
   is a model call through `copilot.llm`, built with `proposal_prompt`; here it is only an interface.
3. **Options are read from their texts**: Yes/No for true/false, ranges such as "< 5 m" or "20-50 m" for numbers,
   option texts that name an enum value, and the hint's explicit option map where the text does not say it plainly.
4. **Everything is validated in code** (`ItemTopicMap.validate`). An invalid proposal is dropped and reported; the item
   then has no link and stays `missing` rather than being answered from a guess.

Product scope: every item of a block or segment about PV or a heat pump gets a scope topic (`customer.wants_pv`,
`customer.wants_heat_pump`) from the block and segment names, so a declined product suggests `not_applicable`.
Conditional items ("If meters are merged: ...") get their condition from the hint (`onlyIf`), validated like topics.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from copilot.config import settings
from copilot.fusion.items import NOT_FROM_FACTS, ItemTopicMap, value_fits
from copilot.fusion.models import ItemTopicLink
from copilot.fusion.normalize import band_key, norm_enum, norm_text, parse_band
from copilot.fusion.topics import Topic, TopicCatalog, default_catalog
from copilot.fusion.wording import best_match

HINTS_PATH = settings.data_catalog / "item_topic_hints.json"
EXAMPLE_ITEMS_PATH = settings.data_catalog / "checklist_items.json"
FILLABLE_FROM_FACTS = {"Radio", "Checkbox", "Freetext"}
TITLE_SIMILARITY = 0.88
YES = {"yes", "ja", "true"}
NO = {"no", "nein", "false"}

# Which product a block or segment is about, from its name. Product vocabulary, not checklist ids.
SCOPE_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"heat ?pump|\bhp\b|wärmepumpe", re.IGNORECASE), "customer.wants_heat_pump"),
    (re.compile(r"\bpv\b|photovolt|solar (?:power|system|panel)", re.IGNORECASE), "customer.wants_pv"),
]

Proposer = Callable[[dict, TopicCatalog], "dict | None"]
"""Gets a flattened item and the catalog; returns {"topics": [...], "valueMap": {topic value: option text},
"entitySelector": ..., "note": ...} or None. Its output is validated like a hint; it is never trusted."""


@dataclass
class Hint:
    title: str
    topics: list[str]
    entity_selector: str | None = None
    value_map: dict[str, str] = field(default_factory=dict)
    note: str | None = None
    only_if: dict[str, Any] | None = None
    partial_fill: bool = False
    """Catch-all Freetext item: fill from its settled parts (see ItemTopicLink.partialFill)."""
    """Conditional item: {"topic": ..., "equals": ...}; see ItemTopicLink.onlyIf."""


@dataclass
class MapReport:
    exact: list[str] = field(default_factory=list)
    close: list[str] = field(default_factory=list)
    proposed: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    unused_hints: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"exact title: {len(self.exact)}, close title: {len(self.close)}, proposed: {len(self.proposed)}, "
               + f"without topics: {len(self.unmapped)}"]
        out += [f"  close match: {x}" for x in self.close]
        out += [f"  proposed: {x}" for x in self.proposed]
        out += [f"  no topics: {x}" for x in self.unmapped]
        out += [f"  problem: {x}" for x in self.problems]
        return out


# ------------------------------------------------------------------------------------------------- checklist


def flatten_checklist(checklist: dict) -> list[dict]:
    """Items of a raw checklist (checklist.types.ts) in display order, with block, segment and a 'b.s.i' path.
    Same shape as data/catalog/checklist_items.json."""
    items = []
    for bi, block in enumerate(checklist.get("blocks", [])):
        for si, seg in enumerate(block.get("segments", [])):
            for ii, item in enumerate(seg.get("items", [])):
                items.append({
                    "path": f"{bi}.{si}.{ii}", "block": block.get("name", ""), "segment": seg.get("name", ""),
                    "id": item["id"], "type": item["type"], "title": item.get("title", ""),
                    "description": item.get("description", ""), "required": item.get("required"),
                    "parts": item.get("parts", []), "conditionalAction": item.get("conditionalAction"),
                })
    return items


def scope_topic(block: str, segment: str) -> str | None:
    """Product topic of a segment (checked first) or block, from its name; None if it is about no single product."""
    for name in (segment, block):
        hits = {topic for pattern, topic in SCOPE_RULES if pattern.search(name or "")}
        if len(hits) == 1:
            return hits.pop()
    return None


# ------------------------------------------------------------------------------------------------- hints


def load_hints(path: Path = HINTS_PATH) -> list[Hint]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Hint(title=h["title"], topics=h["topics"], entity_selector=h.get("entitySelector"),
                 value_map=h.get("valueMap", {}), note=h.get("note"), only_if=h.get("onlyIf"),
                 partial_fill=bool(h.get("partialFill", False))) for h in data["hints"]]


def _norm_title(s: str) -> str:
    return re.sub(r"[^\w ]+", " ", norm_text(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def match_hint(title: str, hints: list[Hint]) -> tuple[Hint | None, str]:
    """Best hint for an item title: ('exact' | 'close' | 'none'). Short titles must match exactly or almost exactly,
    so 'Meter number' never matches 'Meter location'."""
    t = _norm_title(title)
    for h in hints:
        if _norm_title(h.title) == t:
            return h, "exact"
    best, best_score = None, 0.0
    for h in hints:
        ht = _norm_title(h.title)
        if len(ht) >= 25 and t.startswith(ht):
            return h, "close"
        score = SequenceMatcher(None, ht, t).ratio()
        if score > best_score:
            best, best_score = h, score
    return (best, "close") if best is not None and best_score >= TITLE_SIMILARITY else (None, "none")


def example_types(path: Path = EXAMPLE_ITEMS_PATH) -> dict[str, set[str]]:
    """{normalised title: item types} of the example checklist the hints were written for."""
    out: dict[str, set[str]] = {}
    for item in json.loads(Path(path).read_text(encoding="utf-8")):
        out.setdefault(_norm_title(item.get("title", "")), set()).add(item["type"])
    return out


def match_hint_by_words(item: dict, hints: list[Hint], types: dict[str, set[str]]) -> Hint | None:
    """Fallback for another checklist's wording (copilot.fusion.wording): the one hint whose title's content words the
    item title contains, among hints written for an item of the same type (a Checkbox never takes a Freetext hint)."""
    same_type = [(h.title, h) for h in hints if item["type"] in types.get(_norm_title(h.title), {item["type"]})]
    return best_match(item.get("title", ""), same_type)


# ------------------------------------------------------------------------------------------------- options


def option_value_map(item: dict, topics: list[Topic], explicit: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """{topic value key: part id} for a Radio or Checkbox item, from the option texts. Returns (map, problems).

    The first topic with options answers the item. Explicit entries (value -> option text) come first; then Yes/No,
    number ranges and special values ('As much as possible'), and option texts that name an enum value."""
    parts = item.get("parts", [])
    if item["type"] not in {"Radio", "Checkbox"} or not parts:
        return {}, []
    topic = next((t for t in topics if t.value_type in {"bool", "number", "enum"}), None)
    if topic is None:
        return {}, [f"{item['title']!r}: none of {[t.key for t in topics]} can map options"]
    by_text = {norm_text(p["text"]): p["id"] for p in parts}
    out: dict[str, str] = {}
    problems: list[str] = []
    for key, text in explicit.items():
        pid = by_text.get(norm_text(text))
        if pid is None:  # another checklist's label for the same option: 'Hot water tank' for 'Hot water storage tank'
            pid = best_match(text, [(p["text"], p["id"]) for p in parts], reverse=True)
        if pid is None:
            problems.append(f"{item['title']!r}: option {text!r} not found")
        else:
            out[key] = pid
    for p in parts:
        text = norm_text(p["text"])
        if p["id"] in out.values():
            continue
        key = _auto_key(topic, text)
        if key is not None and key not in out:
            out[key] = p["id"]
    return out, problems


def _auto_key(topic: Topic, text: str) -> str | None:
    if topic.value_type == "bool":
        word = text.split(" ")[0].strip(" .,()")
        return "true" if word in YES else "false" if word in NO else None
    if topic.value_type == "number":
        special = norm_enum(text)
        if topic.special and special in topic.special:
            return special
        band = parse_band(text)
        return band_key(*band) if band else None
    values = topic.values or []
    as_value = norm_enum(re.sub(r"[^\w\s-]", " ", text)).strip("_")
    if as_value in values:
        return as_value
    for v in values:  # 'Frankfurt pan tile' -> frankfurt_pan; 'Hot water storage tank' -> storage_tank
        words = v.split("_")
        if all(re.search(rf"\b{re.escape(w)}", text) for w in words):
            return v
    return None


# ------------------------------------------------------------------------------------------------- build


def proposal_prompt(item: dict, catalog: TopicCatalog) -> str:
    """Prompt for a model proposer (via copilot.llm, structured output). Lists the item and the topic vocabulary."""
    topics = "\n".join(
        f"- {t.key} ({t.value_type}{', values: ' + ', '.join(t.values) if t.values else ''}"
        f"{', unit: ' + t.unit if t.unit else ''}){': ' + t.notes if t.notes else ''}"
        for t in catalog.topics.values() if not t.key.startswith("evidence.")
    )
    options = "\n".join(f"- {p.get('text') or p.get('title')}" for p in item.get("parts", []))
    return (
        "Map one checklist item to the topics that answer it. Use only topic keys from the list. "
        "If no topic fits, return an empty topic list: an unmapped item stays empty, which is correct.\n"
        "For choice items, map topic values to option texts copied exactly; leave out options no value fits.\n\n"
        f"Item ({item['type']}): {item['title']}\nDescription: {_norm_title(item.get('description', ''))}\n"
        f"Block / segment: {item.get('block', '')} / {item.get('segment', '')}\nOptions:\n{options or '- none'}\n\n"
        f"Topics:\n{topics}\n\n"
        'Answer as JSON: {"topics": [...], "valueMap": {"<topic value>": "<option text>"}, "note": "..."}'
    )


def build_item_topic_map(
    items: list[dict], catalog: TopicCatalog | None = None, hints: list[Hint] | None = None,
    proposer: Proposer | None = None,
) -> tuple[ItemTopicMap, MapReport]:
    """Map every fillable item of a flattened checklist to topics. Invalid links are dropped and reported."""
    catalog = catalog or default_catalog()
    hints = load_hints() if hints is None else hints
    types = example_types()
    report = MapReport()
    links: list[ItemTopicLink] = []
    used: set[str] = set()
    for item in items:
        if item["type"] not in FILLABLE_FROM_FACTS:
            continue
        label = f"{item['path']} {item['title']}"
        hint, how = match_hint(item["title"], hints)
        if hint is None and (hint := match_hint_by_words(item, hints, types)) is not None:
            how = "words"
        if hint is not None:
            used.add(hint.title)
            spec = {"topics": hint.topics, "valueMap": hint.value_map, "entitySelector": hint.entity_selector,
                    "note": hint.note, "onlyIf": hint.only_if,
                    "partialFill": hint.partial_fill}
            (report.exact if how == "exact" else report.close).append(
                label + (f" <- {hint.title!r}" + (" (content words)" if how == "words" else "") if how != "exact" else ""))
        elif proposer is not None and (spec := proposer(item, catalog)) and spec.get("topics"):
            report.proposed.append(label)
        else:
            report.unmapped.append(label)
            continue
        link, problems = _link(item, spec, catalog)
        report.problems += problems
        if link is None:
            report.unmapped.append(label + " (invalid proposal)")
            continue
        links.append(link)
    scopes = {i["id"]: t for i in items if i["type"] not in {"Title", "Description", "Signature"}
              and (t := scope_topic(i.get("block", ""), i.get("segment", ""))) and catalog.get(t)}
    item_map = ItemTopicMap(links, scopes)
    report.problems += item_map.validate(items, catalog)
    report.unused_hints = [h.title for h in hints if h.title not in used]
    return item_map, report


def _link(item: dict, spec: dict[str, Any], catalog: TopicCatalog) -> tuple[ItemTopicLink | None, list[str]]:
    topics = [catalog.get(t) for t in spec.get("topics", [])]
    unknown = [t for t, topic in zip(spec.get("topics", []), topics, strict=True) if topic is None]
    if unknown or item["type"] in NOT_FROM_FACTS:
        return None, [f"{item['title']!r}: unknown topics {unknown}" if unknown else f"{item['title']!r}: not fillable"]
    value_map, problems = option_value_map(item, topics, spec.get("valueMap") or {})
    if item["type"] in {"Radio", "Checkbox"} and not value_map:
        return None, problems + [f"{item['title']!r}: no option could be mapped to {spec['topics']}"]
    only_if = spec.get("onlyIf")
    if only_if is not None and not (isinstance(only_if, dict) and set(only_if) == {"topic", "equals"}):
        return None, problems + [f"{item['title']!r}: onlyIf must be {{'topic': ..., 'equals': ...}}, got {only_if!r}"]
    if only_if is not None:
        # a wrong condition would make the item not_applicable or needs_human forever: drop the link, loudly
        cond = catalog.get(only_if["topic"])
        if cond is None or not value_fits(cond, only_if["equals"]):
            return None, problems + [f"{item['title']!r}: onlyIf {only_if!r} does not fit the topic catalog"]
    return ItemTopicLink(
        item_id=item["id"], topics=spec["topics"], entity_selector=spec.get("entitySelector"),
        value_map=value_map or None, note=spec.get("note"), path=item.get("path"), item_type=item["type"],
        title=item["title"], only_if=only_if,
        partial_fill=True if spec.get("partialFill") else None,
    ), problems
