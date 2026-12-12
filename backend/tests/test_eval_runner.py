"""A6 eval runner metrics (eval/run_eval.py) on small hand-made FilledChecklist / expected dicts. No network, no LLM."""
import importlib.util

from copilot.config import REPO_ROOT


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

    assert check({"type": "transcript", "segments": [0], "quote": "in the HALL, by"})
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
