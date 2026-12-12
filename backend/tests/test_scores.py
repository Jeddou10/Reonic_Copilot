"""copilot.scores: online evaluation signals (code only) and how they reach the visit's Langfuse trace.
No network: a fake Langfuse client records the scores."""
from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace

import pytest

from copilot.config import REPO_ROOT, Settings
from copilot.llm import LLM, Tracer
from copilot.scores import answer_key, correction_scores, incomplete_sources, safe_scores, visit_scores

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"


def by_name(scores):
    return {s.name: s for s in scores}


def item(iid, kind, status, value=None):
    return {"itemId": iid, "type": kind, "status": status, "value": value}


# ------------------------------------------------------------------------------------------------ P0, pure

def test_visit_scores_from_run_and_checklist():
    run = {"grounding": {"evidenceChecked": 40, "evidenceDropped": 2, "answersRemoved": 1},
           "contractErrors": ["items.x: bad"], "stages": [], "photos": {}, "photoFacts": {}, "voiceNotes": []}
    filled = {"items": {
        "a": item("a", "Radio", "filled"), "b": item("b", "Freetext", "missing"),
        "c": item("c", "Radio", "conflict"), "d": item("d", "Image", "not_applicable"),
        "e": item("e", "Signature", "needs_human"), "f": item("f", "Freetext", "needs_human")}}
    s = by_name(visit_scores(run, filled))
    assert s["evidence_dropped"].value == 2 and s["answers_removed"].value == 1
    assert s["contract_errors"].value == 1 and "items.x" in s["contract_errors"].comment
    # 4 items apply (signature and not_applicable left out), 3 of them still open
    assert s["items_open_share"].value == 0.75 and s["items_open_share"].metadata == {"open": 3, "applicable": 4}
    assert s["sources_incomplete"].value == 0 and s["sources_incomplete"].data_type == "BOOLEAN"


def test_incomplete_sources_names_each_gap():
    run = {"stages": [{"stage": "transcript_facts", "errors": 2, "windows": 10, "completedWindows": 8}],
           "photoFacts": {"failed": ["a.jpeg"]}, "photos": {"modelFailed": ["b.jpeg", "c.jpeg"]},
           "voiceNotes": [{"status": "ready"}, {"status": "failed"}]}
    gaps = incomplete_sources(run)
    assert gaps == ["transcript: 8 of 10 windows read", "photo facts failed on 1 photo(s)",
                    "triage failed on 2 photo(s)", "1 voice note(s) not transcribed"]
    skipped = {"stages": [{"stage": "transcript_facts", "status": "skipped", "note": "no transcript sources"}]}
    assert incomplete_sources(skipped) == []  # no transcript given is not a gap


# ------------------------------------------------------------------------------------------------ P1, pure

def test_answer_key_ignores_labels_order_and_spacing():
    a = item("r", "Checkbox", "filled", {"partIds": ["x", "y"], "labels": ["X", "Y"]})
    b = item("r", "Checkbox", "filled", {"partIds": ["y", "x"], "labels": ["Why", "Ex"]})
    assert answer_key(a) == answer_key(b)
    assert answer_key(item("t", "Freetext", "filled", {"text": "300  L"})) == \
        answer_key(item("t", "Freetext", "filled", {"text": "300 L"}))
    assert answer_key(None) == (None, "null")


def test_correction_scores_first_edit_only():
    computed = {"kept": item("kept", "Radio", "filled", {"partIds": ["yes"], "labels": ["Yes"]}),
                "wrong": item("wrong", "Radio", "filled", {"partIds": ["yes"]}),
                "open": item("open", "Freetext", "missing"),
                "again": item("again", "Radio", "filled", {"partIds": ["no"]})}
    planner = {"kept": item("kept", "Radio", "filled", {"partIds": ["yes"], "labels": ["yes"]}),
               "wrong": item("wrong", "Radio", "filled", {"partIds": ["no"]}),
               "open": item("open", "Freetext", "filled", {"text": "71 cm"}),
               "again": item("again", "Radio", "filled", {"partIds": ["yes"]})}
    items = {i: {"id": i, "title": f"Item {i}", "type": computed[i]["type"]} for i in computed}
    scores = correction_scores(computed, {"again"}, planner, ["kept", "wrong", "wrong", "open", "again"], items)
    got = {s.metadata["itemId"]: s for s in scores}
    assert set(got) == {"kept", "wrong", "open"}  # a re-edit of the planner's own answer is not a signal
    assert got["kept"].value == 0 and "kept our answer" in got["kept"].comment
    assert got["wrong"].value == 1 and got["wrong"].metadata["before"] == "filled"
    assert got["open"].value == 1 and got["open"].metadata["before"] == "missing"
    assert all(s.name == "answer_corrected" and s.data_type == "BOOLEAN" for s in scores)


# ------------------------------------------------------------------------------------------------ end to end

class ScoringLangfuse:
    """Fake client: observations are no-ops, the trace id is fixed, scores are recorded."""

    def __init__(self):
        self.scores: list[dict] = []

    @contextlib.contextmanager
    def start_as_current_observation(self, **kwargs):
        yield SimpleNamespace(update=lambda **kw: None)

    def get_current_trace_id(self):
        return "trace-1"

    def get_trace_url(self, *, trace_id=None):
        return f"https://langfuse.example/trace/{trace_id}"

    def create_score(self, **kwargs):
        self.scores.append(kwargs)

    def flush(self):
        pass


def _talk_llm(tmp_path, lf):
    from copilot.transcript.models import RoleBatch

    def text(**kwargs):
        job, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        anchor = {"turn": job["turns"][0]["turn"], "quote": job["turns"][0]["text"]}
        body = ({"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]} if schema is RoleBatch else
                {"facts": [{"topic": "customer.wants_heat_pump", "object_key": "main", "scope": "visited_property",
                            "kind": "stated", "value": False, "unit": None, "evidence": anchor, "context": None,
                            "replaces": None}]})
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    c = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", copilot_text_model="fake-text",
                 copilot_text_price_in_per_m=2, copilot_text_price_out_per_m=10)
    tracer = Tracer(c, lf) if lf is not None else Tracer(c)  # no keys in c: tracing off
    return LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=text)), tracer=tracer)


def test_visit_trace_gets_p0_scores_and_refine_scores_the_correction(tmp_path):
    if not CHECKLIST.exists():
        pytest.skip("organizer checklist not unpacked (data/raw)")
    from copilot import pipeline
    from copilot.refine import Edit, refine

    lf = ScoringLangfuse()
    llm = _talk_llm(tmp_path, lf)
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 3,
                                                 "text": "We do not want a heat pump."}]}), encoding="utf-8")
    visit = pipeline.VisitInput.from_paths("scored", CHECKLIST, [], meeting)
    res = pipeline.run_visit(visit, mode="model", llm=llm, double_check=False, inspect=False, out_root=None)

    assert res.run["trace"] == {"id": "trace-1", "url": "https://langfuse.example/trace/trace-1"}
    p0 = {s["name"]: s for s in lf.scores}
    assert set(p0) == {"evidence_dropped", "answers_removed", "contract_errors", "items_open_share",
                       "sources_incomplete"}
    assert all(s["trace_id"] == "trace-1" for s in lf.scores)
    assert p0["contract_errors"]["value"] == 0 and 0 <= p0["items_open_share"]["value"] <= 1

    # the planner sets a Radio item the pipeline answered with another option (or left open): one correction
    radio = next(i for i in res.items if i["type"] == "Radio" and len(i.get("parts", [])) >= 2)
    ours = (res.filled["items"].get(radio["id"]) or {}).get("value") or {}
    other = next(p["id"] for p in radio["parts"] if p["id"] not in (ours.get("partIds") or []))
    lf.scores.clear()
    new, _ = refine(res, [Edit(radio["id"], "Planner", {"partIds": [other]})], mode="model", llm=llm)
    assert [s["name"] for s in lf.scores] == ["answer_corrected"]
    assert lf.scores[0]["trace_id"] == "trace-1" and lf.scores[0]["value"] == 1.0
    assert lf.scores[0]["metadata"]["itemId"] == radio["id"]
    assert new.run["refine"]["answersCorrected"] == 1 and new.run["trace"]["id"] == "trace-1"

    # editing the same item again is the planner changing their own answer: no new signal
    lf.scores.clear()
    refine(new, [Edit(radio["id"], "Planner", {"partIds": [radio["parts"][0]["id"]]})], mode="model", llm=llm)
    assert lf.scores == []


def test_untraced_visit_sends_no_scores(tmp_path):
    if not CHECKLIST.exists():
        pytest.skip("organizer checklist not unpacked (data/raw)")
    from copilot import pipeline

    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 3, "text": "No heat pump."}]}),
                       encoding="utf-8")
    llm = _talk_llm(tmp_path, None)
    assert not llm.tracer.enabled
    visit = pipeline.VisitInput.from_paths("plain", CHECKLIST, [], meeting)
    res = pipeline.run_visit(visit, mode="model", llm=llm, double_check=False, inspect=False, out_root=None)
    assert "trace" not in res.run


def test_a_scoring_bug_never_fails_the_run(caplog):
    def broken(*_):
        raise KeyError("items")

    assert safe_scores(broken, {}, {}) == []
    assert "online scores skipped" in caplog.text
    assert safe_scores(visit_scores, {"stages": []}, {"items": {}})  # the normal path still scores
