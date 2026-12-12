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
    assert c.copilot_budget_usd is None and c.copilot_tracing is True  # None = no limit (12 Dec)
    assert not Tracer(c).enabled


# ------------------------------------------------------------------ text calls, voice notes, one trace per visit

class Words(BaseModel):
    words: list[str]


def text_cfg(tmp_path: Path, **over) -> Settings:
    return cfg(tmp_path, copilot_text_model="fake-text", copilot_text_price_in_per_m=2.0,
               copilot_text_price_out_per_m=10.0, **over)


def test_text_call_and_cache_hit_are_traced_with_the_window_as_input(tmp_path):
    lf, c = FakeLangfuse(), text_cfg(tmp_path)
    parse = lambda **kw: SimpleNamespace(status="completed", output_parsed=Words(words=["tank"]),
                                         usage=SimpleNamespace(input_tokens=500, output_tokens=50))
    llm = LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)), tracer=Tracer(c, lf))
    window = {"turns": [{"turn": "1:0", "text": "The tank holds 300 litres."}]}
    for _ in range(2):
        llm.text_json(stage="transcript_extract", prompt=PROMPT, payload=window, schema=Words)

    call, hit = (o.merged() for o in lf.observations)
    assert call["as_type"] == "generation" and call["name"] == "transcript_extract:triage"
    assert call["model"] == "fake-text" and call["version"] == "3"
    assert call["input"] == [{"role": "system", "content": "What is this?"},
                             {"role": "user", "content": json.dumps(window, ensure_ascii=False, indent=1)}]
    assert call["output"] == {"words": ["tank"]} and call["usage_details"] == {"input": 500, "output": 50}
    assert call["cost_details"]["total"] == pytest.approx(0.0015)  # same estimate as the cost log
    assert call["metadata"]["cacheHit"] is False and "The tank" not in json.dumps(call["metadata"])
    assert hit["metadata"]["cacheHit"] is True and hit["cost_details"]["total"] == 0.0


def test_refused_text_call_is_marked_error(tmp_path):
    lf, c = FakeLangfuse(), text_cfg(tmp_path)
    parse = lambda **kw: SimpleNamespace(status="incomplete", output_parsed=None, usage=None,
                                         incomplete_details=SimpleNamespace(reason="content_filter"))
    llm = LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)), tracer=Tracer(c, lf))
    with pytest.raises(Exception, match="refused"):
        llm.text_json(stage="t", prompt=PROMPT, payload={"x": 1}, schema=Words)
    assert lf.observations[0].merged()["level"] == "ERROR"


def test_voice_note_is_traced_without_the_recording_or_its_name(tmp_path):
    import struct
    import wave

    audio = tmp_path / "Mueller private.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(struct.pack("<2h", 1000, -1000) * 4000)
    lf = FakeLangfuse()
    c = cfg(tmp_path, copilot_stt_model="fake-stt", copilot_stt_price_per_min=0.006)
    create = lambda **kw: SimpleNamespace(text="Der Tank hat 300 Liter.")
    llm = LLM(c, client=SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create))),
              tracer=Tracer(c, lf))
    llm.transcribe_audio(audio_path=audio, prompt=PROMPT)
    obs = lf.observations[0].merged()
    assert obs["name"] == "voice_note:triage" and obs["output"] == "Der Tank hat 300 Liter."
    assert obs["input"]["audio"] == "note.wav" and "Mueller" not in json.dumps(obs)
    assert obs["cost_details"]["total"] == pytest.approx(0.0001) and obs["metadata"]["audioSeconds"] == pytest.approx(1.0)


def _real_sdk(public_key: str):
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    lf = Langfuse(public_key=public_key, secret_key="sk-test", base_url="http://localhost:9",
                  tracer_provider=TracerProvider(), span_exporter=exporter)
    return lf, exporter


def test_calls_from_worker_threads_stay_in_the_stage_span(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from copilot.llm import context_map

    lf, exporter = _real_sdk("pk-threads")
    c = cfg(tmp_path, copilot_trace_images=False)
    llm = LLM(c, client=SimpleNamespace(responses=FakeResponses()), tracer=Tracer(c, lf))
    photos = []
    for i in range(3):  # one photo per thread, as in a visit (identical requests would share one cache file)
        photos.append(tmp_path / f"p{i}.jpeg")
        Image.new("RGB", (300, 200), (40 * i, 90, 60)).save(photos[-1])
    with (llm.tracer.run("visit", session_id="v-threads"), llm.tracer.span("triage"),
          ThreadPoolExecutor(max_workers=3) as pool):
        list(context_map(pool, lambda p: llm.vision_json(stage=f"photo-{p.stem}", prompt=PROMPT, image_path=p,
                                                         schema=Answer), photos))
    llm.tracer.flush()
    spans = exporter.get_finished_spans()
    stage = next(s for s in spans if s.name == "triage")
    calls = [s for s in spans if s.name.startswith("photo")]
    assert len(calls) == 3
    assert all(s.parent is not None and s.parent.span_id == stage.context.span_id for s in calls)
    assert all(dict(s.attributes).get("session.id") == "v-threads" for s in calls)
    lf.shutdown()


def test_run_visit_is_one_trace_with_a_span_per_stage(tmp_path):
    """A transcript-only visit through the real pipeline: root `site-visit` (session = visit id), stage spans, and
    the transcript analyst's model calls nested in the `transcript_facts` span."""
    from copilot import pipeline
    from copilot.config import REPO_ROOT
    from copilot.transcript.models import RoleBatch

    def text(**kwargs):
        job, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        anchor = {"turn": job["turns"][0]["turn"], "quote": job["turns"][0]["text"]}
        body = ({"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]} if schema is RoleBatch else
                {"facts": [{"topic": "customer.wants_heat_pump", "object_key": "main", "scope": "visited_property",
                            "kind": "stated", "value": False, "unit": None, "evidence": anchor, "context": None,
                            "replaces": None}]})
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    lf, exporter = _real_sdk("pk-visit")
    c = text_cfg(tmp_path)
    llm = LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=text)), tracer=Tracer(c, lf))
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 3,
                                                 "text": "We do not want a heat pump."}]}), encoding="utf-8")
    checklist = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
    if not checklist.exists():
        pytest.skip("organizer checklist not unpacked (data/raw)")
    visit = pipeline.VisitInput.from_paths("trace-visit", checklist, [], meeting)
    res = pipeline.run_visit(visit, mode="model", llm=llm, double_check=False, inspect=False, out_root=None)
    lf.shutdown()

    spans = exporter.get_finished_spans()
    root = next(s for s in spans if s.name == "site-visit")
    assert root.parent is None and {s.context.trace_id for s in spans} == {root.context.trace_id}
    a = dict(root.attributes)
    assert a["session.id"] == "trace-visit"
    assert json.loads(a["langfuse.observation.input"])["visitId"] == "trace-visit"
    out = json.loads(a["langfuse.observation.output"])
    assert out["answeredItems"] == res.run["answeredItems"] and out["contractErrors"] == 0
    stages = {s.name: s for s in spans if s.parent is not None and s.parent.span_id == root.context.span_id}
    assert {"ingest", "transcript_facts", "triage", "slots", "cross_check", "item_answering", "flag_rules",
            "grounding", "assembly"} <= set(stages)
    talk = [s for s in spans if dict(s.attributes).get("langfuse.observation.type") == "generation"]
    assert talk and all(s.parent.span_id == stages["transcript_facts"].context.span_id for s in talk)


# ------------------------------------------------------------------ COPILOT_TRACE_TEXT=0: no transcript text in traces

def sent(lf: FakeLangfuse) -> str:
    """Everything the fake Langfuse client received, as one string."""
    return json.dumps([[o.start, *o.updates] for o in lf.observations], ensure_ascii=False, default=str)


def test_trace_text_off_keeps_transcript_out_of_text_calls(tmp_path):
    lf, c = FakeLangfuse(), text_cfg(tmp_path, copilot_trace_text=False)
    parse = lambda **kw: SimpleNamespace(status="completed", output_parsed=Words(words=["Kesselraum", "Pufferspeicher"]),
                                         usage=SimpleNamespace(input_tokens=500, output_tokens=50))
    llm = LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)), tracer=Tracer(c, lf))
    window = {"turns": [{"turn": "1:0", "text": "Der Kesselraum ist im Keller."}]}
    for _ in range(2):  # live call, then cache hit
        assert llm.text_json(stage="transcript_extract", prompt=PROMPT, payload=window, schema=Words).parsed.words
    assert "Kesselraum" not in sent(lf) and "Pufferspeicher" not in sent(lf) and "Keller" not in sent(lf)
    call, hit = (o.merged() for o in lf.observations)
    assert call["input"][0] == {"role": "system", "content": "What is this?"} and "redacted" in call["input"][1]["content"]
    assert call["output"] == hit["output"] == {"redacted": True, "words": 2}
    assert call["model"] == "fake-text" and call["version"] == "3" and call["usage_details"] == {"input": 500, "output": 50}
    assert call["cost_details"]["total"] == pytest.approx(0.0015) and call["metadata"]["latencyS"] >= 0
    assert hit["metadata"]["cacheHit"] is True


def test_trace_text_off_keeps_the_voice_note_transcript_out(tmp_path):
    import struct
    import wave

    audio = tmp_path / "note.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(struct.pack("<2h", 1000, -1000) * 4000)
    lf = FakeLangfuse()
    c = cfg(tmp_path, copilot_stt_model="fake-stt", copilot_stt_price_per_min=0.006, copilot_trace_text=False)
    create = lambda **kw: SimpleNamespace(text="Der Tank hat 300 Liter.")
    llm = LLM(c, client=SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create))),
              tracer=Tracer(c, lf))
    for _ in range(2):  # live call, then cache hit
        assert llm.transcribe_audio(audio_path=audio, prompt=PROMPT).parsed.text == "Der Tank hat 300 Liter."
    assert "Tank" not in sent(lf) and "Liter" not in sent(lf)
    call, hit = (o.merged() for o in lf.observations)
    assert call["output"] == {"redacted": True, "characters": 23} and hit["output"]["redacted"] is True
    assert call["cost_details"]["total"] == pytest.approx(0.0001) and call["metadata"]["audioSeconds"] == pytest.approx(1.0)
    assert call["model"] == "fake-stt" and hit["metadata"]["cacheHit"] is True


@pytest.mark.parametrize("trace_text", [True, False])
def test_trace_text_switch_on_a_whole_visit_trace(tmp_path, trace_text):
    """The real SDK over a transcript-only visit: with COPILOT_TRACE_TEXT=0 the transcript sentence (also quoted back
    as fact evidence) appears in no exported span; with the default it does, as before."""
    from copilot import pipeline
    from copilot.config import REPO_ROOT
    from copilot.transcript.models import RoleBatch

    checklist = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
    if not checklist.exists():
        pytest.skip("organizer checklist not unpacked (data/raw)")

    def text(**kwargs):
        job, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        anchor = {"turn": job["turns"][0]["turn"], "quote": job["turns"][0]["text"]}
        body = ({"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]} if schema is RoleBatch else
                {"facts": [{"topic": "customer.wants_heat_pump", "object_key": "main", "scope": "visited_property",
                            "kind": "stated", "value": False, "unit": None, "evidence": anchor, "context": None,
                            "replaces": None}]})
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    lf, exporter = _real_sdk(f"pk-text-{trace_text}")
    c = text_cfg(tmp_path, copilot_trace_text=trace_text)
    llm = LLM(c, client=SimpleNamespace(responses=SimpleNamespace(parse=text)), tracer=Tracer(c, lf))
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 3,
                                                 "text": "We do not want a heat pump."}]}), encoding="utf-8")
    visit = pipeline.VisitInput.from_paths("trace-text", checklist, [], meeting)
    pipeline.run_visit(visit, mode="model", llm=llm, double_check=False, inspect=False, out_root=None)
    lf.shutdown()

    spans = exporter.get_finished_spans()
    exported = json.dumps([{**dict(s.attributes), "name": s.name, "events": [dict(e.attributes or {}) for e in s.events],
                            "status": s.status.description} for s in spans], ensure_ascii=False, default=str)
    assert any(dict(s.attributes).get("langfuse.observation.type") == "generation" for s in spans)
    assert ("do not want a heat pump" in exported) is trace_text
