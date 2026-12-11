"""Photo category contract: consistent with the topic catalog, the photo catalog and the output schema."""
import json

from copilot.config import REPO_ROOT, settings
from copilot.photos.taxonomy import FALLBACK, category_ids, load_categories, prompt_table


def test_ids_unique_and_described():
    cats = load_categories()
    ids = [c.id for c in cats]
    assert len(ids) == len(set(ids))
    assert FALLBACK in ids
    for c in cats:
        assert c.id == c.id.strip().lower() and " " not in c.id
        assert c.title and len(c.description) > 20, c.id


def test_announced_photo_values_are_categories():
    """The Fact Store's announced-photo check compares these values with triage categories."""
    topics = json.loads((REPO_ROOT / "contracts" / "topics.json").read_text(encoding="utf-8"))
    announced = next(t for t in topics["topics"] if t["key"] == "evidence.photo_announced")
    assert set(announced["values"]) <= set(category_ids())


def test_photo_catalog_categories_are_known():
    catalog = json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))
    assert {e["category"] for e in catalog} <= set(category_ids())


def test_photo_issue_values_match_fact_store_schema():
    """Triage issues feed Fact.photoQuality, so they must be the schema's PhotoIssue values."""
    from typing import get_args

    from copilot.fusion.models import PhotoIssue

    schema = json.loads((REPO_ROOT / "contracts" / "fact_store.schema.json").read_text(encoding="utf-8"))
    enum = schema["$defs"]["Fact"]["properties"]["photoQuality"]["items"]["enum"]
    assert set(enum) == set(get_args(PhotoIssue))


def test_output_schema_photo_summary_has_triage_fields():
    schema = json.loads((REPO_ROOT / "contracts" / "filled_checklist.schema.json").read_text(encoding="utf-8"))
    props = schema["$defs"]["PhotoSummary"]["properties"]
    assert {"category", "categories", "description", "quality"} <= set(props)
    assert (props["categories"]["minItems"], props["categories"]["maxItems"]) == (1, 3)
    assert props["quality"]["properties"]["usable"]["enum"] == ["good", "degraded", "unusable"]


def test_prompt_table_lists_every_category():
    table = prompt_table()
    for cid in category_ids():
        assert f"`{cid}`" in table
