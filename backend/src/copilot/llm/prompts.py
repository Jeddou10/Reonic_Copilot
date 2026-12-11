"""Prompt files: `<stage>/prompts/<name>.md`, first line `version: <string>`, the rest is the prompt.

The version and the full text go into the cache key, so editing a prompt never reuses stale answers.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    text: str


def load_prompt(path: Path) -> Prompt:
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].lower().startswith("version:"):
        raise ValueError(f"{path}: first line must be 'version: <string>'")
    version = lines[0].split(":", 1)[1].strip()
    if not version:
        raise ValueError(f"{path}: empty version")
    return Prompt(name=path.stem, version=version, text="\n".join(lines[1:]).strip())
