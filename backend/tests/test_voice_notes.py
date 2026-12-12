"""Voice-note sidecars use the meeting transcript shape and retain the recognizer's wording. No network."""
from __future__ import annotations

import json
import struct
import wave
from shutil import copyfile
from types import SimpleNamespace

import pytest
from openai import APITimeoutError

from copilot.config import Settings
from copilot.fusion import FactStore, VisitContext
from copilot.llm import LLM, BudgetExceeded, TranscriptionError
from copilot.transcript import voice_notes

NOTE = "Die Tür ist 70, nein, 68 cm breit. I couldn't see the main fuse. Der Zähler lautet 1ESY0078."


def write_audio(path, *, silence=False):
    samples = (0, 0) if silence else (1000, -1000)
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        output.writeframes(struct.pack("<2h", *samples) * 4000)
    return path


@pytest.fixture
def audio(tmp_path):
    return write_audio(tmp_path / "visit.wav")


def make_llm(tmp_path, text=NOTE, **overrides):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=text)

    config = {"copilot_cache_dir": tmp_path / "cache", "copilot_stt_model": "test-stt",
              "copilot_stt_price_per_min": 0.0045, "copilot_tracing": False, **overrides}
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    return LLM(Settings(_env_file=None, **config), client=client), calls


def test_sidecar_preserves_original_text_and_loads_alongside_meeting(audio, tmp_path):
    llm, calls = make_llm(tmp_path)
    result = voice_notes.transcribe_voice_note(audio, llm=llm)
    sidecar = tmp_path / "note.json"
    sidecar.write_text(result.model_dump_json(by_alias=True, exclude_none=True), encoding="utf-8")
    assert json.loads(sidecar.read_text(encoding="utf-8")) == {
        "meetingName": "visit", "segments": [  # a steady tone has no pauses: times follow the text, not quotes
            {"timeSeconds": 0.0, "speaker": "Consultant", "text": "Die Tür ist 70, nein, 68 cm breit."},
            {"timeSeconds": 0.4, "speaker": "Consultant", "text": "I couldn't see the main fuse."},
            {"timeSeconds": 0.7, "speaker": "Consultant", "text": "Der Zähler lautet 1ESY0078."},
        ],
    }
    meeting = tmp_path / "meeting.json"
    meeting.write_text(json.dumps({"segments": [{"speaker": "Speaker 1", "timeSeconds": 3, "text": "Unrelated."}]}))
    ctx = VisitContext.from_files(meeting, voice_notes={audio: sidecar})
    assert ctx.segment(0).text == "Unrelated."
    assert ctx.voice_segment(audio.name, 0).text == "Die Tür ist 70, nein, 68 cm breit."
    assert ctx.voice_segment(audio.name, 2).time == 0.7
    result = FactStore(ctx).record_fact({
        "topic": "hp_indoor.passage_width_cm", "kind": "measured", "value": 68,
        "extractedBy": {"stage": "test"},
        "evidence": [{"type": "voice_note", "file": audio.name, "segments": [0], "quote": "68 cm breit"}],
    })
    assert result.ok, result.reasons
    request, = calls
    assert request["file"] == ("note.wav", audio.read_bytes())
    assert request["model"] == "test-stt" and request["response_format"] == "json"
    assert "language" not in request and "languages" not in request


def test_cache_keys_audio_and_optional_language_hints(audio, tmp_path):
    llm, calls = make_llm(tmp_path)
    voice_notes.transcribe_voice_note(audio, llm=llm)
    renamed = tmp_path / "another.wav"
    copyfile(audio, renamed)
    replay, no_calls = make_llm(tmp_path, copilot_machine_budget_usd=0, openai_api_key="")
    assert voice_notes.transcribe_voice_note(renamed, llm=replay, cache_only=True).meeting_name == "another"
    assert not no_calls
    voice_notes.transcribe_voice_note(audio, llm=llm, languages=("de", "en"))
    assert len(calls) == 2 and calls[-1]["languages"] == ["de", "en"]
    records = llm.costs.records()
    assert [r["cacheHit"] for r in records] == [False, True, False]
    assert records[0]["audioSeconds"] == pytest.approx(1.0) and records[1]["usd"] == 0.0


def test_original_scripts_and_detected_languages_are_saved_not_inferred(audio, tmp_path, monkeypatch):
    original = "Die Kellertür: 70 cm. Nein, elle fait 68 centimètres. العرض الصافي ٦٨ سنتيمترًا."
    llm, _ = make_llm(tmp_path)
    provider = SimpleNamespace(text=original, languages=[SimpleNamespace(code=c) for c in ("de", "fr", "ar", "ar")])
    monkeypatch.setattr(llm.client.audio.transcriptions, "create", lambda **_: provider)
    result = voice_notes.transcribe_voice_note(audio, llm=llm, languages=("de", "fr", "ar", "en"))
    data = json.loads(result.model_dump_json(by_alias=True, exclude_none=True))
    assert data["detectedLanguages"] == ["de", "fr", "ar"]  # request hints are not detections
    texts = [segment["text"] for segment in data["segments"]]
    assert texts == ["Die Kellertür: 70 cm. Nein, elle fait 68 centimètres.", "العرض الصافي ٦٨ سنتيمترًا."]
    assert " ".join(texts) == original
    assert voice_notes.transcribe_voice_note(audio, llm=llm, languages=("de", "fr", "ar", "en"), cache_only=True) == result


def test_uncached_audio_must_fit_remaining_budget(audio, tmp_path):
    llm, calls = make_llm(tmp_path, copilot_machine_budget_usd=0.000001)
    with pytest.raises(BudgetExceeded):
        voice_notes.transcribe_voice_note(audio, llm=llm)
    assert not calls


def test_cache_only_miss_never_calls_provider(audio, tmp_path):
    llm, calls = make_llm(tmp_path)
    with pytest.raises(BudgetExceeded, match="No cached transcript"):
        voice_notes.transcribe_voice_note(audio, llm=llm, cache_only=True)
    assert not calls


def test_timeout_does_not_resend_the_recording(audio, tmp_path, monkeypatch):
    llm, calls = make_llm(tmp_path)

    def timeout(**kwargs):
        calls.append(kwargs)
        request = SimpleNamespace(method="POST", url="https://example.invalid/transcriptions", headers={})
        raise APITimeoutError(request=request)

    monkeypatch.setattr(llm.client.audio.transcriptions, "create", timeout)
    with pytest.raises(TranscriptionError, match="request failed"):
        voice_notes.transcribe_voice_note(audio, llm=llm)
    assert len(calls) == 1 and llm.costs.records()[0]["chargeUncertain"] is True


def test_duplicate_audio_names_are_never_silently_replaced():
    ctx = VisitContext()
    ctx.add_voice_note("a/memo.wav", {"segments": [{"text": "First note."}]})
    with pytest.raises(ValueError, match="share the filename"):
        ctx.add_voice_note("b/memo.wav", {"segments": [{"text": "Different note."}]})
    assert ctx.voice_segment("memo.wav", 0).text == "First note."


def test_silence_and_corrupt_audio_are_not_sent(tmp_path):
    llm, calls = make_llm(tmp_path)
    silence = write_audio(tmp_path / "silence.wav", silence=True)
    corrupt = tmp_path / "corrupt.m4a"
    corrupt.write_bytes(b"not audio")
    for path in [silence, corrupt]:
        with pytest.raises(TranscriptionError):
            voice_notes.transcribe_voice_note(path, llm=llm)
    assert not calls


def test_cli_writes_utf8_sidecar_but_does_not_overwrite(audio, tmp_path, monkeypatch, capsys):
    llm, calls = make_llm(tmp_path)
    monkeypatch.setattr(voice_notes, "LLM", lambda *_: llm)
    sidecar = tmp_path / "generated" / "stt.json"
    args = [str(audio), "--out", str(sidecar)]
    assert voice_notes.main(args) == 0
    original = sidecar.read_text(encoding="utf-8")
    assert " ".join(segment["text"] for segment in json.loads(original)["segments"]) == NOTE
    assert voice_notes.main(args) == 1
    assert "already exists" in capsys.readouterr().err and len(calls) == 1
    assert sidecar.read_text(encoding="utf-8") == original


def test_empty_model_response_leaves_no_sidecar(audio, tmp_path, monkeypatch, capsys):
    llm, _ = make_llm(tmp_path, text=" \n")
    monkeypatch.setattr(voice_notes, "LLM", lambda *_: llm)
    sidecar = tmp_path / "empty.json"
    assert voice_notes.main([str(audio), "--out", str(sidecar)]) == 1
    assert not sidecar.exists()
    assert "no speech was recognised" in capsys.readouterr().err.lower()
    assert llm.costs.records()[0]["ok"] is False
