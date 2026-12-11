"""copilot.llm.tracing: Langfuse traces of model calls. No network: a fake client, or the real SDK with an
in-memory span exporter."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import BaseModel

from copilot.config import Settings
from copilot.llm import LLM, Prompt, Tracer


class Answer(BaseModel):
    label: str


ROOF = Answer(label="roof")


class FakeResponses:
    def __init__(self, parsed: Answer | None = ROOF):
        self.calls = 0
        self.parsed = parsed

    def parse(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(output_parsed=self.parsed, usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


class FakeObs:
    def __init__(self, kwargs):
        self.start = kwargs
        self.updates: list[dict] = []

    def update(self, **kw):
        self.updates.append(kw)

    def merged(self) -> dict:
        out = dict(self.start)
        for u in self.updates:  # like the SDK: metadata keys merge, other fields are replaced
            meta = {**(out.get("metadata") or {}), **(u.get("metadata") or {})}
            out.update({k: v for k, v in u.items() if v is not None}, metadata=meta)
        return out


class FakeLangfuse:
    def __init__(self, fail: bool = False):
        self.observations: list[FakeObs] = []
        self.fail = fail
        self.flushed = False

    @contextlib.contextmanager
    def start_as_current_observation(self, **kwargs):
        if self.fail:
            raise ConnectionError("langfuse down")
        obs = FakeObs(kwargs)
        self.observations.append(obs)
        yield obs

    def flush(self):
        self.flushed = True


def cfg(tmp_path: Path, **over) -> Settings:
    values = {"copilot_cache_dir": tmp_path / "cache", "copilot_vision_model": "fake-vision",
              "copilot_vision_price_in_per_m": 1.0, "copilot_vision_price_out_per_m": 10.0, **over}
    return Settings(_env_file=None, **values)


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    p = tmp_path / "roof.jpeg"
    Image.new("RGB", (300, 200), (120, 90, 60)).save(p)
    return p


PROMPT = Prompt(name="triage", version="3", text="What is this?")


def test_off_without_keys_and_never_imports_sdk(tmp_path):
    t = Tracer(cfg(tmp_path))
    assert not t.enabled
    with t.run("visit", session_id="v1") as run, t.generation(name="g", model="m", input="x") as gen:
        run.update(output="ignored")
        gen.record(output={"a": 1})
    t.flush()


def test_kill_switch_wins_over_keys(tmp_path):
    t = Tracer(cfg(tmp_path, langfuse_public_key="pk", langfuse_secret_key="sk", copilot_tracing=False))
    assert not t.enabled


def test_call_and_cache_hit_are_traced(tmp_path, photo):
    lf = FakeLangfuse()
    llm = LLM(cfg(tmp_path), client=SimpleNamespace(responses=FakeResponses()), tracer=Tracer(cfg(tmp_path), lf))
    llm.vision_json(stage="photo_triage", prompt=PROMPT, image_path=photo, schema=Answer)
    llm.vision_json(stage="photo_triage", prompt=PROMPT, image_path=photo, schema=Answer)

    call, hit = (o.merged() for o in lf.observations)
    assert call["as_type"] == "generation" and call["name"] == "photo_triage:triage"
    assert call["model"] == "fake-vision" and call["version"] == "3"
    assert call["output"] == {"label": "roof"}
    assert call["usage_details"] == {"input": 1000, "output": 100}
    assert call["cost_details"]["total"] == pytest.approx(0.002)  # same estimate as the cost log
    assert call["metadata"]["cacheHit"] is False and call["metadata"]["schema"] == "Answer"
    assert call["model_parameters"] == {"detail": "auto", "long_side": 1024, "max_output_tokens": 2000}
    image = call["input"][0]["content"][1]["image_url"]
    assert image.startswith("data:image/jpeg;base64,")  # the SDK uploads data URLs as media

    assert hit["metadata"]["cacheHit"] is True and hit["cost_details"]["total"] == 0.0
    assert hit["input"] == {"prompt": "What is this?", "image": "roof.jpeg"}


def test_trace_images_off_sends_only_the_name(tmp_path, photo):
    lf = FakeLangfuse()
    c = cfg(tmp_path, copilot_trace_images=False)
    llm = LLM(c, client=SimpleNamespace(responses=FakeResponses()), tracer=Tracer(c, lf))
    llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert "base64" not in json.dumps(lf.observations[0].merged()["input"])


def test_failed_call_is_marked_error_and_still_raises(tmp_path, photo):
    lf = FakeLangfuse()
    llm = LLM(cfg(tmp_path), client=SimpleNamespace(responses=FakeResponses(parsed=None)),
              tracer=Tracer(cfg(tmp_path), lf))
    with pytest.raises(RuntimeError, match="no parseable output"):
        llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    obs = lf.observations[0].merged()
    assert obs["level"] == "ERROR" and "no parseable output" in obs["status_message"]


def test_langfuse_failure_never_breaks_the_pipeline(tmp_path, photo, caplog):
    lf = FakeLangfuse(fail=True)
    fake = FakeResponses()
    llm = LLM(cfg(tmp_path), client=SimpleNamespace(responses=fake), tracer=Tracer(cfg(tmp_path), lf))
    with llm.tracer.run("visit", session_id="v1"):
        r = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
        r2 = llm.vision_json(stage="t", prompt=PROMPT, image_path=photo, schema=Answer)
    assert r.parsed.label == "roof" and r2.cache_hit and fake.calls == 1
    assert sum("Langfuse tracing" in m for m in caplog.messages) == 1  # warned once, not per call


def test_real_sdk_groups_a_visit_into_one_trace(tmp_path, photo):
    """The real Langfuse SDK with an in-memory exporter: checks the attributes we rely on actually land."""
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    lf = Langfuse(public_key="pk-test", secret_key="sk-test", base_url="http://localhost:9",
                  tracer_provider=TracerProvider(), span_exporter=exporter)
    c = cfg(tmp_path, copilot_trace_images=False, langfuse_user_id="tester")
    llm = LLM(c, client=SimpleNamespace(responses=FakeResponses()), tracer=Tracer(c, lf))
    with llm.tracer.run("visit", session_id="visit-001", tags=["eval"]):
        llm.vision_json(stage="photo_triage", prompt=PROMPT, image_path=photo, schema=Answer)
    llm.tracer.flush()

    spans = {s.name: s for s in exporter.get_finished_spans()}
    run, gen = spans["visit"], spans["photo_triage:triage"]
    assert gen.context.trace_id == run.context.trace_id and gen.parent.span_id == run.context.span_id
    a = dict(gen.attributes)
    assert a["langfuse.observation.type"] == "generation"
    assert a["langfuse.observation.model.name"] == "fake-vision"
    assert json.loads(a["langfuse.observation.usage_details"]) == {"input": 1000, "output": 100}
    assert a["session.id"] == "visit-001" and a["user.id"] == "tester"
    meta = {k.rsplit(".", 1)[1] for k in a if k.startswith("langfuse.observation.metadata.")}
    assert {"stage", "schema", "cacheHit", "latencyS"} <= meta  # start and record() metadata both kept
    lf.shutdown()


def test_blank_env_values_keep_defaults(tmp_path):
    """A .env copied from .env.example has `KEY=` lines; they must not crash settings or turn tracing on."""
    env = tmp_path / ".env"
    env.write_text("COPILOT_VISION_PRICE_IN_PER_M=\nCOPILOT_TEMPERATURE=\nCOPILOT_BUDGET_USD=\n"
                   "LANGFUSE_PUBLIC_KEY=\nLANGFUSE_SECRET_KEY=\nCOPILOT_TRACING=\n", encoding="utf-8")
    c = Settings(_env_file=env)
    assert c.copilot_vision_price_in_per_m == 0.0 and c.copilot_temperature is None
    assert c.copilot_budget_usd == 60.0 and c.copilot_tracing is True
    assert not Tracer(c).enabled
