"""Stage 6: the Fact Store and the resolver (tasks C0 and C3). Design: docs/FACT_STORE.md.

Every extractor writes facts here through `FactStore.record_fact`; only code turns facts into claims. Contracts:
`contracts/topics.json` (what can be known) and `contracts/fact_store.schema.json` (record shapes).
How to use it from another stage: `.claude/skills/fact-store/SKILL.md`.

    from copilot.fusion import FactStore, VisitContext
    store = FactStore(VisitContext.from_files(transcript_path, photo_paths, visit_id="t1"))
    store.set_speaker("Speaker 1", "consultant")
    result = store.record_fact({"topic": "roof.tile_type", "value": "frankfurt_pan", "kind": "observed",
                                "evidence": [{"type": "photo", "file": "x.jpeg"}],
                                "extractedBy": {"stage": "photo_inspector"}})
    claim = store.claim("roof:main", "roof.tile_type")
"""
from copilot.fusion.compare import TextJudge, agree
from copilot.fusion.context import Segment, VisitContext
from copilot.fusion.items import ItemDraft, ItemTopicMap, draft_for_item, select_claims
from copilot.fusion.models import (
    Claim,
    Entity,
    Evidence,
    ExtractedBy,
    Fact,
    FactIn,
    ItemTopicLink,
    OpenQuestion,
    Region,
    SpeakerRole,
    Verification,
    WriteResult,
)
from copilot.fusion.resolve import ResolveSettings, resolve_topic
from copilot.fusion.store import FactStore, fact_id
from copilot.fusion.topics import Topic, TopicCatalog, default_catalog

__all__ = [
    "Claim",
    "Entity",
    "Evidence",
    "ExtractedBy",
    "Fact",
    "FactIn",
    "FactStore",
    "ItemDraft",
    "ItemTopicLink",
    "ItemTopicMap",
    "OpenQuestion",
    "Region",
    "ResolveSettings",
    "Segment",
    "SpeakerRole",
    "TextJudge",
    "Topic",
    "TopicCatalog",
    "Verification",
    "VisitContext",
    "WriteResult",
    "agree",
    "default_catalog",
    "draft_for_item",
    "fact_id",
    "resolve_topic",
    "select_claims",
]
