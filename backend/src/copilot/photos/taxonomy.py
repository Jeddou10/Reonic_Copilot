"""Photo categories from `contracts/photo_categories.json`. Triage, slot assignment and the Fact Store share them."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from copilot.config import REPO_ROOT

CATEGORIES_PATH = REPO_ROOT / "contracts" / "photo_categories.json"
FALLBACK = "other"


@dataclass(frozen=True)
class Category:
    id: str
    title: str
    description: str
    presence_topic: str | None = None
    """The presence topic (contracts/topics.json) that says whether the house has what this category shows."""


@lru_cache(maxsize=4)
def load_categories(path: Path = CATEGORIES_PATH) -> tuple[Category, ...]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return tuple(Category(c["id"], c["title"], c["description"], c.get("presenceTopic")) for c in data["categories"])


def presence_topics(path: Path = CATEGORIES_PATH) -> dict[str, str]:
    """Category id -> its presence topic, for the categories that have one (solar thermal, existing PV, wallbox)."""
    return {c.id: c.presence_topic for c in load_categories(path) if c.presence_topic}


def category_ids(path: Path = CATEGORIES_PATH) -> list[str]:
    return [c.id for c in load_categories(path)]


def prompt_table(path: Path = CATEGORIES_PATH) -> str:
    """Category list as Markdown lines, for the triage prompt."""
    return "\n".join(f"- `{c.id}`: {c.description}" for c in load_categories(path))
