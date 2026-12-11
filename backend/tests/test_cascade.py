"""Escalation cascade: generic ladder (copilot.llm.cascade), triage rules (photos.vision), slot-check ladder. No network."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from copilot.llm import BudgetExceeded, LLMResult, Rung, run_cascade
from copilot.photos import slots as S
from copilot.photos.models import TriageVLM
from copilot.photos.quality import QualityMetrics
from copilot.photos.triage import analyse
from copilot.photos.vision import TRIAGE_RUNGS, _doubt, _final_vlm, cascade_classifier, triage_judge

# ------------------------------------------------------------------ generic ladder

R = [Rung("a"), Rung("b"), Rung("c", strong=True)]


def res(value, usd=0.01):
    return LLMResult(parsed=value, cache_hit=False, usd=usd, model="m", original_usd=usd)


def test_accepts_first_answer_the_judge_likes():
    out = run_cascade(R, lambda r: res(r.name), lambda steps: None)
    assert out.accepted.rung.name == "a" and len(out.steps) == 1 and out.escalations == []


def test_escalates_with_reasons_until_accepted():
    out = run_cascade(R, lambda r: res(r.name), lambda steps: None if steps[-1].parsed == "c" else "not sure")
    assert [s.rung.name for s in out.steps] == ["a", "b", "c"] and out.accepted.parsed == "c"
    assert out.escalations == ["a: not sure", "b: not sure"]
    assert out.usd == pytest.approx(0.03)


def test_no_rung_sure_means_no_accepted_answer():
    out = run_cascade(R, lambda r: res(r.name), lambda steps: "still unsure")
    assert out.accepted is None and out.last_answer.parsed == "c"


def test_failed_call_escalates_but_budget_stops():
    def call(r):
        if r.name == "a":
            raise RuntimeError("timeout")
        return res(r.name)
    out = run_cascade(R, call, lambda steps: None)
    assert out.accepted.rung.name == "b" and "call failed" in out.steps[0].escalated_because

    def broke(r):
        raise BudgetExceeded("over")
    with pytest.raises(BudgetExceeded):
        run_cascade(R, broke, lambda steps: None)


# ------------------------------------------------------------------ triage rules

def vlm(cat="roof_overview", conf="high", usable="good", sec=()):
    return TriageVLM(primary_category=cat, secondary_categories=list(sec), description="d", subject_visible="full",
                     issues=[], usable=usable, confidence=conf)


def metrics(lap=300.0, bright=120.0, blob=0.0):
    return QualityMetrics(laplacian_var=lap, laplacian_tile_median=lap, brightness_mean=bright, dark_fraction=0.0,
                          saturated_blob=blob, width=1024, height=768)


def test_doubt_rules():
    m = metrics()
    assert _doubt([vlm(), vlm()], m) is None
    assert "disagree" in _doubt([vlm(), vlm("scaffolding_area")], m)
    assert "not sure" in _doubt([vlm(conf="medium"), vlm()], m)
    assert "quality reads disagree" in _doubt([vlm(), vlm(usable="degraded")], m)
    assert "retake" in _doubt([vlm(usable="unusable"), vlm(usable="unusable")], m)
    assert "dark" in _doubt([vlm(), vlm()], metrics(bright=60))
    # code is certain about its own unusable gates: no quality escalation then
    assert _doubt([vlm(usable="unusable"), vlm(usable="unusable")], metrics(lap=10)) is None
    assert "only one" in _doubt([vlm()], m)


class Step_:
    def __init__(self, rung, parsed):
        self.rung, self.parsed = rung, parsed


def test_triage_judge_always_asks_a_second_cheap_read_then_trusts_strong_only_if_high():
    j = triage_judge(metrics())
    luna, second, sol = TRIAGE_RUNGS[0], TRIAGE_RUNGS[1], TRIAGE_RUNGS[2]
    assert "second" in j([Step_(luna, vlm())])
    assert j([Step_(luna, vlm()), Step_(second, vlm())]) is None
    assert j([Step_(luna, vlm()), Step_(second, vlm("other")), Step_(sol, vlm(conf="high"))]) is None
    assert "strong model not sure" in j([Step_(luna, vlm()), Step_(second, vlm("other")), Step_(sol, vlm(conf="medium"))])


def run_with(answers: dict[str, TriageVLM | Exception]):
    def call(r):
        a = answers[r.name]
        if isinstance(a, Exception):
            raise a
        return res(a)
    return call


def test_final_vlm_keeps_cheap_primaries_as_secondary_when_strong_decides():
    out = run_cascade(TRIAGE_RUNGS, run_with({"luna": vlm("wall_penetration_outside"), "luna-second-read": vlm(
        "wall_penetration_outside", conf="medium"), "sol": vlm("wall_penetration_inside")}), triage_judge(metrics()))
    v, needs_human = _final_vlm(out)
    assert out.accepted.rung.name == "sol" and not needs_human
    assert v.primary_category == "wall_penetration_inside" and v.secondary_categories == ["wall_penetration_outside"]


def test_final_vlm_unresolved_is_low_confidence_and_needs_human():
    unsure = vlm("other", conf="low")
    out = run_cascade(TRIAGE_RUNGS, run_with({"luna": vlm("other", conf="low"), "luna-second-read": unsure,
                                              "sol": unsure, "sol-max": unsure}), triage_judge(metrics()))
    v, needs_human = _final_vlm(out)
    assert out.accepted is None and needs_human and v.confidence == "low"


@pytest.fixture
def img(tmp_path: Path) -> Path:
    p = tmp_path / "Gemini_Generated_Image_abcdefabcdefabcd.jpeg"
    rng = np.random.default_rng(0)
    Image.fromarray(rng.integers(60, 200, (300, 400, 3), dtype=np.uint8)).save(p)
    return p


class FakeLLM:
    """vision_json stand-in: answers by rung (strong, effort, long_side)."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def vision_json(self, *, strong=False, effort=None, long_side=1024, **kw):
        self.calls.append((strong, effort, long_side))
        return res(self.table[(strong, effort, long_side)], usd=0.02 if strong else 0.001)


def test_cascade_classifier_agreeing_cheap_reads_stop_early(img):
    llm = FakeLLM({(False, None, 1024): vlm(sec=["scaffolding_area"]), (False, "medium", 1024): vlm(sec=["solar_thermal"])})
    a = analyse(img, cascade_classifier(llm))
    assert len(llm.calls) == 2 and a.category == "roof_overview"
    assert a.categories == ["roof_overview", "scaffolding_area", "solar_thermal"]
    assert a.triaged_by.escalations == [] and not a.triaged_by.needs_human


def test_cascade_classifier_escalates_and_records_why(img):
    llm = FakeLLM({(False, None, 1024): vlm("heating_system"), (False, "medium", 1024): vlm("hp_indoor_location"),
                   (True, None, 1024): vlm("hp_indoor_location", sec=["heating_system"])})
    a = analyse(img, cascade_classifier(llm))
    assert len(llm.calls) == 3 and a.category == "hp_indoor_location" and a.triaged_by.model == "m"
    assert "luna reads disagree" in a.triaged_by.escalations[0]
    assert any(n.startswith("cascade after luna-second-read") for n in a.quality.notes)


def test_cascade_classifier_unresolved_photo_is_degraded_and_flagged(img):
    low = vlm("other", conf="low")
    llm = FakeLLM({(False, None, 1024): low, (False, "medium", 1024): low, (True, None, 1024): low,
                   (True, "medium", 1536): low})
    a = analyse(img, cascade_classifier(llm))
    assert len(llm.calls) == 4 and a.triaged_by.needs_human and a.quality.usable == "degraded"


# ------------------------------------------------------------------ slot-check ladder

def slot(verify=None):
    return S.Slot(part_id="p", item_id="i", path="1", item_title="Nameplate", item_description="", part_title="Nameplate",
                  part_description="", categories=("heating_nameplate",), required=True, max_attachments=10,
                  verify=verify)


def check(shows, meets="not_applicable", reason="r"):
    return S.SlotCheckVLM(shows_subject=shows, meets_requirement=meets, reason=reason)


def test_slot_check_looks_at_full_resolution_before_saying_unreadable(tmp_path):
    llm = FakeLLM({(True, None, 1024): check("yes", "no", "text too small"),
                   (True, None, S.FULL_RES): check("yes", "yes", "reads 24 kW")})
    v = S.strong_checker(llm)(slot("the nameplate text is readable"), tmp_path / "x.jpg")
    assert v.meets_requirement == "yes" and "sol-full-res" in v.reason and len(llm.calls) == 2


def test_slot_check_unsure_after_all_rungs_stays_unsure(tmp_path):
    u = check("unsure", "not_applicable", "dark")
    llm = FakeLLM({(True, None, 1024): u, (True, None, S.FULL_RES): u, (True, "medium", S.FULL_RES): u})
    v = S.strong_checker(llm)(slot(), tmp_path / "x.jpg")
    assert v.shows_subject == "unsure" and len(llm.calls) == 3


def test_slot_check_clear_no_stops_at_first_rung(tmp_path):
    llm = FakeLLM({(True, None, 1024): check("no")})
    assert S.strong_checker(llm)(slot(), tmp_path / "x.jpg").shows_subject == "no" and len(llm.calls) == 1


def test_client_effort_override_is_sent_and_keyed(tmp_path):
    from pydantic import BaseModel

    from copilot.config import Settings
    from copilot.llm import LLM, LLMConfigError, Prompt

    class A(BaseModel):
        x: str

    calls = []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(output_parsed=A(x="1"), usage=SimpleNamespace(input_tokens=10, output_tokens=1))

    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path / "c", copilot_vision_model="v",
                   copilot_vision_price_in_per_m=1.0, copilot_vision_price_out_per_m=1.0,
                   copilot_vision_reasoning_effort="low")
    llm = LLM(cfg, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    p = tmp_path / "i.jpg"
    Image.new("RGB", (50, 40)).save(p)
    llm.vision_json(stage="t", prompt=Prompt("t", "1", "?"), image_path=p, schema=A)
    llm.vision_json(stage="t", prompt=Prompt("t", "1", "?"), image_path=p, schema=A, effort="medium")
    assert [c["reasoning"] for c in calls] == [{"effort": "low"}, {"effort": "medium"}]
    with pytest.raises(LLMConfigError, match="unknown reasoning effort"):
        llm.vision_json(stage="t", prompt=Prompt("t", "1", "?"), image_path=p, schema=A, effort="huge")
