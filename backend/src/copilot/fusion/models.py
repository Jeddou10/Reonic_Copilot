"""Pydantic models for the Fact Store. They mirror `contracts/fact_store.schema.json`; change both together.

JSON uses camelCase (e.g. `speakerRole`), Python uses snake_case. `Model.dump()` gives the contract JSON.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

FactKind = Literal[
    "observed", "absent_observed", "measured", "stated", "estimated", "hedged", "wish", "proposal", "inferred",
    "announced",
]
SpeakerRoleName = Literal["consultant", "homeowner", "other_present", "media", "unknown"]
EvidenceType = Literal["photo", "transcript", "voice_note", "email", "ocr", "user"]
PhotoIssue = Literal[
    "blur", "dark", "reflection", "finger", "obstructed", "partial_view", "overexposed", "ai_text_artifact"
]
FactStatus = Literal["active", "superseded", "rejected"]
ClaimStatus = Literal["resolved", "conflict", "unknown", "needs_human"]
QuestionReason = Literal["missing", "conflict", "low_quality", "announced_photo_missing", "ambiguous_id", "not_given"]
QuestionTarget = Literal["inspector", "transcript", "consultant", "homeowner", "planner"]
QuestionStatus = Literal["open", "answered", "unanswerable"]
Scope = Literal["visited_property", "other_property"]


class ContractModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    def dump(self) -> dict[str, Any]:
        """Contract JSON (camelCase, no empty optionals)."""
        return self.model_dump(by_alias=True, exclude_none=True, mode="json")


class Region(ContractModel):
    """Box in a photo, fractions of width and height (0..1)."""

    x: float
    y: float
    w: float
    h: float


class Evidence(ContractModel):
    type: EvidenceType
    file: str | None = None
    region: Region | None = None
    segments: list[int] | None = None
    time: float | None = None
    quote: str | None = None
    author: str | None = None
    note: str | None = None


class Entity(ContractModel):
    id: str
    type: str
    label: str | None = None
    scope: Scope = "visited_property"
    aliases: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if ":" not in v or v.startswith(":") or v.endswith(":"):
            raise ValueError("entity id must look like 'type:name', e.g. 'roof:main' or 'meter:attic'")
        return v


class Verification(ContractModel):
    passed: bool
    checks: list[str] = Field(default_factory=list)
    reason: str | None = None


class ExtractedBy(ContractModel):
    stage: str
    prompt_version: str | None = None
    model: str | None = None


class FactIn(ContractModel):
    """What an extractor hands to `FactStore.record_fact`. Id, status and verification are set by the store.

    - `entity` may be omitted: it defaults to '<topic entity type>:main'.
    - `value` may be a string in words ("seven forty"); the store normalizes it per topic.
    - `speaker_role` may be omitted for transcript facts: the store fills it from the speaker map.
    """

    topic: str
    value: Any = None
    kind: FactKind
    evidence: list[Evidence] = Field(min_length=1)
    extracted_by: ExtractedBy
    entity: str | None = None
    candidates: list[Any] | None = None
    raw: str | None = None
    unit: str | None = None
    speaker_role: SpeakerRoleName | None = None
    photo_quality: list[PhotoIssue] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0, le=1)
    supersedes: str | None = None


class Fact(ContractModel):
    id: str
    entity: str
    topic: str
    value: Any = None
    candidates: list[Any] | None = None
    raw: str | None = None
    unit: str | None = None
    kind: FactKind
    speaker_role: SpeakerRoleName | None = None
    evidence: list[Evidence] = Field(min_length=1)
    photo_quality: list[PhotoIssue] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    supersedes: str | None = None
    status: FactStatus = "active"
    verification: Verification | None = None
    extracted_by: ExtractedBy

    def dump(self) -> dict[str, Any]:
        out = super().dump()
        out["value"] = self.value  # required by the contract, may be null
        return out

    @property
    def evidence_types(self) -> set[str]:
        return {e.type for e in self.evidence}

    @property
    def source(self) -> str:
        """Coarse source used to detect photo-vs-talk disagreements: photo, talk, user or document."""
        types = self.evidence_types
        if "user" in types:
            return "user"
        if types & {"photo", "ocr"}:
            return "photo"
        if types & {"transcript", "voice_note"}:
            return "talk"
        return "document"

    @property
    def segments(self) -> list[int]:
        """Meeting-transcript segment indices. Voice-note segments are separate: see `evidence[].file`."""
        return sorted({s for e in self.evidence if e.type == "transcript" for s in (e.segments or [])})


class Claim(ContractModel):
    entity: str
    topic: str
    value: Any = None
    status: ClaimStatus
    winner: str | None = None
    fact_ids: list[str] = Field(default_factory=list)
    opposing: list[str] = Field(default_factory=list)
    superseded: list[str] = Field(default_factory=list)
    cross_source_disagreement: bool = False
    candidates: list[Any] | None = None
    rule: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    explanation: str | None = None


class OpenQuestion(ContractModel):
    id: str
    entity: str
    topic: str
    reason: QuestionReason
    target: QuestionTarget
    status: QuestionStatus = "open"
    question: str | None = None
    allowed_values: list[Any] | None = None
    candidate_photos: list[str] | None = None
    candidate_segments: list[int] | None = None
    answer_fact_id: str | None = None
    asked_by: str | None = None
    rounds: int = 0
    note: str | None = None


class SpeakerRole(ContractModel):
    label: str
    role: SpeakerRoleName
    name: str | None = None
    segments: list[int] | None = None
    first_segment: int | None = None
    confidence: float | None = None


class ItemCondition(ContractModel):
    """The item only applies when this topic's claim (on its main entity) has this value."""

    topic: str
    equals: Any


class ItemTopicLink(ContractModel):
    item_id: str
    topics: list[str]
    entity_selector: str | None = None
    value_map: dict[str, str] | None = None
    note: str | None = None
    path: str | None = None
    item_type: str | None = None
    title: str | None = None
    only_if: ItemCondition | None = None
    partial_fill: bool | None = None


class WriteResult(BaseModel):
    """Answer of `record_fact`. `ok=False` always comes with reasons the agent can act on."""

    ok: bool
    fact_id: str | None = None
    status: FactStatus | None = None
    duplicate: bool = False
    reasons: list[str] = Field(default_factory=list)
