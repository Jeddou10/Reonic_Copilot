"""Versioned replay inputs for one completed, grounded installer memo."""
from pydantic import BaseModel, Field

from copilot.fusion import FactStore
from copilot.fusion.models import FactIn
from copilot.transcript.voice_notes import VoiceNoteTranscript


class MemoEvidence(BaseModel):
    version: int = Field(default=1, ge=1, le=1)
    file: str
    transcript: VoiceNoteTranscript
    facts: list[FactIn]

    def apply(self, store: FactStore) -> set[str]:
        if self.file in store.context.voice_notes:
            raise ValueError("Voice note evidence name is already in this visit")
        store.context.add_voice_note(self.file, self.transcript.model_dump(by_alias=True, exclude_none=True))
        ids: set[str] = set()
        for fact in self.facts:
            if (fact.extracted_by.stage != "transcript_analyst"
                    or any(e.type != "voice_note" or e.file != self.file for e in fact.evidence)
                    or (fact.supersedes and fact.supersedes not in ids)):
                raise ValueError("Voice note replay contains evidence outside this recording")
            result = store.record_fact(fact)
            if not result.ok or result.fact_id is None:
                raise ValueError("Saved voice note evidence no longer passes verification")
            ids.add(result.fact_id)
        return {fact.topic for fact in self.facts}
