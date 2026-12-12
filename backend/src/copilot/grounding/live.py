"""Live verification session; one instance per visit, no global mutable state.

The graph is a derived in-memory index. FactStore remains authoritative.
Each revision carries replacement ItemAnswers compatible with FilledChecklist.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from threading import RLock
from pathlib import Path
from typing import Any

from .graph_verifier import SemanticJudge, verify_answers, verify_facts
from .verifier import verify as final_grounding


class LiveVerifier:
    def __init__(self, store, item_map, items: list[dict], *, judge: SemanticJudge | None = None,
                 photo_descriptions: dict[str, str] | None = None, persist_dir: Path | None = None):
        self.store, self.item_map = store, item_map
        self.items = {i["id"]: i for i in items}
        self.judge = judge
        self.persist_dir = persist_dir
        self.photo_descriptions = dict(photo_descriptions or {})
        self._lock = RLock()
        self.revision = 0
        self._answers: dict[str, dict] = {}
        self._semantic_cache = {}
        self.report = None
        self.refresh()

    def _judge(self, premise: str, fact: dict):
        # Cache only successful decisions and bind them to the complete input.
        # A new source or changed fact naturally invalidates the cache key.
        key = (premise, json.dumps(fact, sort_keys=True, ensure_ascii=False))
        if key not in self._semantic_cache:
            result = self.judge(premise, fact)
            if result in {"supported", "contradicted"}:
                self._semantic_cache[key] = result
            return result
        return self._semantic_cache[key]

    def submit_fact(self, fact) -> dict:
        """Extractor entry point: validate, insert, resolve and return the UI delta."""
        with self._lock:
            write = self.store.record_fact(fact)
            event = self.refresh()
            event["write"] = self._write_result(write)
            return event

    def submit_correction(self, topic: str, value: Any, *, author: str, **kwargs) -> dict:
        """Trusted planner action; never call this from an automatic extractor."""
        with self._lock:
            write = self.store.record_user_correction(topic, value, author=author, **kwargs)
            event = self.refresh()
            event["write"] = self._write_result(write)
            return event

    def _write_result(self, write) -> dict:
        # The graph audit can reject a fact even after the initial write gate accepted it.
        result = write.model_dump(mode="json")
        fact = self.store.fact(write.fact_id) if write.fact_id else None
        if fact and fact.status == "rejected":
            result.update(ok=False, status="rejected", reasons=[fact.verification.reason or "Rejected by verification"])
        return result

    def append_segment(self, text: str, speaker: str, time_s: float) -> int:
        """Register an incoming transcript segment without renumbering existing evidence."""
        from copilot.fusion.context import Segment

        with self._lock:
            index = len(self.store.context.segments)
            self.store.context.segments.append(Segment(index, time_s, speaker, text))
            return index

    def register_photo(self, file: str, description: str = "") -> dict:
        """Call only after ingest has received the actual photo."""
        from pathlib import Path

        with self._lock:
            if self.store.context.photos is None:
                self.store.context.photos = set()
            name = Path(file).name
            self.store.context.photos.add(name)
            if description:
                self.photo_descriptions[name] = description
            return self.refresh()

    def register_voice_note(self, file: str, transcript: dict) -> dict:
        with self._lock:
            self.store.context.add_voice_note(file, transcript)
            return self.refresh()

    def set_speaker(self, label: str, role: str, **kwargs) -> dict:
        with self._lock:
            self.store.set_speaker(label, role, **kwargs)
            return self.refresh()

    def add_photo_description(self, file: str, description: str) -> dict:
        """Ingest must register the photo in VisitContext before this call."""
        with self._lock:
            if not self.store.context.has_photo(file):
                raise ValueError("Photo must be registered by ingest first.")
            self.photo_descriptions[file] = description
            return self.refresh()

    def _render(self, item: dict) -> dict | None:
        typ, item_id = item["type"], item["id"]
        if typ == "Signature":
            return {"itemId": item_id, "type": typ, "status": "needs_human", "value": None,
                    "confidence": None, "evidence": [], "note": "Signature must be completed by a person.",
                    "history": []}
        if typ not in {"Radio", "Checkbox", "Freetext"}:
            return None  # image slot placement belongs to B3, not fact verification
        draft = self.report.draft(self.store, self.item_map, item_id)
        if draft is None:
            return None  # C4 may handle unmapped items separately
        all_ids = set(draft.fact_ids)
        if draft.status == "conflict":
            for claim in draft.claims:
                all_ids.update(claim.opposing)
            for alternative in draft.alternatives:
                all_ids.update(alternative["factIds"])
        evidence = self.report.evidence(sorted(all_ids))
        value = None
        if draft.status == "filled" or (draft.status == "conflict" and draft.suggested):
            if typ in {"Radio", "Checkbox"}:
                labels = {p["id"]: p.get("text", "") for p in item.get("parts", [])}
                if draft.part_ids and all(p in labels for p in draft.part_ids):
                    value = {"partIds": list(draft.part_ids), "labels": [labels[p] for p in draft.part_ids]}
            elif typ == "Freetext" and draft.status == "filled":
                # Deterministic temporary text until C4 generates its wording.
                text = "; ".join(f"{c.topic}: {c.value}" for c in draft.claims if c.status == "resolved")
                if text:
                    value = {"text": text}
        answer = {"itemId": item_id, "type": typ, "status": draft.status, "value": value,
                  "confidence": None, "evidence": evidence, "note": draft.note, "history": []}
        if answer["status"] == "filled" and value is None:
            answer["status"] = "needs_human"
        if answer["status"] == "filled":
            scores = [c.confidence for c in draft.claims if c.status == "resolved" and c.confidence is not None]
            answer["confidence"] = min(scores) if scores else None
        return answer

    def refresh(self) -> dict:
        """Rebuild the graph and emit only changed items; removals are explicit.

        Full graph rebuild is intentional for small visits; no LLM is rerun for
        previously decided inputs. No previous 'filled' value survives a conflict.
        """
        with self._lock:
            self.store.set_required_topics(self.item_map.required_topics(list(self.items.values()), self.store))
            self.report = verify_facts(self.store, self.item_map, photo_descriptions=self.photo_descriptions,
                                       judge=self._judge if self.judge is not None else None)
            candidates = [a for item in self.items.values() if (a := self._render(item)) is not None]
            verified = verify_answers(candidates, list(self.items.values()), self.store, self.item_map, self.report)
            verified, _, _ = final_grounding(verified, list(self.items.values()), self.store.context)
            new = {a["itemId"]: a for a in verified}
            changed = {k: v for k, v in new.items() if self._answers.get(k) != v}
            removed = sorted(self._answers.keys() - new.keys())
            self._answers = new
            self.revision += 1
            flags, followups = self.report.flags_and_followups()
            if self.persist_dir is not None:
                self.store.save(self.persist_dir)
            return deepcopy({"visitId": self.store.visit_id, "revision": self.revision,
                             "items": changed, "removedItemIds": removed,
                             "flags": flags, "followUps": followups})

    def snapshot(self) -> dict:
        """Full resync for a reconnecting client; revisions are visit-local."""
        with self._lock:
            flags, followups = self.report.flags_and_followups()
            return deepcopy({"visitId": self.store.visit_id, "revision": self.revision,
                             "items": self._answers, "removedItemIds": [],
                             "flags": flags, "followUps": followups})


class StreamingFactWriter:
    """Adapter for existing extractors that expect FactStore.record_fact -> WriteResult.

    Non-writing methods delegate to the underlying store. UI delivery is a caller
    responsibility; the callback runs synchronously on the extractor thread.
    """
    def __init__(self, session: LiveVerifier, publish: Callable[[dict], None]):
        self.session, self.publish = session, publish

    def __getattr__(self, name):
        return getattr(self.session.store, name)

    def record_fact(self, fact):
        from copilot.fusion.models import WriteResult

        with self.session._lock:
            event = self.session.submit_fact(fact)
            self.publish(event)
            return WriteResult.model_validate(event["write"])

    def set_speaker(self, label, role, **kwargs):
        with self.session._lock:
            result = self.session.store.set_speaker(label, role, **kwargs)
            self.publish(self.session.refresh())
            return result
