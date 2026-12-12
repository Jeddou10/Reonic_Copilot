"""The Fact Store: shared memory of one visit (docs/FACT_STORE.md).

Who calls what:
- Transcript Analyst (C1/C2): `set_speaker`, `record_fact`
- Photo Inspector / OCR (B4): `add_entity`, `record_fact`, then `open_questions(target="inspector")` and
  `answer_question` / `mark_unanswerable`
- Cross-Check (C3): `resolve`, `ask`
- Item Answerer (C4): `claims_for_item` (via copilot.fusion.items), `claim`
- Flags (C5): `claims()`, `open_questions()`, claim `cross_source_disagreement`, topic `flags`
- Grounding (A4): `fact`, `facts_for_segment`, `facts_for_photo`
- UI and eval: `snapshot()` / `save()` -> contracts/fact_store.schema.json
- User corrections: `record_user_correction` (beats everything; `record_fact` refuses `user` evidence)
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from copilot.grounding.graph import EvidenceGraph

from pydantic import ValidationError

from copilot.fusion.compare import TextJudge
from copilot.fusion.context import VisitContext
from copilot.fusion.gate import check_and_normalize, entity_type
from copilot.fusion.models import (
    Claim,
    Entity,
    Fact,
    FactIn,
    OpenQuestion,
    QuestionReason,
    QuestionTarget,
    SpeakerRole,
    SpeakerRoleName,
    Verification,
    WriteResult,
)
from copilot.fusion.resolve import ResolveSettings, is_eligible, question_id, resolve_topic
from copilot.fusion.topics import OTHER_PREFIX, TopicCatalog, default_catalog
from copilot.fusion.verify import fact_time, verify_fact

Key = tuple[str, str]  # (entity id, topic key)
# how far a question got: when a merge makes two questions one, the one further along is kept (an escalated or
# answered question must not be asked again)
_QUESTION_PROGRESS = {"open": 0, "unanswerable": 1, "answered": 2}


class FactStore:
    def __init__(
        self,
        context: VisitContext | None = None,
        *,
        catalog: TopicCatalog | None = None,
        required_topics: Iterable[str] = (),
        settings: ResolveSettings | None = None,
        text_judge: TextJudge | None = None,
    ):
        self.context = context or VisitContext()
        self.catalog = catalog or default_catalog()
        self.required_topics: set[str] = set(required_topics)
        """Topics a required checklist item needs (from the item-topic map). Unknown ones raise open questions."""
        self.settings = settings or ResolveSettings()
        self.text_judge = text_judge
        self.entities: dict[str, Entity] = {}
        self._alias: dict[str, str] = {}
        self._merged_ids: dict[str, str] = {}
        """Id a fact would get under its merged entity -> the id it keeps (ids never change, so links stay valid)."""
        self.facts: dict[str, Fact] = {}
        self.speakers: dict[str, SpeakerRole] = {}
        self.questions: dict[str, OpenQuestion] = {}
        self._claims: dict[Key, Claim] = {}
        self._dirty: set[Key] = set()
        self._resolved_once = False
        self._graph_links: list[dict] | None = None
        self._graph_scopes: dict[str, str] = {}
        self._evidence_graph: EvidenceGraph | None = None

    @property
    def visit_id(self) -> str:
        return self.context.visit_id

    # ------------------------------------------------------------------------------------------- entities

    def add_entity(
        self, id: str, *, scope: str = "visited_property", label: str | None = None, aliases: Iterable[str] = ()
    ) -> Entity:
        """Create or merge an entity. Use scope='other_property' for the neighbour's house, a rented house, etc.
        `aliases` are other ids for the same thing (e.g. 'meter:attic' once its number shows it is 'meter:main'):
        facts already recorded under an alias move to this entity, so nothing drops out of resolution."""
        canonical = self.canonical_entity(id)
        for a in aliases:
            owner = self._alias.get(a)
            if owner is not None and owner != canonical:
                raise ValueError(f"'{a}' is already merged into '{owner}': merge '{owner}' itself if that is meant")
        aliases = [self.canonical_entity(a) for a in aliases]
        aliases = list(dict.fromkeys(a for a in aliases if a != canonical))
        for a in aliases:
            if entity_type(a) != entity_type(canonical):
                raise ValueError(f"cannot merge '{a}' into '{canonical}': different entity types")
            merged = self.entities.get(a)
            target_scope = self.entities[canonical].scope if canonical in self.entities else scope
            if merged is not None and merged.scope != target_scope:
                raise ValueError(f"cannot merge '{a}' ({merged.scope}) into '{canonical}' ({target_scope})")
        if canonical in self.entities:
            ent = self.entities[canonical]
            new_aliases = sorted(set(ent.aliases) | set(aliases))
            ent = ent.model_copy(update={"aliases": new_aliases, "label": ent.label or label,
                                         "scope": "other_property" if scope == "other_property" else ent.scope})
        else:
            ent = Entity(id=canonical, type=entity_type(canonical), scope=scope, label=label, aliases=sorted(set(aliases)))
        self.entities[canonical] = ent
        for a in ent.aliases:
            self._alias[a] = canonical
        for a in aliases:
            self._merge_into(a, canonical)
        self._dirty |= {k for k in self._keys() if k[0] == canonical}
        return ent

    def _merge_into(self, alias: str, canonical: str) -> None:
        """Move everything recorded under `alias` to `canonical`. Fact ids stay (supersedes links keep working)."""
        for prev, target in list(self._alias.items()):
            if target == alias:
                self._alias[prev] = canonical  # chains: an older alias of the alias points to the new entity
        old = self.entities.pop(alias, None)
        if old is not None and old.aliases:
            ent = self.entities[canonical]
            self.entities[canonical] = ent.model_copy(update={"aliases": sorted(set(ent.aliases) | set(old.aliases))})
        for fid, f in list(self.facts.items()):
            if f.entity == alias:
                self.facts[fid] = f.model_copy(update={"entity": canonical})
                self._dirty.add((canonical, f.topic))
        for key in [k for k in self._claims if k[0] == alias]:
            del self._claims[key]
        for qid in [qid for qid, q in self.questions.items()
                    if q.entity == alias and q.asked_by == "resolver" and q.status == "open"]:
            del self.questions[qid]  # recomputed for the merged entity at the next resolve
        # answered, escalated or asked by another stage: keep it, under the merged entity and under the id that entity
        # gives it, so asking the same question again finds it instead of opening (and paying for) a duplicate
        renamed: dict[str, str] = {}
        for qid, q in list(self.questions.items()):
            if q.entity != alias:
                continue
            del self.questions[qid]
            extra = str(q.allowed_values[0]) if q.reason == "announced_photo_missing" and q.allowed_values else ""
            new_id = question_id(canonical, q.topic, q.reason, q.target, extra)
            moved = q.model_copy(update={"id": new_id, "entity": canonical})
            other = self.questions.get(new_id)
            if other is not None:  # the merged entity already has it: keep the one further along, and every round
                keep = other if _QUESTION_PROGRESS[other.status] >= _QUESTION_PROGRESS[moved.status] else moved
                moved = keep.model_copy(update={"rounds": max(other.rounds, moved.rounds)})
            self.questions[new_id] = moved
            renamed[qid] = new_id
        for qid, q in list(self.questions.items()):  # a follow-up names the question it escalates
            src = (q.asked_by or "").removeprefix("escalated:")
            if q.asked_by and q.asked_by.startswith("escalated:") and src in renamed:
                self.questions[qid] = q.model_copy(update={"asked_by": f"escalated:{renamed[src]}"})
        self._dirty = {k for k in self._dirty if k[0] != alias}
        self._index_merged_ids()

    def _index_merged_ids(self) -> None:
        """Facts moved by a merge keep their ids; map the id the same fact would get now to the kept id, so recording
        it again (e.g. a rerun of the extractor) is a duplicate, not a second fact counted twice."""
        self._merged_ids = {}
        for fid, f in self.facts.items():
            now = fact_id(f.entity, f.topic, f.value, f.kind, [e.dump() for e in f.evidence])
            if now != fid:
                self._merged_ids[now] = fid

    def canonical_entity(self, id: str) -> str:
        return self._alias.get(id, id)

    # ------------------------------------------------------------------------------------------- speakers

    def set_speaker(
        self, label: str, role: SpeakerRoleName, *, name: str | None = None, segments: Iterable[int] = (),
        confidence: float | None = None,
    ) -> SpeakerRole:
        """Map a transcript label ('Speaker 2') to a role. Facts already recorded are re-verified against the map."""
        segs = sorted(set(segments))
        first = next((s.index for s in self.context.segments if s.speaker == label), None)
        sr = SpeakerRole(label=label, role=role, name=name, segments=segs or None, first_segment=first, confidence=confidence)
        changed = label not in self.speakers or self.speakers[label].role != role
        self.speakers[label] = sr
        if changed and self.facts:
            self.reverify()  # e.g. a label mapped to `media` later: its facts must stop counting
        return sr

    # ------------------------------------------------------------------------------------------- facts

    def record_user_correction(
        self, topic: str, value: Any, *, author: str, entity: str | None = None, note: str | None = None,
        unit: str | None = None,
    ) -> WriteResult:
        """A planner's edit in the UI (Refine, D3). Evidence type `user` beats every other source. Extractors must not
        use this."""
        return self._record(FactIn(
            topic=topic, value=value, kind="stated", entity=entity, unit=unit, confidence=1.0,
            evidence=[{"type": "user", "author": author, "note": note}], extracted_by={"stage": "user"},
        ), allow_user=True)

    def record_fact(self, fact_in: FactIn | dict[str, Any]) -> WriteResult:
        """The only way into the store for extractors. Returns ok=False with reasons when refused or rejected."""
        return self._record(fact_in, allow_user=False)

    def _record(self, fact_in: FactIn | dict[str, Any], *, allow_user: bool) -> WriteResult:
        try:
            fi = fact_in if isinstance(fact_in, FactIn) else FactIn.model_validate(fact_in)
        except ValidationError as exc:  # tell the agent what is wrong
            return WriteResult(ok=False, reasons=[f"invalid fact: {exc}"])
        if fi.entity:  # an alias names the merged entity (also for the supersedes check in the gate)
            fi = fi.model_copy(update={"entity": self.canonical_entity(fi.entity)})

        norm, errors = check_and_normalize(fi, self.catalog, self.context, self.facts, allow_user=allow_user)
        if errors or norm is None:
            return WriteResult(ok=False, reasons=errors)

        entity_id = self.canonical_entity(norm["entity"])
        if entity_id not in self.entities:
            self.add_entity(entity_id)
        fid = fact_id(entity_id, fi.topic, norm["value"], fi.kind, [e.dump() for e in fi.evidence])
        fid = self._merged_ids.get(fid, fid)
        if fid in self.facts:
            existing = self.facts[fid]
            return WriteResult(ok=existing.status != "rejected", fact_id=fid, status=existing.status, duplicate=True,
                               reasons=[existing.verification.reason] if existing.verification and existing.verification.reason else [])

        fact = Fact(
            id=fid, entity=entity_id, topic=fi.topic, value=norm["value"], candidates=norm["candidates"], raw=fi.raw,
            unit=norm["unit"], kind=fi.kind, speaker_role=fi.speaker_role, evidence=fi.evidence,
            photo_quality=fi.photo_quality, confidence=fi.confidence, supersedes=fi.supersedes,
            extracted_by=fi.extracted_by,
        )
        topic = self.catalog.get(fi.topic)
        fact, verification = verify_fact(fact, topic, self.context, self.speakers, self.facts)
        fact.verification = verification
        if not verification.passed:
            fact.status = "rejected"
        elif fact.supersedes:
            old = self.facts[fact.supersedes]
            self.facts[old.id] = old.model_copy(update={"status": "superseded"})
        self.facts[fid] = fact
        self._dirty.add((entity_id, fi.topic))
        return WriteResult(ok=verification.passed, fact_id=fid, status=fact.status,
                           reasons=[verification.reason] if verification.reason else [])

    def reject_fact(self, fid: str, reason: str) -> None:
        """Used by the Grounding Verifier or a human reviewer. The fact stays in history as rejected."""
        f = self.facts[fid]
        checks = (f.verification.checks if f.verification else []) + ["rejected_by_review"]
        # a real Verification object: model_copy does not validate, and a dict here crashed a later reverify()
        self.facts[fid] = f.model_copy(update={"status": "rejected",
                                               "verification": Verification(passed=False, checks=checks, reason=reason)})
        self._dirty.add((f.entity, f.topic))
        self._sync_supersedes()  # a rejected correction no longer replaces what it corrected

    def reverify(self) -> list[str]:
        """Re-run fact verification (e.g. after the speaker map changed). Returns ids whose status changed.
        Superseded facts are re-verified too: if their correction is rejected now, they count again."""
        before = {fid: (f.status, f.speaker_role) for fid, f in self.facts.items()}
        for fid, f in list(self.facts.items()):
            topic = self.catalog.get(f.topic)
            auto_role = f.verification is not None and "speaker_role_filled" in f.verification.checks
            base = f.model_copy(update={"speaker_role": None if auto_role else f.speaker_role})
            new, ver = verify_fact(base, topic, self.context, self.speakers, self.facts)
            new.verification = ver
            if _review_rejected(f):  # a reviewer's rejection stands
                new.verification, new.status = f.verification, "rejected"
            else:
                new.status = "active" if ver.passed else "rejected"
            self.facts[fid] = new
        self._sync_supersedes()
        changed = [fid for fid, f in self.facts.items() if before.get(fid) != (f.status, f.speaker_role)]
        self._dirty |= {(self.facts[fid].entity, self.facts[fid].topic) for fid in changed}
        return changed

    def _sync_supersedes(self) -> None:
        """A fact is `superseded` while a fact that is not rejected corrects it, directly or through rejected steps.
        In a chain A <- B <- C: rejecting C gives B back (B still corrects A); rejecting B keeps A superseded, because
        C, the speaker's last word, replaced the step that replaced A. Rejected facts stay rejected."""
        correcting: set[str] = set()
        for f in self.facts.values():
            if f.status == "rejected" or not f.supersedes:
                continue
            target, seen = f.supersedes, set()
            while target in self.facts and target not in seen:
                seen.add(target)
                correcting.add(target)
                if self.facts[target].status != "rejected":
                    break
                target = self.facts[target].supersedes  # a rejected step: what it replaced stays replaced
        for fid, f in list(self.facts.items()):
            if f.status == "rejected":
                continue
            want = "superseded" if fid in correcting else "active"
            if f.status != want:
                self.facts[fid] = f.model_copy(update={"status": want})
                self._dirty.add((f.entity, f.topic))

    def fact(self, fid: str) -> Fact | None:
        return self.facts.get(fid)

    def facts_for(self, entity: str, topic: str) -> list[Fact]:
        e = self.canonical_entity(entity)
        return [f for f in self.facts.values() if f.entity == e and f.topic == topic]

    def facts_for_segment(self, index: int) -> list[Fact]:
        return [f for f in self.facts.values() if index in f.segments]

    def facts_for_photo(self, file: str) -> list[Fact]:
        name = Path(file).name
        return [f for f in self.facts.values() if any(e.file and Path(e.file).name == name for e in f.evidence)]

    def set_required_topics(self, topics: Iterable[str]) -> None:
        """Replace the required topics, e.g. after the customer declined PV (`ItemTopicMap.required_topics(items, store)`).
        Gap questions for topics that are no longer required disappear at the next resolve."""
        new = set(topics)
        if new != self.required_topics:
            self.required_topics = new
            self._resolved_once = False  # forces a full resolve, which drops stale gap questions

    # ------------------------------------------------------------------------------------------- claims

    def resolve(self, entity: str | None = None, topic: str | None = None) -> list[Claim]:
        """Recompute claims. With entity and topic only that pair is recomputed; otherwise everything."""
        if entity and topic:
            keys = {(self.canonical_entity(entity), topic)}
        else:
            keys = set(self._keys()) | self._required_keys()
            self._claims = {k: c for k, c in self._claims.items() if k in keys}
            for qid in [qid for qid, q in self.questions.items()
                        if q.asked_by == "resolver" and q.status == "open" and q.reason == "missing"
                        and (q.entity, q.topic) not in keys]:
                del self.questions[qid]  # a gap nobody needs any more (e.g. its item is out of scope)
        for key in sorted(keys):
            self._resolve_key(key)
        self._dirty -= keys
        if not (entity and topic):
            self._resolved_once = True
        self._check_announced_photos()
        return [self._claims[k] for k in sorted(keys) if k in self._claims]

    def claim(self, entity: str, topic: str) -> Claim | None:
        t = self.catalog.get(topic)
        if t is not None and entity_type(self.canonical_entity(entity)) != t.entity:
            raise ValueError(f"topic '{topic}' is about '{t.entity}' entities, not '{entity}' (try '{t.default_entity()}')")
        key = (self.canonical_entity(entity), topic)
        if key in self._dirty or key not in self._claims:
            self.resolve(*key)
        return self._claims.get(key)

    def claims(self, topic: str | None = None, entity_type_: str | None = None) -> list[Claim]:
        """All claims, recomputed where facts changed. Filter by topic or entity type."""
        if self._dirty or not self._resolved_once:
            self.resolve()
        out = [c for k, c in sorted(self._claims.items())]
        if topic:
            out = [c for c in out if c.topic == topic]
        if entity_type_:
            out = [c for c in out if entity_type(c.entity) == entity_type_]
        return out

    def _keys(self) -> set[Key]:
        return {(f.entity, f.topic) for f in self.facts.values() if not f.topic.startswith(OTHER_PREFIX)}

    def _required_keys(self) -> set[Key]:
        out = set()
        for key in self.required_topics:
            topic = self.catalog.get(key)
            if topic is None:
                continue
            has_entity = any(e.type == topic.entity and e.scope == "visited_property" and (e.id, key) in self._keys()
                             for e in self.entities.values())
            if not has_entity:
                out.add((topic.default_entity(), key))
        return out

    def _resolve_key(self, key: Key) -> None:
        entity_id, topic_key = key
        topic = self.catalog.get(topic_key)
        if topic is None:
            return
        entity = self.entities.get(entity_id) or Entity(id=entity_id, type=entity_type(entity_id))
        if entity.scope == "other_property":
            self._claims.pop(key, None)
            self._replace_resolver_questions(key, [])
            return
        claim, questions = resolve_topic(
            entity, topic, self.facts_for(entity_id, topic_key), catalog=self.catalog, ctx=self.context,
            required=topic_key in self.required_topics, settings=self.settings, text_judge=self.text_judge,
        )
        self._claims[key] = claim
        if claim.status in {"resolved"} and not questions:
            for q in self.questions.values():
                if (q.entity, q.topic) == key and q.status == "open" and q.asked_by == "resolver":
                    q.status = "answered"
        self._replace_resolver_questions(key, questions)

    # ------------------------------------------------------------------------------------------- questions

    def _replace_resolver_questions(self, key: Key, new: list[OpenQuestion]) -> None:
        new_ids = {q.id for q in new}
        for qid in [qid for qid, q in self.questions.items()
                    if (q.entity, q.topic) == key and q.asked_by == "resolver" and q.status == "open" and qid not in new_ids]:
            del self.questions[qid]
        for q in new:
            existing = self.questions.get(q.id)
            if existing is None:
                self.questions[q.id] = q
            elif existing.status == "answered" and existing.rounds < self.settings.max_question_rounds:
                existing.status = "open"  # still unresolved after an answer: try again
            elif existing.status == "answered":
                self._escalate(existing, "Still unresolved after the maximum number of rounds.")

    def ask(
        self, entity: str, topic: str, reason: QuestionReason, target: QuestionTarget, question: str, *,
        asked_by: str, candidate_photos: list[str] | None = None, candidate_segments: list[int] | None = None,
    ) -> OpenQuestion:
        """Open a question from Cross-Check, Flags or a human. Same entity, topic, reason and target -> same id."""
        t = self.catalog.get(topic)
        q = OpenQuestion(
            id=question_id(self.canonical_entity(entity), topic, reason, target), entity=self.canonical_entity(entity),
            topic=topic, reason=reason, target=target, question=question, asked_by=asked_by,
            allowed_values=list(t.values) if t and t.values else None, candidate_photos=candidate_photos,
            candidate_segments=candidate_segments,
        )
        self.questions.setdefault(q.id, q)
        return self.questions[q.id]

    def open_questions(self, target: QuestionTarget | None = None) -> list[OpenQuestion]:
        if self._dirty or not self._resolved_once:
            self.resolve()
        qs = [q for q in self.questions.values() if q.status == "open" and (target is None or q.target == target)]
        return sorted(qs, key=lambda q: (q.target, q.topic, q.entity, q.id))

    def answer_question(self, qid: str, fact_in: FactIn | dict[str, Any]) -> WriteResult:
        """Record the answer as a new fact (verified like any other) and re-resolve only that entity and topic."""
        q = self.questions[qid]
        q.rounds += 1
        result = self.record_fact(fact_in)
        if result.ok:
            q.status = "answered"
            q.answer_fact_id = result.fact_id
            self.resolve(q.entity, q.topic)
        elif q.rounds >= self.settings.max_question_rounds:
            self._escalate(q, "; ".join(result.reasons))
        return result

    def mark_unanswerable(self, qid: str, note: str) -> OpenQuestion | None:
        """The Inspector or transcript search could not answer (e.g. 'cover closed'). Creates a consultant follow-up."""
        q = self.questions[qid]
        q.status, q.note = "unanswerable", note
        return self._escalate(q, note)

    def _escalate(self, q: OpenQuestion, note: str) -> OpenQuestion | None:
        if q.target in {"consultant", "homeowner", "planner"}:
            return None
        follow = OpenQuestion(
            id=question_id(q.entity, q.topic, q.reason, "consultant"), entity=q.entity, topic=q.topic, reason=q.reason,
            target="consultant", question=(q.question or "") + f" Could not be answered from the data: {note}",
            allowed_values=q.allowed_values, candidate_photos=q.candidate_photos, candidate_segments=q.candidate_segments,
            asked_by=f"escalated:{q.id}", note=note,
        )
        self.questions.setdefault(follow.id, follow)
        return self.questions[follow.id]

    def _check_announced_photos(self) -> None:
        """'I'll take a photo of the nameplate' but no such photo was uploaded -> question for the consultant."""
        cats = self.context.photo_categories
        if cats is None:
            return
        present = {c for cs in cats.values() for c in cs}
        for f in self.facts.values():
            if f.topic != "evidence.photo_announced":
                continue
            # same rules as any claim: active, verified, from a mapped speaker that is not a video or a neighbour
            entity = self.entities.get(f.entity) or Entity(id=f.entity, type=entity_type(f.entity))
            if not is_eligible(f, entity, self.catalog):
                continue
            for cat in f.value if isinstance(f.value, list) else [f.value]:
                if cat in present:
                    continue
                t = fact_time(f, self.context)
                when = f" at {int(t // 60)}:{int(t % 60):02d}" if t is not None else ""
                qid = question_id(f.entity, f.topic, "announced_photo_missing", "consultant", cat)
                self.questions.setdefault(qid, OpenQuestion(
                    id=qid, entity=f.entity, topic=f.topic, reason="announced_photo_missing", target="consultant",
                    question=f"The consultant announced a photo of '{cat}'{when}, but no such photo is in the upload.",
                    allowed_values=[cat], candidate_segments=f.segments or None, asked_by="resolver",
                ))

    # ------------------------------------------------------------------------------------------- snapshot

    def configure_evidence_graph(self, links: list[dict], scopes: dict[str, str] | None = None) -> EvidenceGraph:
        """Store the graph configuration for this visit, then project current facts."""
        from copy import deepcopy

        self._graph_links = deepcopy(links)
        self._graph_scopes = dict(scopes or {})
        return self.evidence_graph

    @property
    def evidence_graph(self) -> EvidenceGraph:
        """Current graph, owned by this store. Rebuild from facts, not from stale edges."""
        from copilot.grounding.graph import EvidenceGraph

        self._evidence_graph = EvidenceGraph(self.snapshot(include_graph=False), self._graph_links or [],
                                             self._graph_scopes)
        return self._evidence_graph

    def snapshot(self, item_topic_map: list[dict] | None = None, *, include_graph: bool = True) -> dict[str, Any]:
        """Everything known about the visit, matching contracts/fact_store.schema.json."""
        claims = self.claims()
        snap: dict[str, Any] = {
            "visitId": self.visit_id,
            "topicsVersion": self.catalog.version,
            "entities": [e.dump() for e in sorted(self.entities.values(), key=lambda e: e.id)],
            "facts": [f.dump() for f in self.facts.values()],
            "claims": [c.dump() for c in claims],
            "questions": [q.dump() for q in sorted(self.questions.values(), key=lambda q: q.id)],
            "speakers": [s.dump() for s in sorted(self.speakers.values(), key=lambda s: s.label)],
            "requiredTopics": sorted(self.required_topics),
        }
        links = item_topic_map if item_topic_map is not None else self._graph_links
        if links is not None:
            snap["itemTopicMap"] = links
            if include_graph:
                from copilot.grounding.graph import EvidenceGraph

                self._evidence_graph = EvidenceGraph(snap, links, self._graph_scopes)
                snap["evidenceGraph"] = {**self._evidence_graph.dump(), "scopes": dict(self._graph_scopes)}
        return snap

    def save(self, run_dir: Path | None = None, item_topic_map: list[dict] | None = None) -> Path:
        """Write `fact_store.json` into the run folder (default out/runs/<visit>/<UTC timestamp>/)."""
        if run_dir is None:
            from copilot.config import settings

            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            run_dir = settings.runs_dir / self.visit_id / stamp
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "fact_store.json"
        # Atomic replacement: a concurrent reader never sees a half-written snapshot.
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile("w", dir=run_dir, encoding="utf-8", delete=False) as tmp:
            json.dump(self.snapshot(item_topic_map), tmp, indent=2, ensure_ascii=False)
            pending = Path(tmp.name)
        pending.replace(path)
        return path

    @classmethod
    def load(cls, path: Path, context: VisitContext | None = None, **kwargs: Any) -> FactStore:
        """Rebuild a store from a snapshot. Facts are taken as stored (not re-verified); claims are recomputed."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        kwargs.setdefault("required_topics", data.get("requiredTopics", []))
        store = cls(context or VisitContext(visit_id=data["visitId"]), **kwargs)
        for e in data["entities"]:
            store.entities[e["id"]] = Entity.model_validate(e)
            for a in e.get("aliases", []):
                store._alias[a] = e["id"]
        for s in data["speakers"]:
            store.speakers[s["label"]] = SpeakerRole.model_validate(s)
        for f in data["facts"]:
            store.facts[f["id"]] = Fact.model_validate(f)
        for q in data["questions"]:
            store.questions[q["id"]] = OpenQuestion.model_validate(q)
        store._dirty = store._keys()
        store._index_merged_ids()
        if "itemTopicMap" in data and "evidenceGraph" in data:
            # Never trust stored edges; reconstruct them from authoritative facts.
            store.configure_evidence_graph(data["itemTopicMap"], data["evidenceGraph"].get("scopes"))
        return store


def _review_rejected(f: Fact) -> bool:
    return bool(f.verification and "rejected_by_review" in f.verification.checks)


def fact_id(entity: str, topic: str, value: Any, kind: str, evidence: list[dict]) -> str:
    """Deterministic id: the same fact from a rerun gets the same id, so runs can be diffed."""
    payload = json.dumps([entity, topic, value, kind, evidence], sort_keys=True, ensure_ascii=False, default=str)
    return "f_" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]
