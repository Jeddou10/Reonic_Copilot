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


@lru_cache(maxsize=4)
def load_categories(path: Path = CATEGORIES_PATH) -> tuple[Category, ...]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return tuple(Category(c["id"], c["title"], c["description"]) for c in data["categories"])


def category_ids(path: Path = CATEGORIES_PATH) -> list[str]:
    return [c.id for c in load_categories(path)]


def prompt_table(path: Path = CATEGORIES_PATH) -> str:
    """Category list as Markdown lines, for the triage prompt."""
    return "\n".join(f"- `{c.id}`: {c.description}" for c in load_categories(path))
