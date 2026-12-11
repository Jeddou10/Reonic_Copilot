"""Stage 5: speaker role inference, transcript fact extraction with segment indices, speech-to-text for voice notes. Tasks C1, C2, C6.
Writes to the Fact Store: `store.set_speaker(...)` for every speaker label, then `store.record_fact(...)` with transcript
evidence (segments + verbatim quote). Answers `store.open_questions("transcript")`. Skill: fact-store."""
