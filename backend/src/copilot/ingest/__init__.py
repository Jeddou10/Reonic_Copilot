"""Stage 1, ingest: load a visit (checklist JSON, photos, transcript JSON in Reonic format, optional voice notes) into
a validated VisitInput, then create the visit's Fact Store with `create_store(visit)`: the item-topic map is built
for THIS checklist at runtime (`build_item_topic_map(flatten_checklist(checklist))`), and the store's required topics
are the topics of the checklist's required items. Skill: fact-store. Design: docs/research/ingest.md.

Loaders never raise on bad user input: refused input is listed by `VisitInput.problems()` (run_visit refuses all of
it at once, before any work); input accepted with a change (normalised transcript, slugged visit id) is listed in
`VisitInput.warnings` and copied into run.json warnings. Photos are checked by content and every photo gets a unique,
safe evidence name (its file name); a renamed photo is a byte-for-byte copy in this load's stage folder.

- model.py       VisitInput, PHOTO_SUFFIXES (re-exported by copilot.pipeline)
- load.py        load_visit_json, load_paths, load_folder, from_uploads, slug_visit_id
- photos.py      check_photo, evidence_names, collect_photos, MAX_PHOTOS
- transcript.py  load_transcript: validate and normalise a transcript or voice-note sidecar (form only, never text)
- checklist.py   load_checklist, check_checklist
- store.py       create_store -> Ingested(items, item_map, map_report, store)
"""
from copilot.ingest.load import OUT_VISITS, from_uploads, load_folder, load_paths, load_visit_json, slug_visit_id
from copilot.ingest.model import PHOTO_SUFFIXES, VisitInput
from copilot.ingest.photos import MAX_PHOTOS, check_photo, evidence_names
from copilot.ingest.store import Ingested, create_store

__all__ = ["MAX_PHOTOS", "OUT_VISITS", "PHOTO_SUFFIXES", "Ingested", "VisitInput", "check_photo", "create_store",
           "evidence_names", "from_uploads", "load_folder", "load_paths", "load_visit_json", "slug_visit_id"]
