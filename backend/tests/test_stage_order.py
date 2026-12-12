"""Stage order: products the customer declines in the conversation (stage 5) reach photo slot assignment (stage 3).
The product-scope topics come only from talk, so transcript facts must be in the Fact Store before slots run.
No network: a fake text model answers the transcript analyst."""
import json
from types import SimpleNamespace

from copilot import pipeline
from copilot.config import REPO_ROOT, Settings
from copilot.llm import LLM
from copilot.transcript.models import RoleBatch

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
SAID = "We do not want a heat pump, only the solar panels."


def _llm(tmp_path):
    def text(**kwargs):
        job, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        anchor = {"turn": job["turns"][0]["turn"], "quote": job["turns"][0]["text"]}
        if schema is RoleBatch:
            body = {"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]}
        else:
            body = {"facts": [{"topic": "customer.wants_heat_pump", "object_key": "main", "scope": "visited_property",
                               "kind": "stated", "value": False, "unit": None, "evidence": anchor,
                               "context": None, "replaces": None}]}
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    config = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", copilot_text_model="fake-text",
                      copilot_tracing=False, copilot_text_price_in_per_m=2, copilot_text_price_out_per_m=10)
    return LLM(config, client=SimpleNamespace(responses=SimpleNamespace(parse=text)))


def test_declined_product_from_talk_makes_its_photo_slots_not_applicable(tmp_path):
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 3, "text": SAID}]}), encoding="utf-8")
    visit = pipeline.VisitInput.from_paths("declined", CHECKLIST, [], meeting)
    res = pipeline.run_visit(visit, mode="model", llm=_llm(tmp_path), double_check=False, inspect=False,
                             out_root=None)

    claim = res.store.claim("customer:main", "customer.wants_heat_pump")
    assert claim is not None and claim.value is False and claim.status == "resolved"
    stages = [s["stage"] for s in res.run["stages"]]
    assert stages.index("transcript_facts") < stages.index("slots")
    assert stages.index("transcript_facts") < stages.index("fact_verification") < stages.index("item_answering")
    assert stages.index("photo_facts") < stages.index("fact_verification") < stages.index("flag_rules")

    hp_items = {iid for iid, topic in res.item_map.scopes.items() if topic == "customer.wants_heat_pump"}
    hp_image = [i["id"] for i in res.items if i["id"] in hp_items and i["type"] == "Image"]
    assert hp_image, "the example checklist has heat-pump photo items"
    for iid in hp_image:
        assert res.filled["items"][iid]["status"] == "not_applicable", iid
    flagged = {i for f in res.filled["flags"] for i in f.get("itemIds", []) if f["id"].startswith("photo-missing-")}
    assert not flagged & set(hp_image)
    asked = {i for q in res.filled["followUps"] for i in q.get("itemIds", [])}
    assert not asked & set(hp_image)
    assert res.run["contractErrors"] == []
