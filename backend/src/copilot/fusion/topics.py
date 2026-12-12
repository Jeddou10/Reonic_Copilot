"""The topic catalog (`contracts/topics.json`): what can be known, how values look and how they are compared."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator
from pydantic.alias_generators import to_camel

from copilot.config import REPO_ROOT

TOPICS_PATH = REPO_ROOT / "contracts" / "topics.json"
PHOTO_CATEGORIES_PATH = REPO_ROOT / "contracts" / "photo_categories.json"
OTHER_PREFIX = "other."
AGGREGATES = {"min"}
"""How several disagreeing values on one single-valued number topic combine; `min`: the lowest of the strongest
facts wins (the lowest point of a delivery path), instead of a later statement replacing an earlier one."""


class Topic(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore", frozen=True)

    key: str
    entity: str
    value_type: str  # bool | number | enum | text | id | date
    sources: list[str]
    compare: str  # exact_id | enum | number | presence | text | none
    eligible_kinds: list[str]
    cardinality: str  # single | multi
    aggregate: str | None = None  # None | min (see AGGREGATES)
    object_id: bool = False
    """The id names one physical object (a meter's number): a different id is another object, never a correction."""
    personal_data: bool = False
    absence_is_local: bool = False
    """Presence of a system that can be out of a photo's frame (a balcony PV kit, collectors on another roof face):
    when someone says it exists, photos that did not see it rank below that statement and do not dispute it."""
    consultant_decides: bool = False
    """The answer is the consultant's own technical call (do the meters need merging?): the consultant saying what
    they would do ("then we'd merge those into one") states it, so the transcript analyst does not refuse it as a
    mere suggestion. Only for talk topics that take `stated` facts; never for customer wishes."""
    unit: str | None = None
    values: list[str] | None = None
    tolerance: float | None = None
    buckets: list[str] | None = None
    special: list[str] | None = None
    flags: list[str] | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _check_aggregate(self) -> Topic:
        if self.object_id and self.value_type != "id":
            raise ValueError(f"{self.key}: objectId needs an id topic")
        if self.absence_is_local and self.compare != "presence":
            raise ValueError(f"{self.key}: absenceIsLocal needs a presence topic")
        if self.consultant_decides and (self.entity == "customer" or "talk" not in self.sources
                                        or "stated" not in self.eligible_kinds):
            raise ValueError(f"{self.key}: consultantDecides needs a talk topic with stated facts, not a customer one")
        if self.aggregate is None:
            return self
        if self.aggregate not in AGGREGATES:
            raise ValueError(f"{self.key}: unknown aggregate '{self.aggregate}' (allowed: {', '.join(sorted(AGGREGATES))})")
        if self.value_type != "number" or self.cardinality != "single":
            raise ValueError(f"{self.key}: aggregate '{self.aggregate}' needs a single-valued number topic")
        return self

    @property
    def multi(self) -> bool:
        return self.cardinality == "multi"

    @property
    def is_year(self) -> bool:
        return self.key.endswith("_year")

    def default_entity(self) -> str:
        return f"{self.entity}:main"

    def bucket_of(self, value: Any) -> str | None:
        """Checklist bucket of a number value (e.g. 7.4 -> '5-10'), or the special value itself."""
        if not self.buckets or value is None:
            return None
        if isinstance(value, str):
            return value if value in self.buckets else None
        for bucket in self.buckets:
            if _in_bucket(float(value), bucket):
                return bucket
        return None


def _in_bucket(v: float, bucket: str) -> bool:
    b = bucket.replace(" ", "")
    try:
        if b.startswith("<"):
            return v < float(b[1:])
        if b.startswith(">"):
            return v > float(b[1:])
        if "-" in b:
            lo, hi = b.split("-", 1)
            return float(lo) <= v <= float(hi)
    except ValueError:
        return False
    return False


class TopicCatalog:
    def __init__(self, data: dict[str, Any]):
        self.version: str = data["version"]
        self.precedence: list[str] = data["precedence"]
        self.never_eligible: dict[str, list[str]] = data["neverEligible"]
        self.compare_methods: dict[str, str] = data["compareMethods"]
        self.topics: dict[str, Topic] = {t["key"]: Topic.model_validate(t) for t in data["topics"]}

    @classmethod
    def load(cls, path: Path = TOPICS_PATH) -> TopicCatalog:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def get(self, key: str) -> Topic | None:
        return self.topics.get(key)

    def __contains__(self, key: str) -> bool:
        return key in self.topics

    def keys(self) -> list[str]:
        return list(self.topics)


@lru_cache(maxsize=1)
def default_catalog() -> TopicCatalog:
    return TopicCatalog.load()


@lru_cache(maxsize=1)
def photo_category_keys() -> tuple[str, ...]:
    """The photo category vocabulary (contracts/photo_categories.json), shared by triage, topics and the catalog."""
    data = json.loads(PHOTO_CATEGORIES_PATH.read_text(encoding="utf-8"))
    return tuple(c["id"] for c in data["categories"])
