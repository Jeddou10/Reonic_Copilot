"""Exercise the raw-audio -> transcript -> Fact Store path with no network."""
import json
import wave
from types import SimpleNamespace

from copilot import pipeline
from copilot.config import Settings
from copilot.fusion import FactStore, VisitContext
from copilot.llm import LLM
from copilot.transcript.models import RoleBatch

NOTE = "Der Heizkessel ist a gas boiler. The roof pitch is 40 degrees."


def _write_wave(path):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\xe8\x03\x18\xfc" * 4000)


def _callable_llm(tmp_path):
    requests = []

    def speech(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(text=NOTE)

    def text(**kwargs):
        requests.append(kwargs)
        job, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        anchor = {"turn": job["turns"][0]["turn"], "quote": job["turns"][0]["text"]}
        if schema is RoleBatch:
            body = {"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]}
        else:
            memo = job["source"] == "voice_note"
            if memo:
                last = job["turns"][-1]
                anchor = {"turn": last["turn"], "quote": last["text"]}
            body = {"facts": [{"topic": "roof.pitch_deg", "object_key": "main", "scope": "visited_property",
                               "kind": "stated", "value": 40 if memo else 35, "unit": "deg", "evidence": anchor,
                               "context": None, "replaces": None}]}
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    config = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", copilot_stt_model="fake-stt",
                      copilot_stt_price_per_min=0.0045, copilot_text_model="fake-text", copilot_tracing=False,
                      copilot_text_price_in_per_m=2, copilot_text_price_out_per_m=10)
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=speech)),
                             responses=SimpleNamespace(parse=text))
    return LLM(config, client=client), requests


def test_recording_mixes_with_meeting_in_fact_store_and_replays_from_cache(tmp_path):
    audio = tmp_path / "note.wav"
    _write_wave(audio)
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "H", "timeSeconds": 2,
                                                  "text": "I own the home; the roof pitch is 35 degrees."}]}),
                       encoding="utf-8")
    visit = pipeline.VisitInput.from_paths("recording", None, [], meeting)
    visit.raw_voice_notes = [audio]
    visit.voice_languages = ("de", "en")
    llm, calls = _callable_llm(tmp_path)
    result = pipeline.run_visit(visit, llm=llm, out_root=tmp_path / "runs")
    assert not result.run["contractErrors"]
    row, = result.run["voiceNotes"]
    assert row["status"] == "ready" and row["audioPath"] == str(audio.resolve())
    assert calls[0]["languages"] == ["de", "en"]
    sidecar = result.run_dir / row["sidecar"]
    segments = json.loads(sidecar.read_text(encoding="utf-8"))["segments"]
    assert " ".join(segment["text"] for segment in segments) == NOTE
    ctx = VisitContext.from_files(meeting, voice_notes={audio: sidecar})
    store = FactStore.load(result.run_dir / "fact_store.json", context=ctx)
    claim = store.claim("roof:main", "roof.pitch_deg")
    assert (claim.value, claim.status, claim.cross_source_disagreement) == (40, "resolved", True)
    assert store.facts[claim.opposing[0]].evidence[0].type == "transcript"
    evidence = store.facts[claim.winner].evidence[0]
    assert (evidence.type, evidence.file, evidence.segments, evidence.time, evidence.quote) == (
        "voice_note", "note.wav", [1], 0.5, "The roof pitch is 40 degrees.",
    )
    assert store.reverify() == []
    assert len(calls) == 4
    replay = pipeline.run_visit(visit, llm=LLM(llm.cfg), max_usd=0, out_root=None)
    assert replay.store.snapshot() == result.store.snapshot()
    assert replay.run["llm"] == {"calls": 4, "cacheHits": 4, "newSpendUsd": 0.0}


def test_uncached_recording_reports_failure_without_fabricating_facts(tmp_path):
    audio = tmp_path / "note.wav"
    _write_wave(audio)
    visit = pipeline.VisitInput.from_paths("recording", None, [])
    visit.raw_voice_notes = [audio]
    llm, calls = _callable_llm(tmp_path)
    result = pipeline.run_visit(visit, llm=llm, max_usd=0, out_root=tmp_path / "runs")
    assert not calls and not result.store.facts
    assert result.run["voiceNotes"][0]["status"] == "failed"
    assert any("No cached transcript" in warning for warning in result.run["warnings"])
    assert (result.run_dir / "fact_store.json").is_file()
    assert not (result.run_dir / "voice_notes").exists()


def test_voice_note_agreeing_with_a_measurement_does_not_create_a_dispute():
    """Cross-Check rule A (DECISIONS 2026-12-12): a source disputes a claim only when its own strongest fact lost.
    The meeting's strongest fact (measured 40) wins, the memo agrees; the homeowner's 30 lost inside the meeting, so
    there is no meeting-vs-memo dispute. A memo that disagrees still disputes: tests/test_cross_check_rules.py."""
    ctx = VisitContext.from_transcript_json({"segments": [
        {"speaker": "I", "text": "I measured 40 degrees."},
        {"speaker": "H", "text": "The roof is 30 degrees."},
    ]})
    ctx.add_voice_note("memo.wav", {"segments": [{"text": "The roof is 40 degrees."}]})
    store = FactStore(ctx)
    store.set_speaker("I", "consultant")
    store.set_speaker("H", "homeowner")
    for kind, value, evidence in [
        ("measured", 40, {"type": "transcript", "segments": [0], "quote": "I measured 40 degrees."}),
        ("stated", 30, {"type": "transcript", "segments": [1], "quote": "The roof is 30 degrees."}),
        ("stated", 40, {"type": "voice_note", "file": "memo.wav", "segments": [0], "quote": "The roof is 40 degrees."}),
    ]:
        assert store.record_fact({"topic": "roof.pitch_deg", "kind": kind, "value": value, "evidence": [evidence],
                                  "extractedBy": {"stage": "test"}}).ok
    claim = store.claim("roof:main", "roof.pitch_deg")
    assert claim.value == 40 and not claim.cross_source_disagreement and len(claim.opposing) == 1


def test_recording_cli_needs_no_manifest_or_checklist(monkeypatch, tmp_path):
    captured = {}

    def run(visit, **opts):
        captured.update(visit=visit, max_usd=opts["max_usd"])
        result = {key: {} for key in ("visitId", "mode", "answeredItems", "checklistItems", "photos", "photoFacts",
                                     "llm", "contractErrors")}
        result.update(voiceNotes=[{"status": "ready"}], stages=[{"stage": "transcript_facts", "status": "done"}])
        return SimpleNamespace(run=result, filled={"flags": [], "followUps": []}, run_dir=tmp_path)

    monkeypatch.setattr(pipeline, "run_visit", run)
    audio = tmp_path / "voice.m4a"
    assert pipeline.main(["--voice-note", str(audio), "--language", "de", "--language", "en"]) == 0
    assert captured["visit"].raw_voice_notes == [audio]
    assert captured["visit"].voice_languages == ("de", "en")
    assert captured["max_usd"] == 0.0
