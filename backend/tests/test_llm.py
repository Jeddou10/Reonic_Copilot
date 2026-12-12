"""copilot.llm minimal slice: cache, budget guard, cost log, downscaling, config errors. No network."""
from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import BaseModel

from copilot.config import REPO_ROOT, Settings
from copilot.llm import LLM, BudgetExceeded, CostLog, LLMConfigError, Prompt, check_max_usd, load_prompt, max_usd_arg
from copilot.llm.images import downscale_jpeg


class Answer(BaseModel):
    label: str


class FakeResponses:
    def __init__(self, tokens=(1000, 100)):
        self.calls: list[dict] = []
        self.tokens = tokens

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(output_parsed=Answer(label="roof"),
                               usage=SimpleNamespace(input_tokens=self.tokens[0], output_tokens=self.tokens[1]))


def make(tmp_path: Path, **over) -> tuple[LLM, FakeResponses]:
    values = {"copilot_cache_dir": tmp_path / "cache", "copilot_vision_model": "fake-vision",
              "copilot_vision_price_in_per_m": 1.0, "copilot_vision_price_out_per_m": 10.0, **over}
    cfg = Settings(_env_file=None, **values)
    fake = FakeResponses()
    return LLM(cfg, client=SimpleNamespace(responses=fake)), fake


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    p = tmp_path / "big.jpeg"
    Image.new("RGB", (2816, 1536), (120, 90, 60)).save(p)
    return p


PROMPT = Prompt(name="t", version="1", text="What is this?")


def test_call_then_cache_hit(tmp_path, photo):
    llm, fake = make(tmp_path)
    r1 = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    r2 = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert r1.parsed.label == r2.parsed.label == "roof"
    assert (r1.cache_hit, r2.cache_hit) == (False, True)
    assert len(fake.calls) == 1
    assert r1.usd == pytest.approx((1000 * 1.0 + 100 * 10.0) / 1e6)
    assert r2.usd == 0.0


def test_prompt_version_changes_cache_key(tmp_path, photo):
    llm, fake = make(tmp_path)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    llm.vision_json(stage="t", prompt=Prompt("t", "2", PROMPT.text), image_path=photo, schema=Answer)
    assert len(fake.calls) == 2


def test_no_cache_forces_call(tmp_path, photo):
    llm, fake = make(tmp_path)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, no_cache=True)
    assert len(fake.calls) == 2


def test_cost_log_one_line_per_call(tmp_path, photo):
    llm, _ = make(tmp_path)
    llm.vision_json(stage="triage", prompt=PROMPT, image_path=photo, schema=Answer)
    llm.vision_json(stage="triage", prompt=PROMPT, image_path=photo, schema=Answer)
    recs = llm.costs.records()
    assert [r["cacheHit"] for r in recs] == [False, True]
    assert recs[0]["stage"] == "triage" and recs[0]["inputTokens"] == 1000 and recs[0]["input"] == "big.jpeg"


def test_budget_guard_refuses_uncached_but_cache_still_works(tmp_path, photo):
    llm, fake = make(tmp_path, copilot_machine_budget_usd=0.0015)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)  # spends 0.002
    with pytest.raises(BudgetExceeded):
        llm.vision_json(stage="t", prompt=Prompt("t", "2", "other"), image_path=photo, schema=Answer)
    assert llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer).cache_hit
    assert len(fake.calls) == 1


def test_team_budget_also_applies(tmp_path, photo):
    llm, _ = make(tmp_path, copilot_budget_usd=0.001)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    with pytest.raises(BudgetExceeded):
        llm.vision_json(stage="t", prompt=Prompt("t", "2", "x"), image_path=photo, schema=Answer)


def test_missing_model_or_price_fails_closed(tmp_path, photo):
    llm, _ = make(tmp_path, copilot_vision_model="")
    with pytest.raises(LLMConfigError):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    llm, fake = make(tmp_path / "b", copilot_vision_price_in_per_m=0.0)
    with pytest.raises(LLMConfigError):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert fake.calls == []


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
@pytest.mark.parametrize("strong", [False, True])
def test_non_finite_vision_price_fails_closed_before_any_call(tmp_path, photo, bad, strong):
    """NaN passed `price <= 0`, so the cost became NaN and never exceeded the budget."""
    llm, fake = make(tmp_path, copilot_vision_price_out_per_m=bad, copilot_vision_strong_model="fake-strong",
                     copilot_vision_strong_price_in_per_m=bad, copilot_vision_strong_price_out_per_m=1.0)
    with pytest.raises(LLMConfigError, match="PRICE"):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, strong=strong)
    assert fake.calls == [] and llm.costs.records() == []


@pytest.mark.parametrize("limit", [float("nan"), float("inf")])
def test_budget_guard_refuses_a_non_finite_limit(tmp_path, limit):
    with pytest.raises(BudgetExceeded):
        CostLog(tmp_path / "log.jsonl").check_budget(limit)
    with pytest.raises(BudgetExceeded):
        CostLog(tmp_path / "log.jsonl").check_budget(1.0, estimated_usd=float("nan"))
    CostLog(tmp_path / "log.jsonl").check_budget(1.0, estimated_usd=0.5)  # a valid limit still passes


@pytest.mark.parametrize("bad", ["nan", "NaN", "inf", "-inf", "-1", "abc"])
def test_max_usd_must_be_finite_and_not_negative(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        max_usd_arg(bad)
    if bad != "abc":
        with pytest.raises(ValueError):
            check_max_usd(float(bad))
    assert max_usd_arg("0") == 0.0 and max_usd_arg("0.30") == 0.30 and check_max_usd(1) == 1.0


def test_missing_key_is_clear(tmp_path, photo):
    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path, copilot_vision_model="m", openai_api_key="",
                   copilot_vision_price_in_per_m=1, copilot_vision_price_out_per_m=1)
    with pytest.raises(LLMConfigError, match="OPENAI_API_KEY"):
        LLM(cfg).vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)


def test_request_shape(tmp_path, photo):
    llm, fake = make(tmp_path)
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, detail="low")
    kw = fake.calls[0]
    assert kw["model"] == "fake-vision" and kw["text_format"] is Answer
    content = kw["input"][0]["content"]
    assert content[0] == {"type": "input_text", "text": "What is this?"}
    assert content[1]["image_url"].startswith("data:image/jpeg;base64,") and content[1]["detail"] == "low"
    assert "temperature" not in kw and "reasoning" not in kw  # only sent when configured


def test_reasoning_effort_is_sent_logged_and_keyed(tmp_path, photo):
    llm, fake = make(tmp_path, copilot_vision_reasoning_effort="low")
    r = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert fake.calls[0]["reasoning"] == {"effort": "low"}
    assert llm.costs.records()[0]["reasoningEffort"] == "low"
    other, fake2 = make(tmp_path, copilot_vision_reasoning_effort="medium")  # same cache dir, different effort
    other.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert len(fake2.calls) == 1
    hit = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert hit.cache_hit and hit.original_usd == pytest.approx(r.usd) and hit.input_tokens == 1000


def test_downscale_long_side_and_no_upscale(tmp_path, photo):
    import io

    with Image.open(io.BytesIO(downscale_jpeg(photo, 1024))) as im:
        assert max(im.size) == 1024 and im.size == (1024, 559)
    small = tmp_path / "small.jpeg"
    Image.new("RGB", (400, 300)).save(small)
    with Image.open(io.BytesIO(downscale_jpeg(small, 1024))) as im:
        assert im.size == (400, 300)


def test_strong_tier_uses_its_own_model_price_and_effort(tmp_path, photo):
    llm, fake = make(tmp_path, copilot_vision_reasoning_effort="low", copilot_vision_strong_model="fake-strong",
                     copilot_vision_strong_price_in_per_m=5.0, copilot_vision_strong_price_out_per_m=30.0,
                     copilot_vision_strong_reasoning_effort="medium")
    cheap = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    strong = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, strong=True)
    assert [c["model"] for c in fake.calls] == ["fake-vision", "fake-strong"]  # different cache keys
    assert fake.calls[1]["reasoning"] == {"effort": "medium"}
    assert strong.usd == pytest.approx((1000 * 5.0 + 100 * 30.0) / 1e6) and strong.usd > cheap.usd
    assert [r["tier"] for r in llm.costs.records()] == ["default", "strong"]


def test_strong_tier_unset_fails_closed(tmp_path, photo):
    llm, fake = make(tmp_path)
    with pytest.raises(LLMConfigError, match="COPILOT_VISION_STRONG_MODEL"):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, strong=True)
    llm, fake = make(tmp_path / "b", copilot_vision_strong_model="s")
    with pytest.raises(LLMConfigError, match="COPILOT_VISION_STRONG_PRICE"):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer, strong=True)
    assert fake.calls == []


def test_empty_env_values_mean_unset():
    cfg = Settings(_env_file=None, copilot_vision_price_in_per_m="", copilot_temperature="",
                   copilot_vision_reasoning_effort="")
    assert (cfg.copilot_vision_price_in_per_m, cfg.copilot_temperature, cfg.copilot_vision_reasoning_effort) == (0.0, None, None)


def test_relative_cache_dir_is_repo_relative():
    cfg = Settings(_env_file=None, copilot_cache_dir=".cache/llm")
    assert cfg.copilot_cache_dir == REPO_ROOT / ".cache" / "llm"


def test_load_prompt_needs_version(tmp_path):
    good = tmp_path / "triage.md"
    good.write_text("version: 1.0\n\nClassify the photo.", encoding="utf-8")
    p = load_prompt(good)
    assert (p.name, p.version, p.text) == ("triage", "1.0", "Classify the photo.")
    bad = tmp_path / "bad.md"
    bad.write_text("Classify.", encoding="utf-8")
    with pytest.raises(ValueError):
        load_prompt(bad)


@pytest.mark.llm
def test_real_vision_smoke(tmp_path):
    """Costs a fraction of a cent. Run only with RUN_LLM_TESTS=1 and after asking."""
    p = tmp_path / "red.jpeg"
    Image.new("RGB", (64, 64), (220, 20, 20)).save(p)
    from copilot.config import settings

    llm = LLM(settings)
    r = llm.vision_json(stage="smoke", prompt=Prompt("smoke", "1", "Name the main colour in one word."),
                        image_path=p, schema=Answer, detail="low", no_cache=True)
    assert r.parsed.label
