"""Inspector escalation: sol at low effort first, sol at xhigh as the stronger step (DECISIONS 2026-12-12)."""
from __future__ import annotations

from pathlib import Path

from test_photo_inspect import analysis, fact, make_photos, store_for, vlm

from copilot.llm import BudgetExceeded, LLMResult
from copilot.photos import inspect as I
from copilot.photos.slots import Placement, Slot, SlotResult, required_files


class EffortLLM:
    """Inspector answers per effort ('low' = the tier's default, 'xhigh'); `fail` lists efforts whose call raises."""

    def __init__(self, low: I.InspectVLM | None, xhigh: I.InspectVLM | None, fail: dict[str, Exception] | None = None):
        self.answers, self.fail = {"low": low, "xhigh": xhigh}, fail or {}
        self.calls: list[tuple[str, int, int]] = []

    def vision_json(self, *, stage, prompt, image_path, schema, effort=None, long_side=1024,
                    max_output_tokens=2000, **kw):
        if schema is not I.InspectVLM:  # second digit read: not part of this test
            raise RuntimeError("no digit reader")
        e = effort or "low"
        self.calls.append((e, long_side, max_output_tokens))
        if e in self.fail:
            raise self.fail[e]
        return LLMResult(parsed=self.answers[e], cache_hit=False, usd=0.03 if e == "xhigh" else 0.01, model="sol")


TILE = "roof.tile_type"
SURE = vlm([fact(TILE, "slate")])
UNSURE = vlm([fact(TILE, "slate", certainty="medium")])
XHIGH = vlm([fact(TILE, "frankfurt_pan")])


def inspect(tmp_path: Path, llm: EffortLLM, cats=("roof_tile_closeup",), usable="good", required=True):
    paths = make_photos(tmp_path, ["p.jpg"])
    store = store_for(paths)
    rep = I.run([analysis("p.jpg", list(cats), usable=usable)], store, paths, llm, crop_dir=tmp_path / "c",
                panel_check=lambda p: None, required_files=None if required else set())
    return rep.photos[0], store


def values(store) -> list:
    return [f.value for f in store.facts_for("roof:main", TILE)]


# ---------------------------------------------------------------------------------- plan (pure)

def test_digit_photos_go_to_xhigh_first_with_low_as_the_fallback():
    rungs = I.rungs_for(analysis("m.jpg", ["meter_reading"]), I.CATEGORY_TOPICS["meter_reading"], required=False)
    assert [(r.effort, r.long_side) for r in rungs] == [("xhigh", 1536), (None, 1536)]


def test_degraded_required_photo_goes_to_xhigh_first_but_not_outside_required_slots():
    a = analysis("r.jpg", ["roof_tile_closeup"], usable="degraded", issues=["blur"])
    assert [r.effort for r in I.rungs_for(a, [TILE], required=True)] == ["xhigh", None]
    assert [r.effort for r in I.rungs_for(a, [TILE], required=False)] == [None]


def test_good_required_photo_starts_low_at_the_triage_size():
    rungs = I.rungs_for(analysis("r.jpg", ["roof_tile_closeup"]), [TILE], required=True)
    assert [(r.effort, r.long_side, r.detail) for r in rungs] == [(None, 1024, "auto"), ("xhigh", 1024, "auto")]


def test_doubts_names_every_reason_and_accepts_a_sure_clean_answer():
    assert I.doubts(SURE, {TILE}) is None
    v = vlm([fact(TILE, "slate", certainty="low")], issues=["blur", "blur", "partial_view"])
    assert I.doubts(v, {TILE}) == "unsure about roof.tile_type; subject blur"


def test_partial_view_and_undeterminable_topics_are_no_reason_to_escalate():
    v = vlm([fact(TILE, "slate")], nd=[("roof.obstacle", "cover closed")], issues=["partial_view", "obstructed"])
    assert I.doubts(v, {TILE, "roof.obstacle"}) is None


def test_merge_keeps_low_facts_on_topics_xhigh_left_open():
    low = vlm([fact(TILE, "slate"), fact("roof.obstacle", "chimney", certainty="medium")])
    strong = vlm([fact("roof.obstacle", "dormer")], nd=[(TILE, "too far"), ("property.type", "not shown")],
                 issues=["blur"])
    m = I.merge_answers(low, strong)
    assert {(x.topic, x.value) for x in m.facts} == {(TILE, "slate"), ("roof.obstacle", "dormer")}
    assert [n.topic for n in m.not_determinable] == ["property.type"] and m.subject_issues == ["blur"]


# ---------------------------------------------------------------------------------- run

def test_sure_low_answer_is_kept_without_an_xhigh_call(tmp_path):
    llm = EffortLLM(SURE, XHIGH)
    rep, store = inspect(tmp_path, llm)
    assert [c[0] for c in llm.calls] == ["low"] and values(store) == ["slate"]
    assert rep.steps[0]["escalatedBecause"] is None and rep.usd == 0.01


def test_unsure_low_answer_escalates_and_the_xhigh_answer_is_recorded(tmp_path):
    llm = EffortLLM(UNSURE, XHIGH)
    rep, store = inspect(tmp_path, llm)
    assert [c[0] for c in llm.calls] == ["low", "xhigh"]
    assert values(store) == ["frankfurt_pan"]  # xhigh wins on the topic it answered
    assert rep.steps[0]["escalatedBecause"] == "unsure about roof.tile_type"
    assert llm.calls[1][2] == I.OUTPUT_TOKENS["xhigh"] > I.OUTPUT_TOKENS[None]
    assert round(rep.usd, 4) == 0.04


def test_failed_low_call_escalates_on_a_required_photo(tmp_path):
    llm = EffortLLM(None, XHIGH, fail={"low": RuntimeError("timeout")})
    rep, store = inspect(tmp_path, llm)
    assert values(store) == ["frankfurt_pan"] and rep.error is None
    assert "call failed" in rep.steps[0]["escalatedBecause"]


def test_unsure_photo_outside_required_slots_is_not_escalated(tmp_path):
    llm = EffortLLM(UNSURE, XHIGH)
    _, store = inspect(tmp_path, llm, required=False)
    assert [c[0] for c in llm.calls] == ["low"] and values(store) == ["slate"]


def test_failed_xhigh_falls_back_to_the_low_answer(tmp_path):
    llm = EffortLLM(UNSURE, None, fail={"xhigh": RuntimeError("output truncated")})
    rep, store = inspect(tmp_path, llm)
    assert values(store) == ["slate"] and rep.error is None
    assert rep.steps[1]["error"].startswith("RuntimeError")


def test_budget_refusing_the_xhigh_step_keeps_the_low_answer(tmp_path):
    llm = EffortLLM(UNSURE, None, fail={"xhigh": BudgetExceeded("budget reached")})
    rep, store = inspect(tmp_path, llm)
    assert values(store) == ["slate"] and "not asked" in rep.steps[1]["error"]


def test_budget_refusing_the_first_step_inspects_nothing(tmp_path):
    llm = EffortLLM(None, XHIGH, fail={"low": BudgetExceeded("budget reached")})
    rep, store = inspect(tmp_path, llm)
    assert rep.error.startswith("not inspected") and values(store) == [] and len(llm.calls) == 1


def test_digit_photo_xhigh_answer_is_accepted_even_when_unsure(tmp_path):
    reading = vlm([fact("meter.reading_1_8_0", "48312.7", certainty="medium")])
    llm = EffortLLM(None, reading)
    rep, _ = inspect(tmp_path, llm, cats=("meter_reading",))
    assert [c[:2] for c in llm.calls] == [("xhigh", 1536)]
    assert rep.steps[0]["escalatedBecause"] is None and rep.recorded


def test_report_counts_escalated_and_xhigh_photos(tmp_path):
    llm = EffortLLM(UNSURE, XHIGH)
    paths = make_photos(tmp_path, ["p.jpg"])
    rep = I.run([analysis("p.jpg", ["roof_tile_closeup"])], store_for(paths), paths, llm, crop_dir=tmp_path / "c",
                panel_check=lambda p: None)
    s = rep.summary()
    assert s["escalated"] == ["p.jpg"] and s["xhigh"] == 1 and rep.dump()["photos"][0]["steps"]


def test_required_files_are_the_photos_in_required_slots():
    def slot(pid, required):
        return Slot(part_id=pid, item_id="i", path="1", item_title="t", item_description="", part_title="t",
                    part_description="", categories=("roof_overview",), required=required, max_attachments=5)

    def placed(file):
        return Placement(file=file, reason="r", primary=True, usable="good")

    results = [SlotResult(slot("a", True), [placed("x.jpg")]), SlotResult(slot("b", False), [placed("y.jpg")])]
    assert required_files(results) == {"x.jpg"}
