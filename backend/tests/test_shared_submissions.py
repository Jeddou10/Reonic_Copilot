from __future__ import annotations

import hashlib
import hmac
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import av
import httpx
import jsonschema
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from copilot.api.input_routes import SubmissionDraft, SubmissionProcessor, input_router
from copilot.api.submissions import ANALYSIS_FAILED, CONNECTED, INVALID_LINK, UNLINKED, Submissions
from copilot.api.whatsapp import whatsapp_router
from copilot.config import Settings

VISIT = "/api/input/visits/becker"
WEBHOOK = "/api/whatsapp/webhook"


@pytest.fixture
def intake(tmp_path):
    settings = Settings(
        _env_file=None, whatsapp_access_token="fake-token", whatsapp_phone_number_id="123",
        whatsapp_business_number="491234567890", whatsapp_verify_token="demo-verify",
        whatsapp_app_secret="fake-secret", whatsapp_api_version="v24.0",
        openai_api_key="", copilot_cache_dir=tmp_path / "llm-cache", copilot_input_max_usd=0,
    )
    store = Submissions(tmp_path)
    outgoing = []
    processor = SubmissionProcessor(store, settings)
    app = FastAPI()

    def graph(request):
        outgoing.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "reply"}]})

    app.include_router(input_router(store, settings, processor))
    app.include_router(whatsapp_router(settings, store, processor, transport=httpx.MockTransport(graph)))
    return TestClient(app), store, processor, settings, outgoing


def send(client, cfg, message_id, text, sender="491611111111"):
    data = {"object": "whatsapp_business_account", "entry": [{"changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp",
                                     "metadata": {"phone_number_id": cfg.whatsapp_phone_number_id}, "messages": [
            {"id": f"wamid.{message_id}", "from": sender, "type": "text", "text": {"body": text}},
        ]},
    }]}]}
    body = json.dumps(data).encode()
    signature = hmac.new(cfg.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    assert client.post(WEBHOOK, content=body, headers={"X-Hub-Signature-256": f"sha256={signature}"}).status_code == 200


def begin(client):
    assert client.post("/api/input/session").status_code == 204
    response = client.post(f"{VISIT}/link")
    assert response.status_code == 200
    return parse_qs(urlparse(response.json()["url"]).query)["text"][0]


def test_link_and_website_have_one_durable_feed(intake, monkeypatch):
    client, store, processor, config, outgoing = intake
    command = begin(client)

    def analyze(**kwargs):
        text = kwargs["payload"]["submission"]
        return SimpleNamespace(parsed=SubmissionDraft.model_validate({
            "extracted_information": [
                {"label": "Location", "value": "basement", "evidence": "heating in the basement"},
                {"label": "Year", "value": "2021", "evidence": "installed in 2021"},
            ],
            "follow_up": "equipment_photo",
        })) if "basement" in text else SimpleNamespace(parsed=SubmissionDraft(
            extracted_information=[], follow_up=None,
        ))

    monkeypatch.setattr(processor.__class__, "llm", lambda self: SimpleNamespace(text_json=analyze))
    send(client, config, "no-link", "Hello")
    send(client, config, "link", command)
    send(client, config, "used", command, sender="491622222222")
    assert client.post(f"{VISIT}/submissions", data={"text": "The cellar is accessible."}).status_code == 202
    send(client, config, "note", "There is heating in the basement.")
    send(client, config, "note", "Ignored retry")
    assert [row["text"]["body"] for row in outgoing] == [
        UNLINKED, CONNECTED, INVALID_LINK, "Submitted: “There is heating in the basement.” Please send a photo of the equipment.",
    ]
    feed = client.get(f"{VISIT}/submissions").json()
    schema_file = Path(__file__).resolve().parents[2] / "contracts" / "site_submission.schema.json"
    jsonschema.validate(feed, json.loads(schema_file.read_text(encoding="utf-8")))
    items = feed["submissions"]
    assert [item["channel"] for item in items] == ["website", "whatsapp"]
    assert items[1]["summary"] == "Submitted: “There is heating in the basement.”"
    assert [item["value"] for item in items[1]["extracted_information"]] == ["basement"]
    assert items[1]["extracted_information"][0]["evidence"] == "There is heating in the basement."
    reopened = Submissions(store.root)
    assert len(reopened.list(client.cookies["reonic_input"], "becker")) == 2
    assert reopened.receive_whatsapp("wamid.note", "491611111111", "text", text="Retry") == (None, None)


def test_original_image_is_saved_before_analysis_and_private(intake, monkeypatch):
    client, store, processor, _, _ = intake
    begin(client)
    original = BytesIO()
    Image.new("RGB", (4, 4), "orange").save(original, "PNG")
    observed = []

    def fail(_self, submission):
        row = store.get(submission)
        observed.append((row["status"], store.media_path(row).read_bytes()))
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(processor.__class__, "analyze", fail)
    posted = client.post(f"{VISIT}/submissions", files={"file": ("sample.png", original.getvalue(), "image/png")})
    assert posted.status_code == 202
    assert observed == [("processing", original.getvalue())]
    item = client.get(f"{VISIT}/submissions").json()["submissions"][0]
    assert item["status"] == "failed"
    assert client.get(item["media_url"]).content == original.getvalue()
    assert client.get(item["media_url"].replace("becker", "fischer")).status_code == 404
    stranger = TestClient(client.app)
    assert stranger.get(item["media_url"]).status_code == 401
    stranger.post("/api/input/session")
    assert stranger.get(item["media_url"]).status_code == 404
    assert client.post(f"{VISIT}/submissions", files={"file": ("fake.jpg", b"text", "image/jpeg")}).status_code == 422


def test_voice_transcript_survives_summary_failure(intake, monkeypatch):
    client, store, processor, _, _ = intake
    begin(client)
    recording = BytesIO()
    with av.open(recording, mode="w", format="ogg") as output:
        stream = output.add_stream("libopus", rate=48000)
        frame = av.AudioFrame(format="s16", layout="mono", samples=960)
        frame.sample_rate = 48000
        frame.planes[0].update(b"\x01\x02" * 960)
        for packet in stream.encode(frame) + stream.encode(None):
            output.mux(packet)
    sent = client.post(f"{VISIT}/submissions", files={"file": ("memo.ogg", recording.getvalue(), "audio/ogg")})
    assert sent.status_code == 202
    item_id = sent.json()["id"]
    file = client.get(f"{VISIT}/submissions/{item_id}/media", headers={"Range": "bytes=0-3"})
    assert file.status_code == 206 and file.content == b"OggS"
    voice, _ = store.receive_whatsapp("voice-2", "491611111111", "voice", media_id="test-audio")
    assert voice is None  # The website link has not been used yet.
    command = begin(client)
    assert store.receive_whatsapp("link", "491611111111", "text", text=command) == (None, CONNECTED)
    voice, _ = store.receive_whatsapp("voice-3", "491611111111", "voice", media_id="test-audio")
    store.save_media(voice, "memo.ogg", recording.getvalue())
    monkeypatch.setattr(processor.__class__, "llm", lambda self: object())
    monkeypatch.setattr("copilot.api.input_routes.transcribe_voice_note", lambda path, llm: SimpleNamespace(
        segments=[SimpleNamespace(text="There is a heat pump.")],
    ))
    assert processor(voice) == ANALYSIS_FAILED  # The fake LLM has no text analysis method.
    voice_item = client.get(f"{VISIT}/submissions").json()["submissions"][-1]
    assert (voice_item["status"], voice_item["transcript"], voice_item["channel"]) == (
        "failed", "There is a heat pump.", "whatsapp",
    )
