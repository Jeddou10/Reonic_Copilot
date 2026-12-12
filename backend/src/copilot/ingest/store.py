"""Create the visit's Fact Store: the checklist's items, the item-topic map built for THIS checklist at runtime (never
loaded from the example), and the VisitContext with the transcript segments, photo names and voice-note sidecars."""
from __future__ import annotations

from dataclasses import dataclass

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.items import ItemTopicMap
from copilot.fusion.mapping import MapReport, build_item_topic_map, flatten_checklist
from copilot.ingest.model import VisitInput


@dataclass
class Ingested:
    items: list[dict]
    """The flattened checklist items (copilot.fusion.mapping.flatten_checklist)."""
    item_map: ItemTopicMap
    map_report: MapReport
    store: FactStore
    """Required topics = the topics the checklist's required items need (`item_map.required_topics(items)`)."""


def create_store(visit: VisitInput) -> Ingested:
    """Stage 1's output for a usable VisitInput (`visit.problems() == []`). Raw voice notes are added to
    `store.context` later by the pipeline (they need the LLM and the run folder)."""
    items = flatten_checklist(visit.checklist)
    item_map, report = build_item_topic_map(items)
    ctx = VisitContext.from_files(visit.transcript, visit.photos, visit_id=visit.visit_id,
                                  voice_notes=visit.voice_notes or None)
    return Ingested(items, item_map, report, FactStore(ctx, required_topics=item_map.required_topics(items)))
