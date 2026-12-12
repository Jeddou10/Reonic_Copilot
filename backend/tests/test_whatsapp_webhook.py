import hashlib
import hmac
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from copilot.api.whatsapp import (
    ANALYSIS_ERROR,
    MEDIA_DOWNLOAD_ERROR,
    WEBHOOK_LIMIT,
    WEBHOOK_PATH,
    whatsapp_router,
)

SETTINGS = SimpleNamespace(
    whatsapp_access_token="fake-token",
    whatsapp_phone_number_id="123456789",
    whatsapp_verify_token="fake-verify",
    whatsapp_app_secret="fake-secret",
    whatsapp_api_version="v123.0",
    whatsapp_business_number="+15551234567",
)
SENDER = "15551234599"
MEDIA_ID = "90800022"


class Store:
    def __init__(self):
        self.messages = {}
        self.files = {}
        self.failures = {}

    def receive_whatsapp(self, message_id, sender, kind, *, text=None, media_id=None):
        if message_id in self.messages:
            return None, None
        self.messages[message_id] = (sender, kind, text, media_id)
        if text == "Start visit example-token":
            return None, "Visit connected."
        return message_id, None

    def save_media(self, submission_id, filename, data):
        self.files[submission_id] = (filename, data)

    def fail(self, submission_id, reason):
        self.failures[submission_id] = reason


def _client(store, handler, process, settings=SETTINGS):
    app = FastAPI()
    app.include_router(whatsapp_router(settings, store, process, transport=httpx.MockTransport(handler)))
    return TestClient(app)


def _notification(*messages, phone_id=SETTINGS.whatsapp_phone_number_id):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{
        "field": "messages",
        "value": {"messaging_product": "whatsapp", "metadata": {"phone_number_id": phone_id},
                  "messages": messages},
    }]}]}


def _text(body, message_id="wamid.text"):
    return {"from": SENDER, "id": message_id, "type": "text", "text": {"body": body}}


def _signed_post(client, body, *, secret=SETTINGS.whatsapp_app_secret):
    encoded = json.dumps(body).encode() if not isinstance(body, bytes) else body
    digest = hmac.new(secret.encode(), encoded, hashlib.sha256).hexdigest()
    return client.post(WEBHOOK_PATH, content=encoded, headers={"X-Hub-Signature-256": f"sha256={digest}"})


def _unexpected(_value):
    pytest.fail("unexpected model or HTTP call")


def test_webhook_verification_and_signature_before_json():
    store = Store()
    client = _client(store, _unexpected, _unexpected)
    values = {"hub.mode": "subscribe", "hub.challenge": "000123", "hub.verify_token": SETTINGS.whatsapp_verify_token}
    response = client.get(WEBHOOK_PATH, params=values)
    assert response.status_code == 200 and response.text == "000123"
    values["hub.verify_token"] = "wrong-token"
    assert client.get(WEBHOOK_PATH, params=values).status_code == 403
    assert client.post(WEBHOOK_PATH, content=b"malformed").status_code == 403
    assert _signed_post(client, b"malformed", secret="wrong-secret").status_code == 403
    assert _signed_post(client, b"malformed").status_code == 400
    assert _signed_post(client, b"x" * (WEBHOOK_LIMIT + 1)).status_code == 413
    assert _signed_post(client, _notification(_text("Note"), phone_id="111111")).status_code == 200
    assert store.messages == {}


def test_link_and_text_are_deduplicated_and_stored_before_processing():
    store, replies = Store(), []

    def handler(request):
        assert request.url == "https://graph.facebook.com/v123.0/123456789/messages"
        assert request.headers["Authorization"] == "Bearer fake-token"
        reply = json.loads(request.content)
        assert reply["to"] == SENDER
        replies.append(reply["text"]["body"])
        return httpx.Response(200)

    def process(submission_id):
        assert store.messages[submission_id] == (SENDER, "text", "The heat pump is indoors.", None)
        return "Received your note."

    client = _client(store, handler, process)
    event = _notification(_text("Start visit example-token", "wamid.link"), _text("The heat pump is indoors."))
    assert _signed_post(client, event).status_code == 200
    assert _signed_post(client, event).status_code == 200
    assert list(store.messages) == ["wamid.link", "wamid.text"]
    assert replies == ["Visit connected.", "Received your note."]


@pytest.mark.parametrize(("media_type", "kind", "mime", "suffix"), [
    ("image", "image", "image/jpeg", ".jpg"),
    ("audio", "voice", "audio/ogg; codecs=opus", ".ogg"),
    ("document", "voice", "audio/mp4", ".m4a"),
])
def test_media_is_retrieved_using_the_number_and_saved_before_processing(media_type, kind, mime, suffix):
    store, requests = Store(), []
    original = b"original media bytes"

    def handler(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer fake-token"
        if len(requests) == 1:
            assert request.url == f"https://graph.facebook.com/v123.0/{MEDIA_ID}?phone_number_id=123456789"
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/whatsapp_business/attachments",
                                             "mime_type": mime, "file_size": len(original)})
        if len(requests) == 2:
            assert request.url.host == "lookaside.fbsbx.com"
            return httpx.Response(200, content=original)
        assert request.method == "POST"
        return httpx.Response(200)

    def process(submission_id):
        assert store.messages[submission_id] == (SENDER, kind, None, MEDIA_ID)
        assert store.files[submission_id] == (f"whatsapp-{MEDIA_ID}{suffix}", original)
        return "Media received."

    client = _client(store, handler, process)
    message = {"from": SENDER, "id": "wamid.media", "type": media_type,
               media_type: {"id": MEDIA_ID, "mime_type": mime}}
    assert _signed_post(client, _notification(message)).status_code == 200
    assert len(requests) == 3


@pytest.mark.parametrize("reason", ["unexpected_host", "redirect", "analysis"])
def test_failures_preserve_the_submission_and_reply(reason):
    store, replies = Store(), []

    def handler(request):
        if request.method == "POST":
            replies.append(json.loads(request.content)["text"]["body"])
            return httpx.Response(200)
        if request.url.host == "graph.facebook.com":
            host = "example.com" if reason == "unexpected_host" else "lookaside.fbsbx.com"
            return httpx.Response(200, json={"url": f"https://{host}/attachment", "mime_type": "image/jpeg"})
        if request.url.host != "lookaside.fbsbx.com":
            pytest.fail("the media request followed a URL outside of the Meta allowlist")
        return httpx.Response(302, headers={"Location": "https://example.com/attempt"})

    def process(submission_id):
        assert reason == "analysis" and submission_id == "wamid.text"
        raise RuntimeError("fake processing failure")

    client = _client(store, handler, process)
    message = (_text("original") if reason == "analysis"
               else {"from": SENDER, "id": "wamid.media", "type": "image", "image": {"id": MEDIA_ID}})
    assert _signed_post(client, _notification(message)).status_code == 200
    assert set(store.messages) == {message["id"]}
    assert set(store.failures) == {message["id"]}
    assert replies == [ANALYSIS_ERROR if reason == "analysis" else MEDIA_DOWNLOAD_ERROR]
