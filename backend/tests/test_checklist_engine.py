"""Checklist engine and assembly (A2): conditions, signatures, required follow-ups, progress. No model calls."""
from __future__ import annotations

import json

from copilot.checklist.engine import assemble, index, tasks, visibility
from copilot.config import REPO_ROOT
from copilot.pipeline import contract_errors


def radio(iid, parts=("yes", "no"), required=True, cond=None):
    item = {"id": iid, "type": "Radio", "title": f"Question {iid}?", "required": required,
            "parts": [{"id": f"{iid}-{p}", "text": p} for p in parts]}
    if cond:
        item["conditionalAction"] = cond
    return item


def image(iid, required=True, cond=None):
    item = {"id": iid, "type": "Image", "title": f"Photos {iid}",
            "parts": [{"id": f"{iid}-p", "text": "photo", "required": required, "maxAttachments": 3}]}
    if cond:
        item["conditionalAction"] = cond
    return item


def when(item_id, part_id, action="show", filled=True):
    return {"action": action, "condition": {"type": "partFilled", "filled": filled, "itemId": item_id, "partId": part_id}}


def checklist(*segments, block_cond=None):
    block = {"name": "B", "segments": [{"name": f"S{n}", "items": list(items)} for n, items in enumerate(segments)]}
    if block_cond:
        block["conditionalAction"] = block_cond
    return {"type": "h360Offer", "blocks": [block]}


def filled(iid, *part_ids):
    return {"itemId": iid, "type": "Radio", "status": "filled", "value": {"partIds": list(part_ids), "labels": []},
            "confidence": 0.9, "evidence": [{"source": "transcript", "quote": "x"}]}


def status(iid, st):
    return {"itemId": iid, "type": "Radio", "status": st, "value": None, "confidence": None, "evidence": []}


def photo_answer(iid):
    return {"itemId": iid, "type": "Image", "status": "filled", "value": {"slots": {f"{iid}-p": ["a.jpg"]}},
            "confidence": 0.9, "evidence": [{"source": "photo", "file": "a.jpg"}]}


# ------------------------------------------------------------------------------------------------ visibility

def test_show_condition_holds_and_fails():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes"))])
    assert "i" not in visibility(index(cl), {"r": filled("r", "r-yes")}).hidden
    assert "i" in visibility(index(cl), {"r": filled("r", "r-no")}).hidden


def test_hide_condition():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-no", action="hide"))])
    assert "i" in visibility(index(cl), {"r": filled("r", "r-no")}).hidden
    assert "i" not in visibility(index(cl), {"r": filled("r", "r-yes")}).hidden


def test_filled_false_condition():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes", filled=False))])
    assert "i" not in visibility(index(cl), {"r": filled("r", "r-no")}).hidden  # yes not filled -> show holds
    assert "i" in visibility(index(cl), {"r": filled("r", "r-yes")}).hidden


def test_missing_or_not_applicable_controller_means_not_filled():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes"))])
    for st in ("missing", "not_applicable"):
        assert "i" in visibility(index(cl), {"r": status("r", st)}).hidden


def test_unknown_controller_stays_undecided():
    """No answer, needs_human or conflict: nothing is hidden on a guess."""
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes"))])
    for answers in ({}, {"r": status("r", "needs_human")}, {"r": status("r", "conflict")}):
        vis = visibility(index(cl), answers)
        assert "i" not in vis.hidden and "i" in vis.undecided


def test_hidden_cascades():
    """A hidden item's parts count as not filled: a show condition on it hides the next one too."""
    cl = checklist([radio("a"), radio("b", cond=when("a", "a-yes")), image("c", cond=when("b", "b-yes"))])
    answers = {"a": filled("a", "a-no"), "b": filled("b", "b-yes")}
    vis = visibility(index(cl), answers)
    assert {"b", "c"} <= set(vis.hidden)


def test_block_and_segment_conditions_hide_their_items():
    cl = {"type": "h360Offer", "blocks": [
        {"name": "B0", "segments": [{"name": "S0", "items": [radio("r")]}]},
        {"name": "B1", "conditionalAction": when("r", "r-yes"), "segments": [{"name": "S1", "items": [image("i1")]}]},
        {"name": "B2", "segments": [{"name": "S2", "conditionalAction": when("r", "r-no", action="hide"),
                                     "items": [image("i2")]}]},
    ]}
    vis = visibility(index(cl), {"r": filled("r", "r-no")})
    assert {"i1", "i2"} <= set(vis.hidden)


def test_image_part_with_upload_counts_as_filled():
    cl = checklist([image("p"), image("i", cond=when("p", "p-p"))])
    assert "i" not in visibility(index(cl), {"p": photo_answer("p")}).hidden


# ------------------------------------------------------------------------------------------------ assembly

def test_hidden_item_becomes_not_applicable_and_drops_its_flags():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes"))])
    answers = [filled("r", "r-no"), photo_answer("i")]
    flags = [{"id": "f1", "itemIds": ["i"], "text": "retake"}, {"id": "f2", "itemIds": ["i", "r"], "text": "both"},
             {"id": "f3", "itemIds": [], "text": "general"}]
    followups = [{"itemIds": ["i"], "audience": "consultant", "question": "photo?"}]
    out = assemble(cl, answers, flags, followups)
    assert out.items["i"]["status"] == "not_applicable" and out.items["i"]["value"] is None
    assert "filled before" in out.items["i"]["note"]
    assert [f["id"] for f in out.flags] == ["f2", "f3"]
    assert out.followups == []


def test_review_controller_with_undecided_visibility_is_not_final():
    """r1 is answered yes but may still be hidden by r0 (no answer): a condition on r1 stays undecided."""
    cl = checklist([radio("r0"), radio("r1", cond=when("r0", "r0-yes")),
                    image("i", cond=when("r1", "r1-yes", action="hide")), image("j", cond=when("r1", "r1-yes"))])
    vis = visibility(index(cl), {"r1": filled("r1", "r1-yes")})
    assert "i" not in vis.hidden and {"r1", "i", "j"} <= set(vis.undecided)


def test_review_missing_image_answer_keeps_its_uploaded_parts():
    cl = checklist([{"id": "p", "type": "Image", "title": "Photos", "parts": [
        {"id": "p-a", "text": "a", "required": True}, {"id": "p-b", "text": "b", "required": True}]},
        radio("r", cond=when("p", "p-a"))])
    ans = {"itemId": "p", "type": "Image", "status": "missing", "value": {"slots": {"p-a": ["x.jpg"], "p-b": []}},
           "confidence": None, "evidence": []}
    out = assemble(cl, [ans], [], [])
    assert "r" not in out.visibility.hidden
    assert (out.progress[0]["requiredTasks"], out.progress[0]["done"]) == (3, 1)  # p-a, p-b, r


def test_review_hidden_note_names_the_segment_that_hid_it():
    cl = {"type": "h360Offer", "blocks": [
        {"name": "B0", "segments": [{"name": "S0", "items": [radio("a"), radio("b")]}]},
        {"name": "B1", "conditionalAction": when("a", "a-yes"),
         "segments": [{"name": "S1", "conditionalAction": when("b", "b-yes"), "items": [image("c")]}]}]}
    out = assemble(cl, [filled("a", "a-yes"), filled("b", "b-no")], [], [])
    assert "its segment is hidden (show condition on item b does not hold)" in out.items["c"]["note"]


def test_undecided_item_keeps_its_answer():
    cl = checklist([radio("r"), image("i", cond=when("r", "r-yes"))])
    out = assemble(cl, [photo_answer("i")], [], [])
    assert out.items["i"]["status"] == "filled"
    # never invents an answer for the controller: it is still listed, as needs_human with no value
    assert out.items["r"]["status"] == "needs_human" and out.items["r"]["value"] is None
    assert out.unanswered == ["r"] and "i" not in out.visibility.hidden


def test_signatures_are_needs_human():
    sig = {"id": "s", "type": "Signature", "title": "Customer signature", "required": True,
           "signingPersonType": "Customer"}
    out = assemble(checklist([sig]), [{"itemId": "s", "type": "Signature", "status": "filled",
                                       "value": {"text": "x"}, "evidence": []}], [], [])
    a = out.items["s"]
    assert a["status"] == "needs_human" and a["value"] is None and "customer" in a["note"]


def test_required_missing_gets_one_followup():
    cl = checklist([radio("r"), radio("q"), radio("o", required=False)])
    answers = [status("r", "missing"), status("q", "missing"), status("o", "missing")]
    out = assemble(cl, answers, [], [{"itemIds": ["q"], "audience": "homeowner", "question": "q?"}])
    asked = [q["itemIds"] for q in out.followups]
    assert asked == [["q"], ["r"]]  # q already asked, o optional
    assert "Question r?" in out.followups[1]["question"]


def test_items_in_document_order():
    cl = checklist([radio("a"), radio("b")], [radio("c")])
    out = assemble(cl, [filled("c", "c-yes"), filled("a", "a-yes")], [], [])
    assert list(out.items) == ["a", "b", "c"]  # b was not answered: listed as needs_human, never dropped
    assert out.items["b"]["status"] == "needs_human" and out.items["b"]["value"] is None


def test_progress_counts_required_tasks():
    cl = checklist([radio("r"), image("i"), radio("o", required=False)],
                   [radio("h", cond=when("r", "r-yes"))])
    out = assemble(cl, [filled("r", "r-no")], [], [])
    assert tasks(cl["blocks"][0]["segments"][0]["items"][1]) == ["i-p"]
    seg = out.progress[0]
    assert (seg["requiredTasks"], seg["done"], seg["complete"]) == (2, 1, False)
    assert len(out.progress) == 1  # the segment with only a hidden item is not counted
    assert out.summary()["hidden"] == 1


# ------------------------------------------------------------------------------------------------ real checklists

def _load(rel):
    return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))


def test_x001_conditions_follow_the_answer_key():
    """The 3 conditional items of x-001 come out as the key says once their controllers are answered as in the key."""
    cl = _load("data/testcases/x-001-hoffmann-other-checklist/checklist.json")
    key = _load("data/testcases/x-001-hoffmann-other-checklist/expected.json")["items"]
    items = {i["id"]: i for b in cl["blocks"] for s in b["segments"] for i in s["items"]}
    answers = []
    for iid, k in key.items():
        if k and k.get("status") == "filled" and k.get("partIds") and items[iid]["type"] == "Radio":
            answers.append(filled(iid, *k["partIds"]))
    vis = visibility(index(cl), {a["itemId"]: a for a in answers})
    dependents = [iid for iid, i in items.items() if i.get("conditionalAction")]
    assert len(dependents) == 3
    for iid in dependents:
        expected = (key.get(iid) or {}).get("status")
        controller = items[iid]["conditionalAction"]["condition"]["itemId"]
        if controller not in {a["itemId"] for a in answers}:
            assert iid in vis.undecided  # controller unanswered in this run: nothing guessed
        elif expected == "not_applicable":
            assert iid in vis.hidden
        else:
            assert iid not in vis.hidden and iid not in vis.undecided


def test_example_checklist_signatures_and_contract():
    cl = _load("data/raw/checklist/checklist.example.en.json")
    sigs = [i["id"] for b in cl["blocks"] for s in b["segments"] for i in s["items"] if i["type"] == "Signature"]
    out = assemble(cl, [], [], [])
    assert sigs and all(out.items[s]["status"] == "needs_human" for s in sigs)
    doc = {"visitId": "t", "checklistType": cl.get("type", ""), "pipelineVersion": "0", "generatedAt": "2026-01-01T00:00:00Z",
           "items": out.items, "flags": out.flags, "followUps": out.followups, "photos": [],
           "stats": {"costUsd": 0, "durationS": 0, "llmCalls": 0}}
    assert contract_errors(doc) == []
    assert all(p["requiredTasks"] >= p["done"] for p in out.progress)
