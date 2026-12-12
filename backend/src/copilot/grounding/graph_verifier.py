"""Graph-based fact audit and downstream answer guard (no model calls by default).

The optional semantic judge receives independent source text and a typed fact.
Its uncertainty can trigger review, but it never manufactures a fact or overrides
an actual photograph. The deterministic Fact Store retains all rejected history.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
from pathlib import Path
from math import isfinite
from time import perf_counter
from typing import TYPE_CHECKING, Literal

from .graph import EvidenceGraph, source_node

if TYPE_CHECKING:
    from copilot.fusion import FactStore, VisitContext
    from copilot.fusion.items import ItemDraft, ItemTopicMap

Verdict = Literal["supported", "contradicted", "unknown"]
SemanticJudge = Callable[[str, dict], Verdict]


def _space(text: str) -> str:
    return " ".join(text.split())


def _talk_text(ev: dict, ctx: VisitContext) -> str | None:
    indices = sorted(set(ev.get("segments") or []))
    if not indices or indices[0] < 0 or any(b != a + 1 for a, b in zip(indices, indices[1:])):
        return None  # never join non-adjacent snippets into an invented quotation
    if ev["type"] == "transcript":
        parts = [ctx.segment(i) for i in indices]
    else:
        parts = [ctx.voice_segment(ev.get("file") or "", i) for i in indices]
    if any(p is None for p in parts):
        return None
    return " ".join(p.text for p in parts)


def source_error(ev: dict, ctx: VisitContext) -> str | None:
    """Verify source references against this visit, not against model-generated notes."""
    kind = ev.get("type")
    if kind in {"transcript", "voice_note"}:
        text = _talk_text(ev, ctx)
        quote = _space(ev.get("quote") or "")
        from copilot.fusion.normalize import quote_in

        if not text or not quote or not quote_in(quote, text):
            return "Quote is not verbatim in contiguous cited segments."
    elif kind in {"photo", "ocr"}:
        if not ev.get("file") or not ctx.has_photo(ev["file"]):
            return "Photo is not part of this visit."
        if region := ev.get("region"):
            x, y, w, h = (region.get(k, -1) for k in ("x", "y", "w", "h"))
            if not (x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= 1.0001 and y + h <= 1.0001):
                return "Photo region is outside the image."
    elif kind == "user":
        if not ev.get("author"):
            return "User correction has no author."
    else:
        return "Source type cannot be verified with the available visit inputs."
    return None


def domain_error(fact: dict) -> str | None:
    """Only hard physical invariants; no guessed installation thresholds."""
    value, topic = fact.get("value"), fact["topic"]
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None  # enum values such as "as_much_as_possible" are not numbers
    if not isfinite(value):
        return "Non-finite measurement."
    if topic == "roof.pitch_deg" and not 0 <= value <= 90:
        return "Roof pitch is outside the physical 0–90 degree range."
    if topic == "solar_thermal.collector_count" and (value < 0 or value != int(value)):
        return "Collector count must be a non-negative integer."
    if topic in {"hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm",
                 "hp_indoor.ceiling_height_cm", "heating.power_kw", "hot_water.tank_volume_l"} and value <= 0:
        return "A recorded physical dimension, capacity or rated power must be positive."
    if topic in {"hp_outdoor.distance_to_neighbour_m", "meter.reading_1_8_0", "meter.reading_2_8_0"} and value < 0:
        return "A distance or cumulative energy reading cannot be negative."
    return None


@dataclass(frozen=True)
class Finding:
    entity: str
    topics: tuple[str, ...]
    fact_ids: tuple[str, ...]
    message: str

    def dump(self) -> dict:
        return {"entity": self.entity, "topics": list(self.topics),
                "factIds": list(self.fact_ids), "message": self.message}


def cross_fact_findings(graph: EvidenceGraph) -> list[Finding]:
    """Cross-topic invariant: the same solar thermal system cannot be absent and have collectors.

    Never apply this to another entity, an unresolved value, or a customer proposal.
    Report both claims; do not arbitrarily choose which observation was wrong.
    """
    out = []
    for (entity, topic), presence in sorted(graph.claims.items()):
        if topic != "solar_thermal.present" or presence.get("value") is not False:
            continue
        count = graph.claims.get((entity, "solar_thermal.collector_count"), {})
        value = count.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            continue
        if any(c.get("status") != "resolved" or c.get("crossSourceDisagreement") for c in (presence, count)):
            continue
        paths = graph.evidence_paths(entity, topic) + graph.evidence_paths(entity, "solar_thermal.collector_count")
        selected = {p["claim"][1] for p in paths if p["role"] == "selected"}
        if selected != {topic, "solar_thermal.collector_count"}:
            continue
        ids = tuple(sorted({p["factId"] for p in paths if p["role"] == "selected"}))
        out.append(Finding(entity, (topic, "solar_thermal.collector_count"), ids,
                           "Solar thermal is reported absent, but a positive collector count is recorded. Confirm both."))
    return out


@dataclass
class VerificationReport:
    graph: EvidenceGraph
    rejected: dict[str, str] = field(default_factory=dict)
    review: dict[str, str] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    semantic_checked: int = 0
    semantic_enabled: bool = False
    duration_s: float = 0.0

    def dump(self) -> dict:
        return {"rejected": self.rejected, "review": self.review,
                "findings": [f.dump() for f in self.findings],
                "semanticChecked": self.semantic_checked, "semanticEnabled": self.semantic_enabled,
                "durationS": self.duration_s, "graph": self.graph.dump()}

    def draft(self, store: FactStore, item_map: ItemTopicMap, item_id: str) -> ItemDraft | None:
        """C4 consumes the existing ItemDraft, with the graph's extra uncertainty enforced."""
        draft = item_map.draft(store, item_id)
        if draft is None:
            return draft
        linked = {(c.entity, c.topic) for c in draft.claims}
        findings = [f for f in self.findings if any((f.entity, t) in linked for t in f.topics)]
        if findings:
            ids = sorted(set(draft.fact_ids).union(*(f.fact_ids for f in findings)))
            return replace(draft, status="conflict", part_ids=[], fact_ids=ids, suggested=False,
                           alternatives=[], note=" ".join(f.message for f in findings))
        dependencies = set(draft.fact_ids)
        link = item_map.get(item_id)
        topics = [item_map.scopes.get(item_id), link.only_if.topic if link and link.only_if else None]
        for topic in filter(None, topics):
            spec = store.catalog.get(topic)
            claim = store.claim(spec.default_entity(), topic) if spec else None
            if claim:
                dependencies.update(claim.fact_ids)
        if draft.status in {"filled", "not_applicable"} and dependencies & self.review.keys():
            return replace(draft, status="needs_human", part_ids=[], suggested=False,
                           note="Semantic evidence is inconclusive; confirm before using this answer.")
        return draft

    def evidence(self, fact_ids: list[str]) -> list[dict]:
        result = []
        for fid in fact_ids:
            fact = self.graph.facts.get(fid)
            if not fact or fact["status"] != "active" or not (fact.get("verification") or {}).get("passed"):
                continue
            for ev in fact["evidence"]:
                ev = deepcopy(ev)
                if ev["type"] == "ocr":
                    ev["type"] = "photo"
                if ev not in result:
                    result.append(ev)
        return result

    def flags_and_followups(self) -> tuple[list[dict], list[dict]]:
        flags, questions = [], []
        for f in self.findings:
            items = self.graph.affected_items([("claim", f.entity, t) for t in f.topics])
            flags.append({"id": "graph-solar-thermal-" + f.entity,
                          "level": "medium", "category": "conflict", "text": f.message,
                          "itemIds": items, "evidence": self.evidence(list(f.fact_ids)),
                          "suggestedAction": "Confirm the presence and number of collectors."})
            questions.append({"itemIds": items, "audience": "consultant", "question": f.message})
        return flags, questions


def verify_facts(
    store: FactStore, item_map: ItemTopicMap, *,
    photo_descriptions: Mapping[str, str] | None = None,
    judge: SemanticJudge | None = None,
) -> VerificationReport:
    """Audit sources and cross-topic consistency before C4; rebuild after every update.

    The semantic hook is optional and receives raw cited transcript text or an
    independently supplied image description, never the fact's own explanation.
    A description is not the original photograph; disagreement goes to review.
    """
    start = perf_counter()
    rejected, review = {}, {}
    checked = 0
    photos = photo_descriptions or {}
    # Audit superseded history too: a rejected correction may reactivate an older fact.
    for fact in store.snapshot(include_graph=False)["facts"]:
        if fact["status"] == "rejected":
            continue
        fid = fact["id"]
        errors = [err for ev in fact["evidence"] if (err := source_error(ev, store.context))]
        if err := domain_error(fact):
            errors.append(err)
        if not (fact.get("verification") or {}).get("passed"):
            errors.append("Fact has not passed the Fact Store verifier.")
        if any(ev["type"] == "user" for ev in fact["evidence"]) and fact.get("extractedBy", {}).get("stage") != "user":
            errors.append("User evidence did not originate from a planner correction.")
        if errors:
            rejected[fid] = "; ".join(dict.fromkeys(errors))
            store.reject_fact(fid, rejected[fid])
            continue
        topic = store.catalog.get(fact["topic"])
        if (judge is None or topic is None or topic.value_type not in {"bool", "enum", "text"}
                or any(ev["type"] == "user" for ev in fact["evidence"])):
            continue
        verdicts = []
        for ev in fact["evidence"]:
            if ev["type"] in {"transcript", "voice_note"}:
                premise = _talk_text(ev, store.context)
            elif ev["type"] in {"photo", "ocr"}:
                premise = photos.get(Path(ev.get("file") or "").name)
            else:
                continue
            if premise:
                checked += 1
                try:
                    verdicts.append(judge(premise, deepcopy(fact)))
                except Exception:
                    # Model unavailability is not evidence that the fact is correct.
                    verdicts.append("unknown")
        if not verdicts or "contradicted" in verdicts or "supported" not in verdicts:
            review[fid] = "Semantic judge found disagreement or insufficient support."
    graph = store.configure_evidence_graph(item_map.dump(), item_map.scopes)
    # Historical facts are retained for audit but do not block a corrected claim.
    review = {fid: why for fid, why in review.items() if graph.facts[fid]["status"] == "active"}
    return VerificationReport(graph, rejected, review, cross_fact_findings(graph), checked,
                              judge is not None, perf_counter() - start)


def _ev_identity(ev: dict) -> tuple:
    """A matching file alone does not prove a text claim; also bind transcript quotes."""
    region = ev.get("region") or {}
    return (source_node(ev), _space(ev.get("quote") or "").casefold(), ev.get("author") or "",
            tuple(region.get(k) for k in ("x", "y", "w", "h")))


def verify_answers(answers: list[dict], items: list[dict], store: FactStore,
                   item_map: ItemTopicMap, report: VerificationReport) -> list[dict]:
    """A4 safety gate for ItemAnswer dictionaries; leaves the public JSON shape unchanged.

    Image answers retain valid partial slots when missing. A filled text answer
    must use the current graph draft; a freetext paraphrase without a semantic
    check is not independently verified here, so only source quotes are accepted.
    """
    by_id = {i["id"]: i for i in items}
    result = []
    for original in answers:
        answer = deepcopy(original)
        item_id = answer["itemId"]
        item = by_id.get(item_id)
        if item is None or item["type"] != answer["type"]:
            continue  # never output a field that is not in this checklist
        typ = item["type"]
        def clear(status: str, why: str) -> None:
            answer.update(status=status, value=None, confidence=None, note=why)
            answer.pop("alternatives", None)

        if typ == "Signature":
            clear("needs_human", "Signature must be completed by a person.")
            answer["evidence"] = []
            result.append(answer)
            continue
        evs = answer.get("evidence", [])
        valid = [ev for ev in evs if source_error(ev, store.context) is None]
        answer["evidence"] = valid
        parts = {p["id"]: p for p in item.get("parts", [])}
        value = answer.get("value") or {}
        if typ == "Image":
            slots = value.get("slots", {})
            # Only actual visit photos with a matching photo citation may be placed.
            cited = {Path(ev["file"]).name for ev in valid if ev["type"] == "photo"}
            clean = {pid: [f for f in fs if store.context.has_photo(f) and Path(f).name in cited]
                     for pid, fs in slots.items() if pid in parts}
            if answer.get("value") is not None:
                answer["value"] = {"slots": clean}
            required_empty = any(p.get("required") and not clean.get(pid) for pid, p in parts.items())
            if clean != slots or len(valid) != len(evs):
                answer.update(status="needs_human", confidence=None, note="One or more photo references failed verification.")
            elif answer["status"] == "filled" and (not any(clean.values()) or required_empty):
                answer.update(status="missing", confidence=None, note="A required photo placement is missing.")
            result.append(answer)
            continue

        draft = report.draft(store, item_map, item_id)
        if draft is not None and draft.status == "conflict":
            # Preserve both sides instead of allowing an apparently settled field.
            all_ids = sorted(set(draft.fact_ids).union(
                *(a.get("factIds", []) for a in draft.alternatives),
                *(c.opposing for c in draft.claims)))
            answer["evidence"] = report.evidence(all_ids)
            if not answer["evidence"]:
                clear("needs_human", "The conflict has no verified evidence.")
            elif answer["status"] != "conflict" or not draft.suggested or typ == "Freetext":
                clear("conflict", draft.note or "Sources disagree; confirm the value.")
            else:
                # A preselected option is only a suggestion; never accept an arbitrary one.
                ids = value.get("partIds", [])
                if (not ids or len(ids) != len(set(ids)) or not set(ids) <= parts.keys()
                        or set(ids) != set(draft.part_ids) or (typ == "Radio" and len(ids) != 1)):
                    clear("conflict", draft.note or "Sources disagree; confirm the value.")
                else:
                    answer["value"] = {"partIds": ids, "labels": [parts[p].get("text", "") for p in ids]}
                    answer["note"] = draft.note
                    # Rebuild alternatives from the store instead of trusting model-generated citations.
                    answer["alternatives"] = [{"source": a["source"], "value": a["value"],
                                               "evidence": report.evidence(a["factIds"])}
                                              for a in draft.alternatives]
        elif answer["status"] == "filled":
            support = report.evidence(draft.fact_ids) if draft is not None else []
            supported = {_ev_identity(ev) for ev in support}
            if (draft is None or draft.status != "filled" or not valid or len(valid) != len(evs)
                    or not {_ev_identity(ev) for ev in valid} <= supported):
                clear("needs_human", "Answer is not supported by the current verified claim and evidence.")
            elif typ in {"Radio", "Checkbox"}:
                ids = value.get("partIds", [])
                if (not ids or len(ids) != len(set(ids)) or (typ == "Radio" and len(ids) != 1)
                        or not set(ids) <= parts.keys() or set(ids) != set(draft.part_ids)):
                    clear("needs_human", "Selected option does not match the verified claim.")
                else:
                    # Labels come from the actual checklist, not from a model.
                    answer["value"] = {"partIds": ids, "labels": [parts[p].get("text", "") for p in ids]}
                    answer["evidence"] = support
            elif typ == "Freetext":
                text = _space(value.get("text") or "")
                quotes = {_space(ev.get("quote") or "") for ev in valid if ev.get("quote")}
                # Safe fallback for generated prose: render only settled typed claims.
                # The exact representation is deterministic and contains no new assertion.
                canonical = "; ".join(
                    f"{c.topic}: {c.value}" for c in draft.claims if c.status == "resolved"
                )
                if not text or (text not in quotes and text != _space(canonical)):
                    clear("needs_human", "Free text requires independent semantic review or a verbatim source quote.")
                else:
                    answer["evidence"] = support
        elif answer["status"] == "not_applicable":
            if draft is None or draft.status != "not_applicable":
                clear("needs_human", "The verified claims do not establish that this field is out of scope.")
            else:
                answer["value"] = None
                answer["confidence"] = None
                answer["evidence"] = report.evidence(draft.fact_ids)
        elif answer["status"] == "conflict":
            clear("needs_human", "No current verified conflict supports this answer.")
        elif answer["status"] in {"missing", "needs_human"} and answer.get("value") is not None:
            clear(answer["status"], answer.get("note") or "No verified final answer.")
        result.append(answer)
    return result
