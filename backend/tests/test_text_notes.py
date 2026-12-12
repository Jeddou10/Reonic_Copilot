"""WhatsApp and email messages as written site notes: the voice-note path without speech-to-text."""
from fastapi.testclient import TestClient
from test_site_voice_notes import fixtures, new_visit

MESSAGE = "I measured a roof pitch of 40 degrees."


def send(client, base, text=MESSAGE, channel="whatsapp", **extra):
    return client.post(base + "/text-notes", json={"channel": channel, "text": text, **extra})


def finish(client, api, base, response):
    assert response.status_code == 202, response.text
    api.state.visits.wait(base.rsplit("/", 1)[-1], timeout=10)
    return client.get(f"{base}/voice-notes/{response.json()['noteId']}").json()


def test_a_whatsapp_message_fills_the_checklist_like_a_voice_note(tmp_path, monkeypatch):
    make, _llm, calls = fixtures(tmp_path, monkeypatch)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        note = finish(client, api, base, send(client, base, maxUsd=0.1, submissionId="sub-1"))
        assert note["status"] == "applied", note
        assert note["channel"] == "whatsapp" and note["file"] == f"whatsapp-{note['noteId']}.txt"
        assert calls == ["roles", "meeting", "voice_note"]  # no speech-to-text
        pitch = client.get(base + "/result").json()["filled"]["items"]["roof-pitch"]
        assert any(e["type"] == "voice_note" and e.get("file") == note["file"] and e["quote"] in MESSAGE
                   for e in pitch["evidence"]), pitch
        assert "roof-pitch" in note["delta"]["changedItemIds"]
        again = send(client, base, channel="email", maxUsd=0.1)
        assert again.json()["noteId"] == note["noteId"] and calls == ["roles", "meeting", "voice_note"]

    restarted = make()  # replayed from the saved evidence after a restart, no model call
    with TestClient(restarted) as client:
        client.get(base)
        restarted.state.visits.wait("house-a", timeout=10)
        pitch = client.get(base + "/result").json()["filled"]["items"]["roof-pitch"]
        assert any(e.get("file") == note["file"] for e in pitch["evidence"]), pitch
        assert calls == ["roles", "meeting", "voice_note"]


def test_a_message_with_no_spend_and_no_cache_is_kept_but_not_analysed(tmp_path, monkeypatch):
    make, _llm, calls = fixtures(tmp_path, monkeypatch)
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        note = finish(client, api, base, send(client, base, maxUsd=0))
        assert note["status"] == "not_analysed" and note["reason"], note
        assert calls == ["roles", "meeting"]
        assert client.get(f"{base}/voice-notes/{note['noteId']}/transcript").json()["segments"][0]["text"] == MESSAGE


def test_no_max_usd_spends_nothing_even_when_the_server_allows_spending(tmp_path, monkeypatch):
    """Review of PR #140: a forwarded message must not buy an analysis nobody asked for; a retry with maxUsd does."""
    make, _llm, calls = fixtures(tmp_path, monkeypatch)  # the server allows $0.10 per note
    api = make()
    with TestClient(api) as client:
        base = new_visit(client)
        note = finish(client, api, base, send(client, base))
        assert note["status"] == "not_analysed" and calls == ["roles", "meeting"], note
        retry = client.post(f"{base}/voice-notes/{note['noteId']}/retry", json={"maxUsd": 0.1})
        assert finish(client, api, base, retry)["status"] == "applied"
        assert calls == ["roles", "meeting", "voice_note"]


def test_bad_messages_are_refused(tmp_path, monkeypatch):
    make, _llm, _calls = fixtures(tmp_path, monkeypatch)
    with TestClient(make()) as client:
        base = new_visit(client)
        assert send(client, base, channel="sms").status_code == 422
        assert send(client, base, text="").status_code == 422
        assert send(client, base, text="   ").status_code == 422
        assert send(client, base, maxUsd=5).status_code in (403, 422)
        assert client.post("/api/visits/nope/text-notes", json={"channel": "email", "text": "x"}).status_code == 404
