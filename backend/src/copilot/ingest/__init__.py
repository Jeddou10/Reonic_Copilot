"""Stage 1: load a visit (photos, transcript JSON, optional voice note audio, checklist JSON) into VisitInput.
Also builds the Fact Store: `FactStore(VisitContext.from_visit_json(path), required_topics=ItemTopicMap.load()
.required_topics(checklist_items))`. Skill: fact-store."""
