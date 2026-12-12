"""Deterministic cross-topic checks over the Fact Store, before C4.

FactStore owns facts and claims; C4 owns answers; final grounding owns evidence
and output validation. This stage adds physical invariants and cross-topic flags.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from typing import TYPE_CHECKING

from .graph import EvidenceGraph

if TYPE_CHECKING:
    from copilot.fusion import FactStore
    from copilot.fusion.items import ItemTopicMap


def domain_error(fact: dict) -> str | None:
    """Hard physical invariants only; no guessed installation thresholds."""
    value, topic = fact.get("value"), fact["topic"]
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    if not isfinite(value):
        return "Non-finite measurement."
    if topic == "roof.pitch_deg" and not 0 <= value <= 90:
        return "Roof pitch is outside the physical 0–90 degree range."
    if topic == "solar_thermal.collector_count" and (value < 0 or value != int(value)):
        return "Collector count must be a non-negative integer."
    if topic in {"hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm",
                 "hp_indoor.ceiling_height_cm", "heating.power_kw", "hot_water.tank_volume_l"} and value <= 0:
        return "A physical dimension, capacity or rated power must be positive."
    if topic in {"hp_outdoor.distance_to_neighbour_m", "meter.reading_1_8_0", "meter.reading_2_8_0"} and value < 0:
        return "A distance or cumulative energy reading cannot be negative."
    return None


@dataclass(frozen=True)
class Constraint:
    id: str
    topics: tuple[str, str]
    violates: Callable[[object, object], bool]
    message: str
    action: str


def _absent_with_collectors(present: object, count: object) -> bool:
    return present is False and isinstance(count, int | float) and not isinstance(count, bool) and count > 0


# Domain rules are named and declarative; the graph engine does not know solar topics.
CONSTRAINTS = (
    Constraint("solar-thermal-presence", ("solar_thermal.present", "solar_thermal.collector_count"),
               _absent_with_collectors,
               "Solar thermal is reported absent, but a positive collector count is recorded.",
               "Confirm the presence and number of collectors."),
)


@dataclass(frozen=True)
class Finding:
    rule: Constraint
    entity: str
    fact_ids: tuple[str, ...]

    def dump(self) -> dict:
        return {"ruleId": self.rule.id, "entity": self.entity, "topics": list(self.rule.topics),
                "factIds": list(self.fact_ids), "message": self.rule.message}


def cross_fact_findings(graph: EvidenceGraph) -> list[Finding]:
    """Only resolved, undisputed claims on the same entity can violate a rule."""
    findings = []
    for rule in CONSTRAINTS:
        left, right = rule.topics
        for entity in sorted({e for e, t in graph.claims if t in rule.topics}):
            a, b = ("claim", entity, left), ("claim", entity, right)
            # Either claim can affect the consistency check on the other.
            graph.add(a, b, "cross_constraint")
            graph.add(b, a, "cross_constraint")
            graph.add(a, ("topic", left), "about")
            graph.add(b, ("topic", right), "about")
            claims = [graph.claims.get((entity, t), {}) for t in rule.topics]
            if any(c.get("status") != "resolved" or c.get("crossSourceDisagreement") for c in claims):
                continue
            if not rule.violates(*(c.get("value") for c in claims)):
                continue
            paths = [p for t in rule.topics for p in graph.evidence_paths(entity, t) if p["role"] == "selected"]
            if {p["claim"][1] for p in paths} != set(rule.topics):
                continue
            findings.append(Finding(rule, entity, tuple(sorted({p["factId"] for p in paths}))))
    return findings


@dataclass
class VerificationReport:
    graph: EvidenceGraph
    rejected: dict[str, str]
    findings: list[Finding]

    def summary(self) -> dict[str, int]:
        return {"rejected": len(self.rejected), "conflicts": len(self.findings)}

    def dump(self) -> dict:
        return {"rejected": self.rejected, "findings": [f.dump() for f in self.findings],
                "graph": self.graph.dump()}

    def flags_and_followups(self) -> tuple[list[dict], list[dict]]:
        """Use the existing Flag and FollowUp contracts, including findings without item links."""
        flags, followups = [], []
        for f in self.findings:
            items = self.graph.affected_items([("claim", f.entity, t) for t in f.rule.topics])
            evidence = []
            for fid in f.fact_ids:
                for source in self.graph.facts[fid]["evidence"]:
                    ev = dict(source)
                    if ev["type"] == "ocr":
                        ev["type"] = "photo"
                    if ev not in evidence:
                        evidence.append(ev)
            flags.append({"id": f"graph-{f.rule.id}-{f.entity}", "level": "medium", "category": "conflict",
                          "text": f.rule.message, "itemIds": items, "evidence": evidence,
                          "suggestedAction": f.rule.action})
            followups.append({"itemIds": items, "audience": "consultant", "question": f.rule.action})
        return flags, followups


def verify_facts(store: FactStore, item_map: ItemTopicMap) -> VerificationReport:
    """Reject impossible values in the Fact Store, then derive a graph from current claims.

    This is a mutating audit: invalid facts are retained as rejected history.

    The write gate already verifies source references and quote round-trips.
    Do not repeat its checks or reject a fact awaiting speaker identification.
    Check superseded history too: rejection of a correction can reactivate it.
    """
    rejected = {}
    snapshot = store.snapshot()
    for fact in snapshot["facts"]:
        if fact["status"] == "rejected":
            continue
        if reason := domain_error(fact):
            store.reject_fact(fact["id"], reason)
            rejected[fact["id"]] = reason
    if rejected:
        snapshot = store.snapshot()
    graph = EvidenceGraph(snapshot, item_map.dump(), item_map.scopes)
    return VerificationReport(graph, rejected, cross_fact_findings(graph))
