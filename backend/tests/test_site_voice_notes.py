"""The post-run note API with real refine/grounding and a fake model provider."""
import io
import json
import threading
import wave
from types import SimpleNamespace

from fastapi.testclient import TestClient

from copilot.api import create_app, notes
from copilot.config import Settings
from copilot.llm import LLM
from copilot.pipeline import run_visit
from copilot.transcript.models import RoleBatch
from copilot.transcript.voice_notes import transcribe_voice_note

CHECKLIST = {"type": "h360Offer", "blocks": [{"name": "Main", "segments": [{"name": "Roof", "items": [
    {"id": "roof-pitch", "type": "Freetext", "title": "Roof pitch", "parts": [{"id": "p", "text": "Pitch"}]},
    {"id": "installer-note", "type": "Freetext", "title": "Internal comment", "parts": [{"id": "q", "text": "Notes"}]},
    {"id": "sign", "type": "Signature", "title": "Customer signature", "parts": [{"id": "s", "title": "Sign"}]},
]}]}]}
MEETING = {"segments": [{"speaker": "H", "timeSeconds": 0, "text": "I own the house; the roof pitch is 35 degrees."}]}
NOTE = "I measured a roof pitch of 40 degrees."


def wave_bytes(amplitude=2000):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(amplitude.to_bytes(2, "little", signed=True) * 4000)
    return out.getvalue()


def fixtures(tmp_path, monkeypatch):
    calls = []

    def speech(**kwargs):
        calls.append("stt")
        return SimpleNamespace(text=NOTE)

    def text(**kwargs):
        payload, schema = json.loads(kwargs["input"]), kwargs["text_format"]
        turn = payload["turns"][0]
        anchor = {"turn": turn["turn"], "quote": turn["text"]}
        if schema is RoleBatch:
            calls.append("roles")
            body = {"roles": [{"label": "H", "role": "homeowner", "anchors": [anchor]}]}
        else:
            source = payload["source"]
            calls.append(source)
            memo = source == "voice_note"
            body = {"facts": [{"topic": "roof.pitch_deg", "value": 40 if memo else 35, "unit": "deg",
                              "kind": "measured" if memo else "stated", "object_key": "main",
                              "scope": "visited_property", "evidence": anchor, "context": None, "replaces": None}]}
        return SimpleNamespace(status="completed", output_parsed=schema.model_validate(body))

    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", copilot_tracing=False,
                   copilot_stt_model="fake-stt", copilot_text_model="fake-text", copilot_stt_price_per_min=0.0045,
                   copilot_text_price_in_per_m=0.1, copilot_text_price_out_per_m=0.5,
                   copilot_text_max_output_tokens=3000)
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=speech)),
                             responses=SimpleNamespace(parse=text))
    llm = LLM(cfg, client=client, reserve_text=True)
    monkeypatch.setattr(notes, "note_llm", lambda cap: llm)

    def run(visit, **kwargs):
        return run_visit(visit, llm=llm, double_check=False, **kwargs)

    def app():
        return create_app(out_root=tmp_path / "out", mode="model", run_fn=run, spend_allowed_usd=0.1)

    return app, llm, calls


def new_visit(client, vid="house-a"):
    upload = client.post("/api/visits", data={"visitId": vid}, files={
        "transcript": ("meeting.json", json.dumps(MEETING)), "checklist": ("list.json", json.dumps(CHECKLIST)),
    })
    assert upload.status_code == 201, upload.text
    result = client.post(f"/api/visits/{vid}/run?wait=true", json={"maxUsd": 0.1})
    assert result.json()["status"] == "done", result.text
    return f"/api/visits/{vid}"


def add(client, base, data=None, max_usd=0):
    return client.post(base + "/voice-notes", files={"audio": ("note.wav", wave_bytes() if data is None else data)},
                       data={"maxUsd": max_usd})


def finish(client, api, base, response):
    assert response.status_code == 202, response.text
    api.state.visits.wait(base.rsplit("/", 1)[-1], timeout=10)
    return client.get(f"{base}/voice-notes/{response.json()['noteId']}").json()


def test_post_run_note_updates_checklist_and_replays_without_model_cache(tmp_path, monkeypatch):
    make, llm, calls = fixtures(tmp_path, monkeypatch)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        assert calls == ["roles", "meeting"]
        edit = client.patch(base + "/items/installer-note", json={"author": "Installer", "value": {"text": "Keep my edit"}})
        assert edit.status_code == 200, edit.text
        original = client.get(base + "/result").json()
        note = finish(client, api, base, add(client, base, max_usd=0.1))
        assert note["status"] == "applied", note
        assert calls == ["roles", "meeting", "stt", "voice_note"]
        result = client.get(base + "/result").json()
        assert {"file": note["file"], "text": NOTE} in result["noteTranscripts"]
        assert note["resultRevision"] == result["resultRevision"] != original["resultRevision"]
        assert "roof-pitch" in note["delta"]["changedItemIds"]
        items = result["filled"]["items"]
        assert items["installer-note"] == original["filled"]["items"]["installer-note"]
        pitch = items["roof-pitch"]
        assert pitch["status"] == "conflict", pitch
        assert {e["type"] for e in pitch["evidence"]} == {"transcript", "voice_note"}
        assert any(e.get("file") == note["file"] and e["quote"] in NOTE for e in pitch["evidence"])
        assert items["sign"]["value"] is None
        assert add(client, base, max_usd=0.1).json()["noteId"] == note["noteId"]
        note_url = f"{base}/voice-notes/{note['noteId']}"
        assert client.get(note_url + "/audio").content == wave_bytes()
        transcript = client.get(note_url + "/transcript")
        assert note["hasTranscript"] and transcript.json()["segments"][0]["text"] == NOTE
        assert "no-store" in transcript.headers["Cache-Control"]
        new_visit(client, "house-b")
        assert client.get(note_url.replace("house-a", "house-b") + "/audio").status_code == 404
        assert client.get(note_url.replace("house-a", "house-b") + "/transcript").status_code == 404
        edit = client.patch(base + "/items/roof-pitch", json={"author": "Installer", "value": {"text": "40° checked"}})
        assert edit.status_code == 200, edit.text
        items = edit.json()["filled"]["items"]
        assert any(e["type"] == "voice_note" for e in items["roof-pitch"]["history"][0]["evidence"])
        # Keep the meeting cache (the existing rebuild path needs it), remove the *new note* cache entries.
        removed = 0
        for file in llm.cfg.copilot_cache_dir.glob("responses/*/*.json"):
            if NOTE in file.read_text():
                file.unlink()
                removed += 1
        assert removed == 2
        call_count = len(calls)
    restarted = make()
    with TestClient(restarted) as client:
        client.get(base)
        restarted.state.visits.wait("house-a", timeout=10)
        replayed = client.get(base + "/result").json()
        assert replayed["filled"]["items"] == items
        assert client.get(note_url).json()["status"] == "applied"
        assert len(calls) == call_count
        assert client.post(base + "/run?wait=true", json={}).json()["status"] == "done"
        assert client.get(base + "/result").json()["filled"]["items"] == items
        assert len(calls) == call_count


def test_cache_misses_are_retryable_without_changing_the_live_result(tmp_path, monkeypatch):
    make, llm, calls = fixtures(tmp_path, monkeypatch)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        revision = client.get(base + "/result").json()["resultRevision"]
        assert add(client, base, b"not audio").status_code == 422
        assert add(client, base, wave_bytes(0)).status_code == 422
        assert add(client, base, max_usd=1).status_code == 422
        assert client.get(base + "/voice-notes").json() == []
        note = finish(client, api, base, add(client, base))
        assert note["status"] == "not_analysed" and "speech" in note["reason"]
        assert not note["hasTranscript"]
        assert calls == ["roles", "meeting"]
        assert client.get(base + "/result").json()["resultRevision"] == revision
        audio = tmp_path / "seed.wav"
        audio.write_bytes(wave_bytes())
        transcribe_voice_note(audio, llm=llm)
        url = f"{base}/voice-notes/{note['noteId']}/retry"
        note = finish(client, api, base, client.post(url, json={"maxUsd": 0}))
        assert note["status"] == "not_analysed" and "transcript analysis" in note["reason"]
        assert note["hasTranscript"]
        assert calls == ["roles", "meeting", "stt"]
        assert client.get(base + "/result").json()["resultRevision"] == revision
        # No maxUsd (what the page sends) = the server's allowance, not cached-only (12 Dec: notes must analyse).
        note = finish(client, api, base, client.post(url, json={}))
        assert note["status"] == "applied", note
        assert calls == ["roles", "meeting", "stt", "voice_note"]


def test_note_job_reserves_the_visit_and_ignores_overlapping_uploads(tmp_path, monkeypatch):
    make, _, _ = fixtures(tmp_path, monkeypatch)
    entered, release = threading.Event(), threading.Event()
    analyse = notes.analyse

    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return analyse(*args, **kwargs)

    monkeypatch.setattr(notes, "analyse", blocked)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        started = add(client, base)
        try:
            assert started.status_code == 202 and entered.wait(10)
            assert client.post(base + "/run", json={}).status_code == 409
        finally:
            release.set()
        note = finish(client, api, base, started)
        assert add(client, base).json()["noteId"] == note["noteId"]
        assert len(client.get(base + "/voice-notes").json()) == 1


def test_note_text_reservation_refuses_a_provider_call_before_budget_is_exhausted(tmp_path, monkeypatch):
    make, llm, calls = fixtures(tmp_path, monkeypatch)
    audio = tmp_path / "memo.wav"
    audio.write_bytes(wave_bytes())
    transcribe_voice_note(audio, llm=llm)
    # Cached STT fits, but the reserved text request exceeds the positive remaining balance.
    tight = llm.cfg.model_copy(update={"copilot_machine_budget_usd": llm.costs.total_usd() + 0.0001})
    monkeypatch.setattr(notes, "note_llm", lambda _cap: LLM(tight, client=llm.client, reserve_text=True))
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        note = finish(client, api, base, add(client, base, max_usd=0.0001))
        assert note["status"] == "not_analysed" and "analysis would exceed" in note["reason"]
        assert note["newSpendUsd"] == 0
        assert "voice_note" not in calls


def test_note_only_allowance_needs_models_and_does_not_enable_general_spend(tmp_path, monkeypatch):
    from copilot.api import settings

    monkeypatch.setattr(settings, "copilot_api_max_usd", 0.0)
    monkeypatch.setattr(settings, "copilot_api_voice_note_max_usd", 0.08)
    monkeypatch.setattr(settings, "openai_api_key", "test-not-a-key")
    monkeypatch.setattr(settings, "copilot_stt_model", "fake-stt")
    monkeypatch.setattr(settings, "copilot_stt_price_per_min", 0.0045)
    monkeypatch.setattr(settings, "copilot_text_price_in_per_m", 0.1)
    monkeypatch.setattr(settings, "copilot_text_price_out_per_m", 0.5)
    monkeypatch.setattr(settings, "copilot_text_model", "")
    with TestClient(create_app(out_root=tmp_path)) as client:
        health = client.get("/api/health").json()
        assert health["spendAllowedUsd"] == 0
        assert health["voiceNotes"]["maxUsd"] == 0
        assert "text model" in health["voiceNotes"]["analysisUnavailable"]
        monkeypatch.setattr(settings, "copilot_text_model", "fake-text")
        health = client.get("/api/health").json()
        assert health["voiceNotes"]["maxUsd"] == 0.08
        assert health["voiceNotes"]["analysisUnavailable"] is None
        assert client.post("/api/visits/demo/run", json={"maxUsd": 0.01}).status_code == 403

def test_note_allowance_follows_open_spending(tmp_path, monkeypatch):
    """User decision 12 Dec: API spending open = no fixed per-note cap, only the laptop's budget guards."""
    from copilot.api import settings

    for key, value in {"openai_api_key": "test-not-a-key", "copilot_stt_model": "fake-stt",
                       "copilot_text_model": "fake-text", "copilot_stt_price_per_min": 0.0045,
                       "copilot_text_price_in_per_m": 0.1, "copilot_text_price_out_per_m": 0.5}.items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(notes, "headroom_usd", lambda: 5.25)
    open_api = TestClient(create_app(out_root=tmp_path / "open", mode="model", spend_allowed_usd=None))
    assert open_api.get("/api/health").json()["voiceNotes"]["maxUsd"] == 5.25
    capped = TestClient(create_app(out_root=tmp_path / "capped", mode="model", spend_allowed_usd=1.0))
    assert capped.get("/api/health").json()["voiceNotes"]["maxUsd"] == 1.0  # no fixed $0.10 per note any more
    base = "/api/visits/missing/voice-notes"
    # open: a note may ask for any amount (then 404: the visit does not exist, the spend check passed)
    assert open_api.post(base, files={"audio": ("n.wav", wave_bytes())}, data={"maxUsd": 0.5}).status_code == 404
    assert capped.post(base, files={"audio": ("n.wav", wave_bytes())}, data={"maxUsd": 0.5}).status_code == 404
    # capped: never above the server's cap
    assert capped.post(base, files={"audio": ("n.wav", wave_bytes())}, data={"maxUsd": 1.5}).status_code == 422
    # no budget guard set (the default since 12 Dec): no limit at all, the page shows null
    monkeypatch.setattr(notes, "headroom_usd", lambda: None)
    assert open_api.get("/api/health").json()["voiceNotes"]["maxUsd"] is None
    offline = TestClient(create_app(out_root=tmp_path / "off", mode="offline", spend_allowed_usd=None))
    assert offline.get("/api/health").json()["voiceNotes"]["maxUsd"] == 0.0


def test_headroom_is_what_the_budget_guards_leave(tmp_path, monkeypatch):
    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache", copilot_budget_usd=60.0,
                   copilot_machine_budget_usd=22.0)
    monkeypatch.setattr(notes, "settings", cfg)
    assert notes.headroom_usd() == 22.0
    LLM(cfg).costs.append({"usd": 16.759, "cacheHit": False})
    assert notes.headroom_usd() == 5.24
    monkeypatch.setattr(notes, "settings", Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache"))
    assert notes.headroom_usd() is None  # no guard set: no limit


def test_uncapped_note_llm_has_no_budget_and_full_output(tmp_path, monkeypatch):
    """The 12 Dec failure ("Transcript analysis would exceed the available budget"): a note must not be squeezed by
    a per-note cap. Unset guards + no cap = no budget check and the normal output-token limit."""
    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path / "cache")
    monkeypatch.setattr(notes, "settings", cfg)
    LLM(cfg).costs.append({"usd": 50.0, "cacheHit": False})
    llm = notes.note_llm(None)
    assert llm.cfg.copilot_machine_budget_usd is None and llm.cfg.copilot_budget_usd is None
    assert llm.cfg.copilot_text_max_output_tokens == cfg.copilot_text_max_output_tokens
    llm.costs.check_budget(None, estimated_usd=1000.0)  # no limit: never raises
    assert notes.note_llm(0.0).cfg.copilot_machine_budget_usd == 50.0  # 0 = cached answers only


def test_a_recording_with_no_speech_says_so_instead_of_a_generic_failure(tmp_path, monkeypatch):
    """The speech model returns no text (no clear speech): the note is kept as not analysed with the reason, so the
    installer records again instead of retrying the same audio."""
    import test_site_voice_notes as here

    make, _llm, calls = fixtures(tmp_path, monkeypatch)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        monkeypatch.setattr(here, "NOTE", "")
        note = finish(client, api, base, add(client, base, max_usd=0.1))
        assert note["status"] == "not_analysed", note
        assert "No speech was recognised" in note["reason"]
        assert calls == ["roles", "meeting", "stt"]
