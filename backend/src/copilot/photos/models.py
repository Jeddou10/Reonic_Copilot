"""Shapes of photo triage (stage 2). Contract: docs/OUTPUT_CONTRACT.md (PhotoAnalysis) and
contracts/filled_checklist.schema.json (PhotoSummary). Category ids come from contracts/photo_categories.json."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from copilot.fusion.models import ContractModel, PhotoIssue
from copilot.photos.taxonomy import category_ids

CategoryId = Literal[tuple(category_ids())]  # type: ignore[valid-type]
Usable = Literal["good", "degraded", "unusable"]
Confidence = Literal["low", "medium", "high"]


# ---------------------------------------------------------------------------------- what the vision model returns
# No defaults: structured outputs need every field present. Keep this schema narrow.

class VLMIssue(BaseModel):
    type: PhotoIssue
    affects_subject: bool = Field(description="True if the problem hides or spoils the main subject of the photo")


class TriageVLM(BaseModel):
    primary_category: CategoryId
    secondary_categories: list[CategoryId] = Field(description="At most two other categories the photo also shows")
    description: str = Field(description="One factual sentence about what is visible, at most 200 characters")
    subject_visible: Literal["full", "partial", "not_visible"]
    issues: list[VLMIssue]
    usable: Usable
    confidence: Confidence


# ---------------------------------------------------------------------------------- what triage outputs

class TriagedBy(ContractModel):
    stage: str = "triage"
    model: str | None = None
    prompt_version: str | None = None
    escalations: list[str] = Field(default_factory=list)
    """Why the escalation cascade asked a stronger rung (empty when the cheap model was trusted)."""
    needs_human: bool = False
    """True when no rung of the cascade was sure: category and quality are shown, not trusted."""


class PhotoQuality(ContractModel):
    blur_score: float
    brightness: float
    metrics: dict[str, float] = Field(default_factory=dict)
    issues: list[PhotoIssue] = Field(default_factory=list)
    usable: Usable = "degraded"
    notes: list[str] = Field(default_factory=list)


class PhotoAnalysis(ContractModel):
    file: str
    sha256: str
    category: str
    categories: list[str]
    description: str = ""
    quality: PhotoQuality
    confidence: Confidence = "low"
    triaged_by: TriagedBy = Field(default_factory=TriagedBy)

    def summary(self) -> dict[str, Any]:
        """`PhotoSummary` for the FilledChecklist (slots are added by the slot assigner)."""
        q = self.quality
        return {"file": self.file, "category": self.category, "categories": self.categories,
                "description": self.description,
                "quality": {"blurScore": q.blur_score, "brightness": q.brightness, "issues": list(q.issues),
                            "usable": q.usable}}
