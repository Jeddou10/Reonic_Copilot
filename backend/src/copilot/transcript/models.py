"""Internal Structured Outputs; candidates are not Fact Store records."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from copilot.fusion.models import SpeakerRoleName


class CandidateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Anchor(CandidateModel):
    turn: str
    quote: str


class RoleCandidate(CandidateModel):
    label: str
    role: SpeakerRoleName
    anchors: list[Anchor]


class RoleBatch(CandidateModel):
    roles: list[RoleCandidate]


class FactCandidate(CandidateModel):
    topic: str
    object_key: str | None
    scope: Literal["visited_property", "other_property", "unknown"]
    kind: Literal["stated", "measured", "estimated", "hedged", "wish", "announced", "proposal"]
    value: str | bool | int | float
    unit: str | None
    evidence: Anchor
    context: Anchor | None
    replaces: Anchor | None


class FactBatch(CandidateModel):
    facts: list[FactCandidate]
