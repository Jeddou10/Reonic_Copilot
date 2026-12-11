"""Stage 8: deterministic verifier. Verbatim quote checks, file and option id validity, status rules,
signature and personal-data rules. Rules: .claude/skills/evidence-grounding/SKILL.md. Task A4.
Fact-level invariants already run on entry (copilot.fusion.verify); this stage checks final answers against the facts
they cite (`store.fact`, `facts_for_segment`, `facts_for_photo`) and calls `store.reject_fact` on failures."""
