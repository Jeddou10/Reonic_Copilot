"""A6 eval runner metrics (eval/run_eval.py) on small hand-made FilledChecklist / expected dicts. No network, no LLM."""
import importlib.util
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import BaseModel

from copilot.config import REPO_ROOT, Settings


def _load():
    spec = importlib.util.spec_from_file_location("run_eval", REPO_ROOT / "eval" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ev = _load()
TYPES = {"radio": "Radio", "text": "Freetext", "img": "Image", "sig": "Signature", "dob": "Freetext"}


def answer(item_id, status, value=None, evidence=None):
    return {"itemId": item_id, "type": TYPES[item_id], "status": status, "value": value, "evidence": evidence or []}


def by_id(records):
    return {r["itemId"]: r for r in records}


def test_invention_via_must_not_fill():
    filled = {"items": {"dob": answer("dob", "needs_human", {"text": "11 Feb 1946"}),
                        "sig": answer("sig", "needs_human")}}
    expected = {"items": {}, "mustNotFill": ["dob", "sig"]}
    recs = by_id(ev.score_items(filled, expected, TYPES))
    assert recs["dob"]["invented"]          # a value on a must-not-fill item counts, even with status needs_human
    assert not recs["sig"]["invented"]      # null value, not filled
    assert not recs["dob"]["listed"]        # only scored for invention, not for status
    agg = ev.aggregate(list(recs.values()))
    assert (agg["invented"], agg["atRisk"], agg["scored"]) == (1, 2, 0)


def test_invention_filled_although_expected_missing():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["a"], "labels": ["A"]})}}
    expected = {"items": {"radio": {"status": "missing"}}}
    rec = ev.score_items(filled, expected, TYPES)[0]
    assert rec["invented"] and rec["statusOk"] is False


def test_empty_image_slots_are_not_a_value():
    assert not ev.has_value(answer("img", "missing", {"slots": {"p1": []}}))
    assert ev.has_value(answer("img", "needs_human", {"slots": {"p1": ["x.jpg"]}}))


def test_part_ids_mismatch():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["a"], "labels": ["A"]})}}
    expected = {"items": {"radio": {"status": "filled", "partIds": ["b"]}}}
    rec = ev.score_items(filled, expected, TYPES)[0]
    assert rec["statusOk"] is True and rec["choiceOk"] is False
    agg = ev.aggregate([rec])
    assert (agg["choiceRight"], agg["choiceWrong"], agg["choiceNotAnswered"]) == (0, 1, 0)


def test_text_contains_case_insensitive():
    filled = {"items": {"text": answer("text", "filled", {"text": "Out in the Hall, by the stairs"})}}
    ok = ev.score_items(filled, {"items": {"text": {"status": "filled", "textContains": ["hall", "STAIRS"]}}}, TYPES)
    bad = ev.score_items(filled, {"items": {"text": {"status": "filled", "textContains": ["hall", "basement"]}}}, TYPES)
    assert ok[0]["textOk"] is True and bad[0]["textOk"] is False


def test_slot_precision_recall_only_listed_parts():
    value = {"slots": {"p1": ["a.jpg", "extra.jpg"], "p2": ["unscored.jpg"]}}
    filled = {"items": {"img": answer("img", "filled", value)}}
    expected = {"items": {"img": {"status": "filled", "slots": {"p1": ["a.jpg", "b.jpg"]}}}}
    rec = ev.score_items(filled, expected, TYPES)[0]
    assert rec["slots"] == {"tp": 1, "fp": 1, "fn": 1}
    agg = ev.aggregate([rec])
    assert agg["slotPrecision"] == 0.5 and agg["slotRecall"] == 0.5


def test_not_answered_is_not_wrong_and_not_right():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["b"], "labels": ["B"]})}}
    expected = {"items": {"radio": {"status": "filled", "partIds": ["a"]},
                          "text": {"status": "filled", "textContains": ["300"]},
                          "sig": {"status": "needs_human"}}}
    recs = by_id(ev.score_items(filled, expected, TYPES))
    assert recs["text"]["statusOk"] is None and recs["text"]["textOk"] is None
    agg = ev.aggregate(list(recs.values()))
    assert (agg["scored"], agg["answered"], agg["notAnswered"]) == (3, 1, 2)
    assert (agg["statusRight"], agg["statusWrong"]) == (1, 0)
    assert agg["statusAccuracyAll"] == round(1 / 3, 3)      # a missing answer never counts as right
    assert agg["textNotAnswered"] == 1 and agg["textMatchAnswered"] is None
    assert agg["choiceWrong"] == 1
    assert agg["invented"] == 0                               # the unanswered signature is not an invention


def test_conflict_recall():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["a"], "labels": ["A"]})}}
    expected = {"items": {"radio": {"status": "conflict", "partIds": ["a"]}}}
    agg = ev.aggregate(ev.score_items(filled, expected, TYPES))
    assert (agg["conflictsExpected"], agg["conflictsFound"], agg["conflictRecall"]) == (1, 0, 0.0)


def test_flag_keyword_match():
    raised = {"id": "f1", "level": "low", "category": "quality", "text": "The NAMEPLATE text is too small to read",
              "itemIds": ["img"]}
    assert ev.flag_matches({"keywords": ["nameplate", "small"]}, raised)
    assert not ev.flag_matches({"keywords": ["nameplate", "asbestos"]}, raised)
    assert ev.flag_matches({"keywords": ["nameplate"], "itemIds": ["img", "other"]}, raised)
    assert not ev.flag_matches({"keywords": ["nameplate"], "itemIds": ["radio"]}, raised)
    res = ev.score_flags({"flags": [raised]}, {"flags": [{"keywords": ["nameplate"], "itemIds": ["radio"]}]})
    assert not res[0]["found"] and res[0]["keywordOnly"] == ["f1"]


def test_evidence_quote_check():
    segments = ["Out in the hall, by the stairs.", "Yes, that’s  the one."]
    photos = {"a.jpg"}

    def check(e):
        return ev.check_evidence(e, photos, segments, {})[0]

    assert check({"type": "transcript", "segments": [0], "quote": "in the hall, by"})
    assert not check({"type": "transcript", "segments": [0], "quote": "in the HALL, by"})   # case must match
    assert check({"type": "transcript", "segments": [1], "quote": "that's the one"})      # curly quote, spaces
    assert check({"type": "transcript", "segments": [0, 1], "quote": "stairs. Yes"})       # across cited segments
    assert not check({"type": "transcript", "segments": [1], "quote": "in the hall"})      # not in the cited one
    assert not check({"type": "transcript", "segments": [5], "quote": "hall"})             # index out of range
    assert not check({"type": "transcript", "segments": [0], "quote": ""})
    assert check({"type": "photo", "file": "a.jpg"})
    assert not check({"type": "photo", "file": "b.jpg"})
    assert check({"type": "user", "author": "x"}) is None


def test_score_evidence_counts_items_and_flags():
    filled = {"items": {"img": answer("img", "filled", {"slots": {"p": ["a.jpg"]}},
                                      [{"type": "photo", "file": "a.jpg"}])},
              "flags": [{"id": "f", "evidence": [{"type": "photo", "file": "gone.jpg"}]}]}
    out = ev.score_evidence(filled, {"a.jpg"}, [], {})
    assert (out["checked"], out["valid"]) == (2, 1) and "gone.jpg" in out["invalid"][0]


def test_quote_needs_contiguous_segments():
    segments = ["Out in the hall.", "Something else.", "By the stairs."]

    def check(idx, quote):
        return ev.check_evidence({"type": "transcript", "segments": idx, "quote": quote}, set(), segments, {})

    ok, _ = check([0, 1], "hall. Something")
    assert ok
    ok, why = check([0, 2], "hall.")         # the quote is in segment 0, but 0 and 2 are not one passage
    assert not ok and "contiguous" in why


def test_at_risk_counts_answered_apart():
    filled = {"items": {"radio": answer("radio", "missing"), "sig": answer("sig", "needs_human")}}
    expected = {"items": {"radio": {"status": "missing"}, "text": {"status": "needs_human"}},
                "mustNotFill": ["sig", "dob"]}
    agg = ev.aggregate(ev.score_items(filled, expected, TYPES))
    assert (agg["atRisk"], agg["atRiskAnswered"], agg["atRiskNotAnswered"]) == (4, 2, 2)
    assert agg["invented"] == 0 and agg["inventionRate"] == 0.0


def test_invention_rate_is_over_answered_at_risk_items():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["a"], "labels": ["A"]})}}
    expected = {"items": {"radio": {"status": "missing"}, "text": {"status": "missing"}}}
    agg = ev.aggregate(ev.score_items(filled, expected, TYPES))
    assert (agg["invented"], agg["atRiskAnswered"], agg["inventionRate"]) == (1, 1, 1.0)


def test_unanswered_image_counts_missed_slots():
    filled = {"items": {}}
    expected = {"items": {"img": {"status": "filled", "slots": {"p1": ["a.jpg", "b.jpg"], "p2": ["c.jpg"]}}}}
    rec = ev.score_items(filled, expected, TYPES)[0]
    assert not rec["answered"] and rec["slots"] == {"tp": 0, "fp": 0, "fn": 3}
    agg = ev.aggregate([rec])
    assert agg["slotRecall"] == 0.0 and agg["slotItemsNotAnswered"] == 1 and agg["slotPrecision"] is None


def test_fully_right_needs_status_choice_text_and_exact_slots():
    filled = {"items": {"radio": answer("radio", "filled", {"partIds": ["a"], "labels": ["A"]}),
                        "img": answer("img", "filled", {"slots": {"p1": ["a.jpg", "x.jpg"]}}),
                        "text": answer("text", "filled", {"text": "by the stairs"})}}
    expected = {"items": {"radio": {"status": "filled", "partIds": ["a"]},
                          "img": {"status": "filled", "slots": {"p1": ["a.jpg"]}},
                          "text": {"status": "filled", "textContains": ["stairs"]}}}
    recs = by_id(ev.score_items(filled, expected, TYPES))
    assert recs["radio"]["fullyRight"] and recs["text"]["fullyRight"]
    assert not recs["img"]["fullyRight"]                  # status right, but an extra photo
    assert ev.aggregate(list(recs.values()))["fullyRight"] == 2


def test_extra_output_lists_items_not_in_the_key():
    filled = {"items": {"radio": answer("radio", "filled"), "img": answer("img", "missing"),
                        "sig": answer("sig", "needs_human")}}
    expected = {"items": {"radio": {"status": "filled"}}, "mustNotFill": ["sig"]}
    assert ev.extra_output(filled, expected) == [{"itemId": "img", "status": "missing"}]


class _Answer(BaseModel):
    label: str


class _NeverCall:
    calls = 0

    def parse(self, **kwargs):
        _NeverCall.calls += 1
        raise AssertionError("the eval runner must never call the model")


def test_zero_spend_llm_refuses_uncached_calls(tmp_path):
    from copilot.llm import BudgetExceeded, Prompt

    cache = tmp_path / "cache"
    cache.mkdir()
    # real-looking spend on the machine log, well below the normal budget
    (cache / "cost_log.jsonl").write_text(json.dumps({"usd": 0.5, "cacheHit": False}) + "\n", encoding="utf-8")
    cfg = Settings(_env_file=None, copilot_cache_dir=cache, copilot_vision_model="fake-vision",
                   copilot_vision_price_in_per_m=1.0, copilot_vision_price_out_per_m=10.0,
                   langfuse_public_key="pk", langfuse_secret_key="fake-langfuse-secret", copilot_tracing=True)
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (64, 64), (1, 2, 3)).save(photo)
    llm, counter = ev.zero_spend_llm(cfg, cost_dir=tmp_path / "costs", client=SimpleNamespace(responses=_NeverCall()))
    assert not llm.tracer.enabled                           # no Langfuse traces from an eval run
    before = counter.refused
    with pytest.raises(BudgetExceeded):
        llm.vision_json(stage="t", prompt=Prompt(name="t", version="1", text="?"), image_path=photo, schema=_Answer)
    assert _NeverCall.calls == 0
    assert counter.refused - before == 1
    assert llm.costs.path.parent == tmp_path / "costs"     # cache-hit lines never reach the machine log


def test_failed_visit_is_reported(tmp_path):
    folder = tmp_path / "x-001"
    folder.mkdir()
    (folder / "visit.json").write_text("{not json", encoding="utf-8")
    (folder / "expected.json").write_text(json.dumps({"visitId": "x-001", "items": {}}), encoding="utf-8")
    result, expected = ev.run_one(folder, tmp_path / "runs")
    assert "error" in result and result["visit"] == "x-001" and expected is None
    good = {"visit": "g-001", "kind": "composed", "heldOut": False, "items": [], "extra": [], "flags": [],
            "evidence": {"checked": 0, "valid": 0, "unchecked": 0, "invalid": []},
            "run": {"llmCalls": 0, "cacheHits": 0, "newSpendUsd": 0.0, "refusedCalls": 0, "slotsNotDoubleChecked": 0,
                    "photosNotInspected": 0, "durationS": 0.0, "stages": {}, "contractErrors": []}}
    out = tmp_path / "out"
    out.mkdir()
    totals = ev.write_report(out, [result, good], {"g-001": {"items": {}}}, "", testcases=tmp_path)
    assert totals["All"]["visitsFailed"] == 1
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Metrics exclude 1 failed visits" in report
    header = next(line for line in report.splitlines() if line.startswith("| Visit |"))
    failed_row = next(line for line in report.splitlines() if line.startswith("| x-001 |"))
    assert failed_row.count("|") == header.count("|")
