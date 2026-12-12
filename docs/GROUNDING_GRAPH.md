# Live evidence graph (A4 extension)

## Architecture and ownership

There is one authoritative FactStore per visit. Its evidence_graph property
projects source -> fact -> claim -> topic -> checklist item, including correction,
opposition, condition and scope edges. The graph lives in the FactStore, not
in a separate database. A snapshot contains evidenceGraph and itemTopicMap;
load reconstructs the edges from the stored facts, not from stale edge data.
Original transcript and photo sources must be supplied again when restoring
a visit. The graph is rebuilt from the store on access; this is not incremental
edge mutation. Graph reachability identifies potentially affected items, and
the live interface emits only changed answers. No new required dependencies.

Existing A4 grounding (grounding/verifier.py) stays intact and runs on final
answers and flags. graph_verifier.py adds source, numeric and cross-topic checks
before C4, and verifies that selected option ids match resolved claims. A first
cross-topic invariant catches a solar thermal system reported absent with a
positive collector count on that same entity. It does not invent installation
constraints or assume facts about another property.

## Integration

Extractors supply existing FactIn objects/dicts. Register original sources
before submitting facts; a generated caption is not a second independent
observation of the original photo. The optional SemanticJudge accepts
(premise text, Fact dictionary) and returns supported/contradicted/unknown.
An unsupported template, low confidence or model failure is review, not
confirmation. The default configuration is deterministic; NLI is optional
and requires a local checkpoint with explicit NLI labels (no automatic downloads).
No additional OpenAI API call or spend is introduced.

C4 can call report.draft(store, item_map, item_id), report.evidence(fact_ids)
and report.flags_and_followups(). The final guard is verify_answers followed
by the existing grounding.verify. The report's graph is a point-in-time
projection. Recompute the report after changes.

Live example (existing store, item map and flattened checklist):

    from copilot.grounding import LiveVerifier, StreamingFactWriter
    session = LiveVerifier(store, item_map, items, persist_dir=run_dir)
    index = session.append_segment("There is no solar thermal system.", "A", 12.0)
    session.set_speaker("A", "homeowner")
    event = session.submit_fact({
        "topic": "solar_thermal.present", "value": False, "kind": "stated",
        "evidence": [{"type": "transcript", "segments": [index],
                      "quote": "There is no solar thermal system."}],
        "extractedBy": {"stage": "transcript"}, "confidence": .95,
    })

Use one session for the entire visit. API transport (WebSocket or SSE), connection
auth, and raw-source persistence belong to A5/D3. Use StreamingFactWriter(session,
publish) for extractors that already call record_fact. run_visit(on_update=publish)
demonstrates streaming photo-fact writes. Future transcript extraction must use
the same writer; audio streaming and image slot updates are separate tasks.

Event: visitId, revision, items (changed ItemAnswer replacements keyed by id),
removedItemIds, flags and followUps (full graph-specific lists), optional write
(WriteResult). On reconnect call snapshot() for a full state. Only apply events
newer than the client's revision. Merge graph flags by namespace with other
pipeline flags. A conflict can retract an earlier filled answer. Atomic snapshot
replacement is enabled by persist_dir. The per-visit lock serializes submissions;
avoid writes directly to the shared store during a live session. Callbacks run
on the producer thread and should enqueue, not block.

Image slots remain owned by B3; unmapped fields remain owned by C4.
The live path renders mapped choices and deterministic typed freetext, not
arbitrary generated prose. The existing final checklist schema stays unchanged.
The optional graph field in the FactStore schema is backwards compatible.

## Five pitch metrics

| Metric | Definition |
|---|---|
| Verification precision | Correct supported filled decisions / all filled decisions (including value equality) |
| Verification recall | Correct supported filled decisions / all expected supported filled decisions |
| Conflict recall | Correctly detected labelled conflicts / all labelled conflicts |
| P95 live-update latency | 95th percentile of submit-to-updated-state time in milliseconds |
| API cost / visit | New verification-model spend per visit; excludes extraction, local compute and hosting |

Run:

    cd backend
    uv run pytest tests/test_grounding_graph.py tests/test_grounding.py tests/test_pipeline.py
    uv run python ../eval/benchmark_grounding.py
    uv run pytest

The synthetic benchmark exercises fill -> conflict -> correction and an invalid
numeric claim. Report sample sizes with metrics; this is a smoke benchmark.
For the pitch measure the same five metrics on independently labelled visits,
not the development fixture. No measured results are claimed by this commit.
