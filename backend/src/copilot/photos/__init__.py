"""Stages 2-4: photo quality metrics (code), classification (vision model), slot assignment, photo facts. Tasks B1-B4.
Triage calls `VisitContext.set_photo_categories` (names from contracts/photo_categories.json); photo facts and OCR go to `store.record_fact(...)` with photo/ocr evidence
and `photoQuality`. The Inspector answers `store.open_questions("inspector")`. Skill: fact-store."""
