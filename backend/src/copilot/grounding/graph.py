"""A visit-local evidence graph projected from the existing Fact Store.

Edges point from a dependency to its dependent. The store remains the source of
truth; rebuilding the graph after a correction never creates or merges facts.
"""
from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any

Node = tuple[str, ...]


def source_node(evidence: dict) -> Node:
    """Separate audio files, transcript segments, photos and authenticated edits."""
    kind = evidence["type"]
    if kind in {"photo", "ocr"}:
        return ("photo", Path(evidence.get("file") or "").name)
    if kind in {"transcript", "voice_note"}:
        return (kind, Path(evidence.get("file") or "").name,
                ",".join(map(str, sorted(set(evidence.get("segments") or [])))))
    return (kind, evidence.get("file") or evidence.get("author") or "")


class EvidenceGraph:
    def __init__(self, snapshot: dict, links: list[dict], scopes: dict[str, str] | None = None):
        self.facts = {f["id"]: f for f in snapshot["facts"]}
        self.claims = {(c["entity"], c["topic"]): c for c in snapshot["claims"]}
        self.forward: dict[Node, set[Node]] = defaultdict(set)
        self.reverse: dict[Node, set[Node]] = defaultdict(set)
        self.relations: dict[tuple[Node, Node], set[str]] = defaultdict(set)
        for fid, fact in self.facts.items():
            f = ("fact", fid)
            c = ("claim", fact["entity"], fact["topic"])
            for ev in fact["evidence"]:
                self.add(source_node(ev), f, "cited_by")
                # Individual segment nodes make a single corrected segment discoverable.
                if ev["type"] in {"transcript", "voice_note"}:
                    for idx in ev.get("segments") or []:
                        self.add(("segment", ev["type"], Path(ev.get("file") or "").name, str(idx)),
                                 f, "cited_by")
            self.add(f, c, "candidate")
            if fact.get("supersedes") in self.facts:
                self.add(("fact", fact["supersedes"]), f, "corrected_by")
        for (entity, topic), claim in self.claims.items():
            c = ("claim", entity, topic)
            self.add(c, ("topic", topic), "about")
            for field, role in (("factIds", "selected"), ("opposing", "opposing")):
                for fid in claim.get(field, []):
                    if fid in self.facts:
                        self.add(("fact", fid), c, role)
        # Topic-level dependency edges deliberately over-approximate entity selection.
        # This also handles a new meter or an item whose condition was previously unknown.
        for fact in self.facts.values():
            self.add(("claim", fact["entity"], fact["topic"]), ("topic", fact["topic"]), "about")
        # A change in either side of a cross-topic invariant can change both answers.
        for entity in sorted({e for e, t in self.claims if t.startswith("solar_thermal.")}):
            a = ("claim", entity, "solar_thermal.present")
            b = ("claim", entity, "solar_thermal.collector_count")
            self.add(a, b, "cross_constraint")
            self.add(b, a, "cross_constraint")
            self.add(a, ("topic", a[2]), "about")
            self.add(b, ("topic", b[2]), "about")
        for link in links:
            item = ("item", link["itemId"])
            for topic in link["topics"]:
                self.add(("topic", topic), item, "answers")
            if link.get("onlyIf"):
                self.add(("topic", link["onlyIf"]["topic"]), item, "condition")
        for item, topic in (scopes or {}).items():
            self.add(("topic", topic), ("item", item), "scope")

    def add(self, source: Node, target: Node, relation: str) -> None:
        self.forward[source].add(target)
        self.reverse[target].add(source)
        self.relations[source, target].add(relation)

    def affected_items(self, changed: list[Node]) -> list[str]:
        """Reachability with cycle protection; includes conditional and scope dependents."""
        seen = set(changed)
        pending = deque(changed)
        while pending:
            for node in self.forward.get(pending.popleft(), ()):
                if node not in seen:
                    seen.add(node)
                    pending.append(node)
        return sorted(node[1] for node in seen if node[0] == "item")

    def evidence_paths(self, entity: str, topic: str) -> list[dict]:
        """Trace selected and opposing *active* facts to evidence, not rejected history."""
        claim = self.claims.get((entity, topic), {})
        paths = []
        for field, role in (("factIds", "selected"), ("opposing", "opposing")):
            for fid in sorted(set(claim.get(field, []))):
                fact = self.facts.get(fid)
                if not fact or fact["status"] != "active" or not (fact.get("verification") or {}).get("passed"):
                    continue
                for ev in fact["evidence"]:
                    paths.append({"source": list(source_node(ev)), "factId": fid,
                                  "claim": [entity, topic], "role": role})
        return paths

    def dump(self) -> dict[str, Any]:
        """Stable, JSON-safe topology; original quotes remain in fact_store.json."""
        return {"edges": [{"from": list(a), "to": list(b), "relations": sorted(roles)}
                          for (a, b), roles in sorted(self.relations.items())]}
