# A4b: derived evidence graph

This deliberately small extension runs after both transcript and photo fact extraction and before C4.
On planner edits and added photos, Refine reruns it through answer_and_check.
The audit mutates the Fact Store only by rejecting physically impossible facts; it keeps their history.
FactStore and its JSON schema remain unchanged. The graph is a point-in-time
projection of store.snapshot(), built inside grounding; it is not a second
database or a persisted FactStore field. The run's verification.json is an
optional diagnostic artifact, not a source of truth.

- The existing FactStore write gate checks evidence, numeric round-trips and
  speaker roles. A4b only adds hard physical domain checks.
- Named cross-topic constraints check resolved, undisputed claims on the same
  entity. Currently there is one rule: solar thermal absent with positive
  collector count. Keep both facts; produce a conflict flag and follow-up
  with the supporting evidence, even if neither topic is mapped to a field.
- C4 alone writes ItemAnswers, including partial Freetext and its unsure
  claims. A4b does not render, replace or verify C4 answers a second time.
  The existing final grounding stage validates all answers and flags.
- Graph traversal can identify potentially affected items (topic-level
  over-approximation). No automatic live API or streaming writer yet.
  After C2/C4 land, rebuild after each accepted observation or correction,
  call the real C4 answer writer, run final grounding, and publish changed
  answers and flags. The shared Refine path already refreshes graph findings
  on edits and new photos. No new public contract is needed for this PR.
- Optional NLI and the previous temporary live renderer are deferred.

## Evaluation (maximum five metrics)

For the future integrated live pipeline: verification precision and recall
(correct value and status), conflict recall, P95 update latency, and new
verification API cost per visit. This extension adds no model calls. No
latency or accuracy claims without a measured labelled evaluation.

Run from backend: uv run ruff check . ; uv run pytest -m "not llm".
