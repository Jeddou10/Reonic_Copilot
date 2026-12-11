"""Stage 10: user corrections and added photos, dependency graph, incremental recompute. Task D3 with A.
A user edit is `store.record_user_correction(topic, value, author=...)` (beats everything, the latest edit wins, and it
settles a conflict); `store.claims()` then recomputes only the changed entity and topic. Skill: fact-store."""
