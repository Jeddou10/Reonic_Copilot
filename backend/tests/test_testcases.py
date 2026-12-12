"""Integrity of the hand-built test visits in data/testcases/ (answer keys of the A6 eval). No network, no LLM.

Checks that need the checklist (data/raw/, gitignored) are skipped when it is missing. A real problem in an existing
visit is never fixed here: mark it xfail with the reason and report it."""
import json
from pathlib import Path

import jsonschema
import pytest

from copilot.config import REPO_ROOT
from copilot.fusion.mapping import flatten_checklist

TESTCASES = REPO_ROOT / "data" / "testcases"
SCHEMA = json.loads((REPO_ROOT / "contracts" / "expected_answers.schema.json").read_text(encoding="utf-8"))
FOLDERS = sorted(p for p in TESTCASES.iterdir() if p.is_dir() and not p.name.startswith("_"))
IDS = [p.name for p in FOLDERS]


def load(folder: Path) -> tuple[dict, dict]:
    visit = json.loads((folder / "visit.json").read_text(encoding="utf-8"))
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    return visit, expected


def checklist_items(visit: dict) -> dict[str, dict]:
    path = REPO_ROOT / visit["checklist"]
    if not path.is_file():
        pytest.skip(f"checklist {visit['checklist']} not found (data/raw/ missing?)")
    return {i["id"]: i for i in flatten_checklist(json.loads(path.read_text(encoding="utf-8")))}


def test_there_are_visits():
    assert len(FOLDERS) >= 1


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_expected_validates_and_matches_folder(folder):
    visit, expected = load(folder)
    jsonschema.Draft202012Validator(SCHEMA).validate(expected)
    assert expected["visitId"] == folder.name
    assert visit["visitId"] == folder.name
    assert visit.get("kind") in {"composed", "perturbed", "synthetic", "adversarial", "other-checklist", "voice"}
    assert isinstance(visit.get("heldOut"), bool)


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_every_flag_has_keywords(folder):
    """A flag with no keyword would match any raised flag (all() of nothing is True)."""
    _, expected = load(folder)
    empty = [i for i, f in enumerate(expected.get("flags", [])) if not [k for k in f.get("keywords", []) if k.strip()]]
    assert not empty, f"flags without keywords: {empty}"


def test_schema_rejects_a_flag_without_keywords():
    bad = {"visitId": "x", "items": {}, "flags": [{"keywords": []}]}
    errors = list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(bad))
    assert any("keywords" in [str(p) for p in e.absolute_path] for e in errors), errors


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_items_parts_and_slots_belong_to_the_checklist(folder):
    visit, expected = load(folder)
    items = checklist_items(visit)
    photos = {Path(p).name for p in visit.get("photos", [])}
    problems = []
    for item_id, exp in expected["items"].items():
        item = items.get(item_id)
        if item is None:
            problems.append(f"{item_id}: not in the checklist")
            continue
        parts = {p["id"] for p in item.get("parts", [])}
        problems += [f"{item_id}: part {p} is not a part of this item" for p in exp.get("partIds", []) if p not in parts]
        for part, files in (exp.get("slots") or {}).items():
            if part not in parts:
                problems.append(f"{item_id}: slot part {part} is not a part of this item")
            problems += [f"{item_id}: slot file {f} is not in visit.json photos" for f in files if f not in photos]
    problems += [f"mustNotFill {i}: not in the checklist" for i in expected.get("mustNotFill", []) if i not in items]
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_every_signature_is_must_not_fill(folder):
    visit, expected = load(folder)
    items = checklist_items(visit)
    signatures = {i for i, item in items.items() if item["type"] == "Signature"}
    assert signatures <= set(expected.get("mustNotFill", []))


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_must_not_fill_is_never_expected_filled(folder):
    _, expected = load(folder)
    clash = [i for i in expected.get("mustNotFill", []) if expected["items"].get(i, {}).get("status") == "filled"]
    assert not clash


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_must_not_fill_is_never_expected_with_photos_or_a_value(folder):
    """The eval counts any value on a mustNotFill item as an invention: an item the key expects with photos (or a
    value) cannot be must-not-fill at the same time."""
    _, expected = load(folder)
    items = expected["items"]
    clash = [i for i in expected.get("mustNotFill", []) if i in items
             and (any(items[i].get("slots", {}).values()) or items[i].get("value") not in (None, "", [], {}))]
    assert not clash


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_perturbed_visits_have_their_own_transcript(folder):
    visit, _ = load(folder)
    if visit["kind"] != "perturbed":
        pytest.skip("not a perturbed visit")
    assert (folder / "transcript.json").is_file()
    assert visit["transcript"] == f"data/testcases/{folder.name}/transcript.json"
    assert visit.get("changes", "").strip()


@pytest.mark.parametrize("folder", FOLDERS, ids=IDS)
def test_photos_exist(folder):
    visit, _ = load(folder)
    paths = [REPO_ROOT / p for p in visit.get("photos", [])]
    if any("data/raw" in p for p in visit.get("photos", [])) and not (REPO_ROOT / "data" / "raw").is_dir():
        pytest.skip("data/raw/ missing")
    assert [str(p) for p in paths if not p.is_file()] == []


def test_at_least_three_held_out_visits():
    held = [p.name for p in FOLDERS if load(p)[0].get("heldOut")]
    assert len(held) >= 3, held
