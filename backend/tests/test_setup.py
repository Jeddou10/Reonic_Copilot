"""Setup checks: data unpacked, checklist parses, catalogs consistent. No network, no LLM calls."""
import json

import pytest

from copilot.config import settings

RAW = settings.data_raw
pytestmark = pytest.mark.skipif(not (RAW / "checklist").exists(), reason="run scripts/setup_data.py first")


def test_checklist_parses_and_has_expected_shape():
    checklist = json.loads((RAW / "checklist" / "checklist.example.en.json").read_text(encoding="utf-8"))
    assert checklist["type"] == "h360Offer"
    ids = [item["id"] for b in checklist["blocks"] for s in b["segments"] for item in s["items"]]
    assert len(ids) == len(set(ids)), "item ids must be unique"


def test_transcripts_have_segments():
    for path in sorted((RAW / "transcripts").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["segments"], path.name
        assert {"timeSeconds", "speaker", "text"} <= set(data["segments"][0])


def test_photo_catalog_matches_images():
    images = {p.name for p in (RAW / "images").glob("*.jpeg")}
    catalog = json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))
    assert {e["file"] for e in catalog} == images


def test_catalog_slot_ids_exist_in_checklist():
    items = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
    image_parts = {p["id"] for i in items if i["type"] == "Image" for p in i["parts"]}
    catalog = json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))
    for entry in catalog:
        assert set(entry.get("best_slot_part_ids", [])) <= image_parts, entry["file"]


def test_topic_catalog_is_consistent():
    from copilot.config import REPO_ROOT

    catalog = json.loads((REPO_ROOT / "contracts" / "topics.json").read_text(encoding="utf-8"))
    keys = [t["key"] for t in catalog["topics"]]
    assert len(keys) == len(set(keys)), "topic keys must be unique"
    for t in catalog["topics"]:
        assert t["compare"] in catalog["compareMethods"], t["key"]
        if t["valueType"] == "enum":
            assert t.get("values"), f"enum topic without values: {t['key']}"
        if t["compare"] != "none":
            assert len(t["sources"]) >= 1, t["key"]


def test_fact_store_schema_is_valid():
    import jsonschema

    from copilot.config import REPO_ROOT

    schema = json.loads((REPO_ROOT / "contracts" / "fact_store.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
