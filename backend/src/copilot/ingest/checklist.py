"""Read and validate a Reonic checklist JSON (checklist.types.ts) without raising: every problem names the file and
the item's place (block > segment > item). Any checklist built from the same blocks is accepted; nothing about the
example checklist is assumed."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from copilot.ingest.transcript import read_json

TRANSCRIPT_ONLY = {"type": "transcript-only", "blocks": []}
"""The placeholder used when no checklist is given (a transcript-only run)."""
NOT_FILLABLE = ("Title", "Description")


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def check_checklist(data: Any, name: str = "checklist") -> list[str]:
    """Problems that would crash or silently empty the pipeline (empty = usable)."""
    if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
        return [f'{name} is not a Reonic checklist (no "blocks" list)']
    problems: list[str] = []
    item_ids: list[str] = []
    part_ids: list[str] = []
    fillable = 0
    for bi, block in enumerate(data["blocks"]):
        where = f"block {bi}"
        if not isinstance(block, dict) or not isinstance(block.get("segments", []), list):
            problems.append(f"{name}: {where} is not a block with a segments list")
            continue
        for si, seg in enumerate(block.get("segments", [])):
            where = f"block {bi} > segment {si}"
            if not isinstance(seg, dict) or not isinstance(seg.get("items", []), list):
                problems.append(f"{name}: {where} is not a segment with an items list")
                continue
            for ii, item in enumerate(seg.get("items", [])):
                where = f"block {bi} > segment {si} > item {ii}"
                if not isinstance(item, dict):
                    problems.append(f"{name}: {where} is not an object")
                    continue
                if not _is_id(item.get("id")):
                    problems.append(f"{name}: {where} has no id")
                else:
                    item_ids.append(item["id"])
                if not _is_id(item.get("type")):
                    problems.append(f"{name}: {where} has no type")
                elif item["type"] not in NOT_FILLABLE:
                    fillable += 1
                parts = item.get("parts", [])
                if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
                    problems.append(f"{name}: {where} has parts that are not a list of objects")
                    continue
                part_ids += [p["id"] for p in parts if _is_id(p.get("id"))]
    problems += [f"{name}: item id {i} is used more than once" for i in sorted({i for i in item_ids
                                                                                  if item_ids.count(i) > 1})]
    problems += [f"{name}: part id {i} is used more than once" for i in sorted({i for i in part_ids
                                                                                  if part_ids.count(i) > 1})]
    if fillable == 0 and not problems:
        problems.append(f"{name} has no items to fill (only titles and descriptions, or none at all)")
    return problems


def load_checklist(path: Path) -> tuple[dict | None, list[str]]:
    """(checklist, problems). Never raises; the checklist is None when it has problems."""
    path = Path(path)
    if not path.is_file():
        return None, [f"checklist not found: {path}"]
    data, _bom, problems = read_json(path)
    problems = problems or check_checklist(data, path.name)
    return (None if problems else data), problems
