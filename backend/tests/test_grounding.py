"""Grounding verifier (A4): evidence is checked against the visit's sources, values against the checklist, and the
status rules run in code. Synthetic segments; real checklist items from data/catalog."""
from __future__ import annotations

import json

import pytest

from copilot.config import REPO_ROOT, settings
from copilot.fusion.context import Segment, VisitContext
from copilot.grounding import check_evidence, find_verbatim, verify

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
BY_TITLE = {}
for _i in ITEMS:
    BY_TITLE.setdefault(_i["title"], _i)
RADIO = BY_TITLE["Desired system size in kWp"]
SIGNATURE = next(i for i in ITEMS if i["type"] == "Signature")
BIRTH = BY_TITLE["Customer's date of birth"]
FREETEXT = next(i for i in ITEMS if i["type"] == "Freetext" and "birth" not in i["title"].lower())
IMAGE = next(i for i in ITEMS if i["type"] == "Image" and len(i["parts"]) >= 1 and "attorney" not in i["title"])
CHECKBOX = next(i for i in ITEMS if i["type"] == "Checkbox")

SEGS = ["So we would install at yours around mid to end of August.",
        "I’d say about   eight kilowatt peak, as much as   fits.",
        "No, I don't know the exact number.",
        "My birthday is the third of May 1961."]


def ctx() -> VisitContext:
    c = VisitContext(visit_id="t", segments=[Segment(i, 10.0 * i + 1.5, f"Speaker {i % 2 + 1}", t)
                                             for i, t in enumerate(SEGS)], photos={"roof.jpg", "tile.jpg"})
    c.add_voice_note("note.m4a", {"segments": [{"timeSeconds": 2.0, "text": "The cabinet has screw fuses."}]})
    return c


def talk(seg, quote, kind="transcript", **kw):
    return {"type": kind, "segments": seg if isinstance(seg, list) else [seg], "time": 0.0, "quote": quote, **kw}


def answer(item, status="filled", value=None, evidence=(), confidence=0.8, **kw):
    return {"itemId": item["id"], "type": item["type"], "status": status, "value": value,
            "confidence": confidence, "evidence": list(evidence), "note": None, "history": [], **kw}


def radio_value(*idx):
    return {"partIds": [RADIO["parts"][i]["id"] for i in idx], "labels": ["whatever"] * len(idx)}


# ------------------------------------------------------------------ quotes and evidence

@pytest.mark.parametrize("quote,expected", [
    ("about eight kilowatt peak", "about   eight kilowatt peak"),        # whitespace
    ("I'd SAY about eight", "I’d say about   eight"),                    # case and curly apostrophe
    ("as much as fits.", "as much as   fits"),                           # edge punctuation
    ("about nine kilowatt peak", None),                                  # paraphrase
    ("no", None),                                                        # too short / not a whole word here
])
def test_find_verbatim_returns_the_exact_source_span(quote, expected):
    assert find_verbatim(quote, SEGS[1]) == expected


def test_a_word_never_matches_inside_another_word():
    assert find_verbatim("now", "I don't know") is None and find_verbatim("know", "I don't know.") == "know"


def test_accepted_quote_and_time_come_from_the_segment():
    ev, why = check_evidence(talk(1, "about eight kilowatt peak", time=99.0), ctx())
    assert why == "" and ev["quote"] == "about   eight kilowatt peak" and ev["time"] == 11.5


def test_a_quote_may_span_contiguous_segments_but_not_gaps():
    ok, _ = check_evidence(talk([1, 2], "as much as fits. No, I don't know"), ctx())
    assert ok is not None and ok["segments"] == [1, 2]
    bad, why = check_evidence(talk([0, 2], "August. No"), ctx())
    assert bad is None and "contiguous" in why


@pytest.mark.parametrize("ev,reason", [
    (talk(9, "anything"), "do not exist"),
    (talk([], "anything"), "no segment"),
    (talk(1, "nine kilowatt"), "not in segments"),
    (talk(0, ""), "not in segments"),
    ({"type": "photo", "file": "other.jpg"}, "not a file of this visit"),
    ({"type": "voice_note", "file": "missing.m4a", "segments": [0], "quote": "screw fuses"}, "not in this visit"),
    ({"type": "email", "file": "mail.eml", "quote": "x"}, "cannot be checked"),
    ({"type": "user", "note": "fixed"}, "without an author"),
    ({"type": "fax"}, "unknown evidence type"),
])
def test_bad_evidence_is_refused_with_a_reason(ev, reason):
    ok, why = check_evidence(ev, ctx())
    assert ok is None and reason in why


def test_voice_note_photo_and_user_evidence_pass():
    c = ctx()
    assert check_evidence(talk(0, "screw fuses", kind="voice_note", file="note.m4a"), c)[0]["time"] == 2.0
    photo, _ = check_evidence({"type": "photo", "file": "roof.jpg", "region": {"x": 2, "y": 0, "w": 1, "h": 1}}, c)
    assert photo["file"] == "roof.jpg" and "region" not in photo  # a bad box is dropped, the photo stays
    assert check_evidence({"type": "user", "author": "planner", "at": "2026-12-12T10:00:00Z"}, c)[0]


# ------------------------------------------------------------------ status rules

def test_a_verified_radio_answer_passes_and_gets_checklist_labels():
    out, _, rep = verify([answer(RADIO, value=radio_value(2), evidence=[talk(1, "eight kilowatt peak")])], ITEMS, ctx())
    a = out[0]
    assert a["status"] == "filled" and a["value"]["labels"] == [RADIO["parts"][2]["text"]]
    assert rep.summary()["statusChanged"] == 0 and rep.summary()["evidenceDropped"] == 0


def test_filled_with_only_an_invented_quote_becomes_missing_without_a_value():
    out, _, rep = verify([answer(RADIO, value=radio_value(2), evidence=[talk(1, "we want ten kWp")])], ITEMS, ctx())
    a = out[0]
    assert (a["status"], a["value"], a["confidence"], a["evidence"]) == ("missing", None, None, [])
    assert "grounding" in a["note"] and rep.dropped[0]["where"] == f"item {RADIO['id']}"


def test_one_bad_quote_is_dropped_and_the_good_one_keeps_the_answer():
    evs = [talk(1, "eight kilowatt peak"), talk(1, "twelve kilowatt peak")]
    out, _, rep = verify([answer(RADIO, value=radio_value(2), evidence=evs)], ITEMS, ctx())
    assert out[0]["status"] == "filled" and len(out[0]["evidence"]) == 1 and len(rep.dropped) == 1


def test_signature_is_always_needs_human_and_empty():
    out, _, _ = verify([answer(SIGNATURE, value={"text": "signed"}, evidence=[talk(0, "August")])], ITEMS, ctx())
    a = out[0]
    assert (a["status"], a["value"], a["evidence"], a["confidence"]) == ("needs_human", None, [], None)


def test_personal_data_needs_an_explicit_source():
    photo_only = answer(BIRTH, value={"text": "1961-05-03"}, evidence=[{"type": "photo", "file": "roof.jpg"}])
    said = answer(BIRTH, value={"text": "1961-05-03"}, evidence=[talk(3, "the third of May 1961")])
    assert [verify([a], ITEMS, ctx())[0][0]["status"] for a in (photo_only, said)] == ["needs_human", "filled"]
    assert verify([photo_only], ITEMS, ctx())[0][0]["value"] is None


@pytest.mark.parametrize("value", [{"partIds": ["not-an-option"], "labels": ["x"]}, radio_value(1, 2)],
                         ids=["unknown option", "two options on a Radio item"])
def test_invalid_option_ids_never_reach_the_planner(value):
    out, _, rep = verify([answer(RADIO, value=value, evidence=[talk(1, "eight kilowatt peak")])], ITEMS, ctx())
    assert (out[0]["status"], out[0]["value"]) == ("needs_human", None)
    assert any(c.get("to") == "needs_human" for c in rep.changes)


def test_unknown_option_ids_are_dropped_and_reported_when_a_valid_one_remains():
    v = {"partIds": [CHECKBOX["parts"][0]["id"], "made-up"], "labels": ["a", "b"]}
    out, _, rep = verify([answer(CHECKBOX, value=v, evidence=[talk(0, "August")])], ITEMS, ctx())
    assert out[0]["status"] == "filled" and out[0]["value"]["partIds"] == [CHECKBOX["parts"][0]["id"]]
    assert any("made-up" in c.get("fix", "") for c in rep.changes)


def test_empty_freetext_goes_to_a_human():
    out, _, _ = verify([answer(FREETEXT, value={"text": "  "}, evidence=[talk(0, "August")])], ITEMS, ctx())
    assert out[0]["status"] == "needs_human"


def test_low_confidence_filled_goes_to_a_human_and_keeps_its_value_as_a_suggestion():
    out, _, _ = verify([answer(FREETEXT, value={"text": "August"}, confidence=0.3, evidence=[talk(0, "August")])],
                       ITEMS, ctx())
    assert out[0]["status"] == "needs_human" and out[0]["value"] == {"text": "August"}


def test_conflict_whose_other_side_has_no_verifiable_evidence_goes_to_a_human():
    alt = {"source": "photo", "value": ["x"], "evidence": [{"type": "photo", "file": "ghost.jpg"}]}
    out, _, _ = verify([answer(RADIO, status="conflict", value=radio_value(2), evidence=[talk(1, "eight kilowatt")],
                               alternatives=[alt])], ITEMS, ctx())
    assert out[0]["status"] == "needs_human" and out[0]["value"]["partIds"] and "alternatives" in out[0]
    assert out[0]["alternatives"] == []


def test_image_slots_keep_only_parts_of_the_item_and_photos_of_the_visit():
    pid = IMAGE["parts"][0]["id"]
    v = {"slots": {pid: ["roof.jpg", "ghost.jpg"], "foreign-part": ["tile.jpg"]}}
    out, _, rep = verify([answer(IMAGE, value=v, evidence=[{"type": "photo", "file": "roof.jpg", "note": "n"}])],
                         ITEMS, ctx())
    assert out[0]["value"] == {"slots": {pid: ["roof.jpg"]}} and out[0]["status"] == "filled"
    assert any("fix" in c for c in rep.changes)


def test_missing_and_not_applicable_carry_no_value_or_confidence():
    out, _, _ = verify([answer(FREETEXT, status="missing", value={"text": "x"}, confidence=0.7),
                        answer(RADIO, status="not_applicable", value=None, confidence=0.9)], ITEMS, ctx())
    assert all(a["value"] is None and a["confidence"] is None for a in out)


def test_answers_for_unknown_items_are_removed_and_the_input_is_not_mutated():
    bad = answer(RADIO, value=radio_value(2), evidence=[talk(1, "nine")])
    ghost = {**bad, "itemId": "not-in-checklist"}
    out, _, rep = verify([bad, ghost], ITEMS, ctx())
    assert [a["itemId"] for a in out] == [RADIO["id"]] and rep.removed_items[0]["itemId"] == "not-in-checklist"
    assert bad["status"] == "filled" and bad["evidence"]  # caller's dict untouched


def test_flags_keep_only_verified_evidence():
    flag = {"id": "f1", "level": "high", "category": "safety", "text": "t", "itemIds": [],
            "evidence": [{"type": "photo", "file": "roof.jpg"}, talk(2, "the exact number is 7")]}
    _, flags, rep = verify([], ITEMS, ctx(), [flag])
    assert flags[0]["evidence"] == [{"type": "photo", "file": "roof.jpg"}] and rep.dropped[0]["where"] == "flag f1"
    assert rep.removed_flags == [] and rep.summary()["flagsRemoved"] == 0  # one valid entry left: the flag stays


def test_flag_that_lost_all_its_evidence_is_removed_and_reported():
    bad = {"id": "f-bad", "level": "high", "category": "safety", "text": "asbestos", "itemIds": [],
           "evidence": [{"type": "photo", "file": "not-in-visit.jpg"}, talk(2, "the exact number is 7")]}
    gap = {"id": "f-gap", "level": "medium", "category": "missing", "text": "Required photo missing", "itemIds": [],
           "evidence": []}
    _, flags, rep = verify([], ITEMS, ctx(), [bad, gap])
    assert [f["id"] for f in flags] == ["f-gap"]  # a flag that never had evidence (a gap) stays
    assert rep.removed_flags == [{"flagId": "f-bad", "reason": "no verified evidence left"}]
    assert len(rep.dropped) == 2 and {d["where"] for d in rep.dropped} == {"flag f-bad"}
    assert rep.summary()["flagsRemoved"] == 1 and rep.dump()["removedFlags"] == rep.removed_flags
    assert bad["evidence"]  # caller's dict untouched


# ------------------------------------------------------------------ the eval's own check agrees

def test_every_kept_quote_passes_the_eval_evidence_check():
    """The eval checks quotes independently (case-sensitive, contiguous segments): what grounding keeps must pass."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_eval", REPO_ROOT / "eval" / "run_eval.py")
    run_eval = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_eval)
    evs = [talk(1, "I'D SAY about eight"), talk([1, 2], "as much as fits. no, i don't know"), talk(3, "May 1961.")]
    out, _, _ = verify([answer(FREETEXT, value={"text": "x"}, evidence=evs)], ITEMS, ctx())
    kept = out[0]["evidence"]
    assert len(kept) == 3
    for ev in kept:
        ok, why = run_eval.check_evidence(ev, {"roof.jpg"}, SEGS, {})
        assert ok, why


# ------------------------------------------------------------------ review findings (A4 audit)

def test_photo_paths_are_refused_even_when_the_base_name_is_a_visit_photo():
    for f in ("photos/roof.jpg", "../other_visit/roof.jpg"):
        assert check_evidence({"type": "photo", "file": f}, ctx())[0] is None
    pid = IMAGE["parts"][0]["id"]
    out, _, _ = verify([answer(IMAGE, value={"slots": {pid: ["x/roof.jpg", "roof.jpg"]}},
                               evidence=[{"type": "photo", "file": "roof.jpg"}])], ITEMS, ctx())
    assert out[0]["value"] == {"slots": {pid: ["roof.jpg"]}}


@pytest.mark.parametrize("quote", ["I’d say about", "“about eight kilowatt peak”", "kilowatt peak, as much"])
def test_curly_quotes_and_dashes_in_the_quote_still_match(quote):
    c = VisitContext(segments=[Segment(0, 0.0, "S", "I'd say about eight kilowatt peak, as much as fits - no more.")])
    assert check_evidence(talk(0, quote), c)[0] is not None
    assert check_evidence(talk(0, "fits — no more"), c)[0]["quote"] == "fits - no more"


def test_a_quote_never_grounds_the_tail_of_a_number():
    assert find_verbatim("5 kWp", "about 6,5 kWp") is None and find_verbatim("5 kWp", "about 5 kWp") == "5 kWp"


def test_conflict_keeps_its_verified_other_side_when_the_suggestion_loses_its_evidence():
    alt = {"source": "photo", "value": ["x"], "evidence": [{"type": "photo", "file": "roof.jpg"}]}
    out, _, _ = verify([answer(RADIO, status="conflict", value=radio_value(2), evidence=[talk(1, "ten kWp")],
                               alternatives=[alt])], ITEMS, ctx())
    a = out[0]
    assert a["status"] == "needs_human" and a["value"] is None and a["alternatives"][0]["evidence"]


def test_personal_data_in_conflict_needs_an_explicit_source_on_every_side():
    alt = {"source": "photo", "value": ["1960"], "evidence": [{"type": "photo", "file": "tile.jpg"}]}
    out, _, _ = verify([answer(BIRTH, status="conflict", value={"text": "1961-05-03"},
                               evidence=[talk(3, "May 1961")], alternatives=[alt])], ITEMS, ctx())
    assert (out[0]["status"], out[0]["value"]) == ("needs_human", None) and "alternatives" not in out[0]


def test_invalid_option_ids_are_removed_on_every_status_and_in_alternatives():
    nh = answer(RADIO, status="needs_human", value={"partIds": ["bogus"], "labels": ["X"]})
    good = RADIO["parts"][0]["id"]
    alts = [{"source": "talk", "value": ["?"], "partIds": ["bogus"], "evidence": [talk(0, "August")]},
            {"source": "talk", "value": ["?"], "partIds": [good, "bogus"], "evidence": [talk(0, "August")]}]
    conflict = answer(CHECKBOX, status="conflict", value=None, evidence=[talk(1, "eight kilowatt")])
    conflict["itemId"], conflict["type"] = RADIO["id"], "Radio"
    conflict["alternatives"] = alts
    out, _, _ = verify([nh, {**conflict}], ITEMS, ctx())
    assert out[0]["value"] is None and out[0]["status"] == "needs_human"
    assert len(out) == 1  # same item twice: the second answer is removed


def test_alternative_option_ids_are_checked_and_labels_rebuilt():
    good = RADIO["parts"][0]["id"]
    alts = [{"source": "talk", "value": ["?"], "partIds": ["bogus"], "evidence": [talk(0, "August")]},
            {"source": "talk", "value": ["?"], "partIds": [good, "bogus"], "evidence": [talk(0, "August")]}]
    out, _, _ = verify([answer(RADIO, status="conflict", value=radio_value(2), evidence=[talk(1, "eight kilowatt")],
                               alternatives=alts)], ITEMS, ctx())
    assert out[0]["status"] == "conflict"
    assert out[0]["alternatives"] == [{**alts[1], "partIds": [good], "value": [RADIO["parts"][0]["text"]],
                                       "evidence": out[0]["alternatives"][0]["evidence"]}]


@pytest.mark.parametrize("confidence", ["0.3", 1.7, float("nan"), True])
def test_a_confidence_that_is_not_a_number_in_0_1_never_stays_filled(confidence):
    out, _, _ = verify([answer(FREETEXT, value={"text": "August"}, confidence=confidence,
                               evidence=[talk(0, "August")])], ITEMS, ctx())
    assert out[0]["status"] == "needs_human" and out[0]["confidence"] is None


def test_filled_image_with_no_photo_left_goes_to_a_human():
    pid = IMAGE["parts"][0]["id"]
    out, _, _ = verify([answer(IMAGE, value={"slots": {pid: ["ghost.jpg"]}},
                               evidence=[{"type": "photo", "file": "roof.jpg"}])], ITEMS, ctx())
    assert (out[0]["status"], out[0]["value"]) == ("needs_human", None)


def test_malformed_input_is_dropped_never_crashes():
    alt_bad = "not an alternative"
    out, _, rep = verify([answer(FREETEXT, value={"text": "x"}, evidence=[talk(0, 5), "junk"], alternatives=[alt_bad]),
                          "not an answer"], ITEMS, ctx())
    assert out[0]["status"] == "missing" and len(rep.dropped) == 2 and len(rep.removed_items) == 1
    photo, _ = check_evidence({"type": "photo", "file": "roof.jpg", "region": {"x": True, "y": 0, "w": 1, "h": 1}},
                              ctx())
    assert "region" not in photo
