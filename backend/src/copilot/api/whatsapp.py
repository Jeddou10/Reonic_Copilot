"""Verify WhatsApp Cloud API notifications and bridge them to visit submissions."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

import httpx
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, Response

from copilot.config import Settings

log = logging.getLogger(__name__)

WEBHOOK_PATH = "/api/whatsapp/webhook"
WEBHOOK_LIMIT = 1024 * 1024
MEDIA_LIMITS = {"image": 5 * 1024 * 1024, "voice": 16 * 1024 * 1024}
MEDIA_SUFFIXES = {
    "image": {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"},
    "voice": {"audio/ogg": ".ogg", "application/ogg": ".ogg", "audio/mp4": ".m4a",
              "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/webm": ".webm"},
}
MEDIA_DOWNLOAD_ERROR = "Your attachment could not be downloaded or opened. Please send it again."
ANALYSIS_ERROR = "Your submission was uploaded, but automatic analysis failed."

Kind = Literal["text", "image", "voice"]


class WhatsAppStore(Protocol):
    def receive_whatsapp(self, message_id: str, sender: str, kind: Kind, *, text: str | None = None,
                         media_id: str | None = None) -> tuple[str | None, str | None]: ...

    def save_media(self, submission_id: str, filename: str, data: bytes) -> None: ...

    def fail(self, submission_id: str, reason: str) -> None: ...


@dataclass(frozen=True)
class IncomingMessage:
    message_id: str
    sender: str
    kind: Kind
    text: str | None = None
    media_id: str | None = None


def whatsapp_enabled(settings: Settings) -> bool:
    return bool(
        settings.whatsapp_access_token and settings.whatsapp_verify_token and settings.whatsapp_app_secret
        and re.fullmatch(r"[0-9]{1,32}", settings.whatsapp_phone_number_id)
        and re.fullmatch(r"v[0-9]+\.[0-9]+", settings.whatsapp_api_version)
        and re.fullmatch(r"\+?[0-9]{7,15}", settings.whatsapp_business_number)
    )


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _objects(value: object) -> Iterator[dict]:
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def _messages(payload: dict, phone_number_id: str) -> Iterator[IncomingMessage]:
    if payload.get("object") != "whatsapp_business_account":
        return
    for entry in _objects(payload.get("entry")):
        for change in _objects(entry.get("changes")):
            data = _object(change.get("value"))
            if (change.get("field") != "messages" or data.get("messaging_product") != "whatsapp"
                    or _object(data.get("metadata")).get("phone_number_id") != phone_number_id):
                continue
            for record in _objects(data.get("messages")):
                message_id, sender, message_type = record.get("id"), record.get("from"), record.get("type")
                if (not isinstance(message_id, str) or not re.fullmatch(r"wamid\.[A-Za-z0-9+/=_-]{1,400}", message_id)
                        or not isinstance(sender, str) or not re.fullmatch(r"[0-9]{7,15}", sender)):
                    continue
                if message_type == "text":
                    body = _object(record.get("text")).get("body")
                    if isinstance(body, str) and body.strip() and len(body) <= 4096:
                        yield IncomingMessage(message_id, sender, "text", text=body)
                elif message_type in ("image", "audio", "document"):
                    media = _object(record.get(message_type))
                    media_id, caption = media.get("id"), media.get("caption")
                    kind: Kind = "image" if message_type == "image" else "voice"
                    if message_type == "document":
                        declared = str(media.get("mime_type", "")).split(";", maxsplit=1)[0].strip().lower()
                        if declared in MEDIA_SUFFIXES["image"]:
                            kind = "image"
                        elif declared not in MEDIA_SUFFIXES["voice"]:
                            continue
                    if isinstance(media_id, str) and re.fullmatch(r"[0-9]{1,32}", media_id):
                        text = caption if isinstance(caption, str) and len(caption) <= 4096 else None
                        yield IncomingMessage(message_id, sender, kind, text=text, media_id=media_id)


async def _signed_body(request: Request, signature: str | None, app_secret: str) -> bytes:
    if signature is None or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature):
        raise HTTPException(403, "invalid webhook signature")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > WEBHOOK_LIMIT:
            raise HTTPException(413, "webhook body too large")
        body.extend(chunk)
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.removeprefix("sha256="), expected):
        raise HTTPException(403, "invalid webhook signature")
    return bytes(body)


class MetaWhatsApp:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None):
        self.graph = f"https://graph.facebook.com/{settings.whatsapp_api_version}"
        self.phone_number_id = settings.whatsapp_phone_number_id
        self.headers = {"Authorization": f"Bearer {settings.whatsapp_access_token}"}
        self.transport = transport

    def download(self, media_id: str, kind: Kind) -> tuple[str, bytes]:
        with httpx.Client(headers=self.headers, transport=self.transport, timeout=15, trust_env=False) as client:
            metadata = client.get(f"{self.graph}/{media_id}", params={"phone_number_id": self.phone_number_id})
            metadata.raise_for_status()
            info = _object(metadata.json())
            limit = MEDIA_LIMITS[kind]
            size = info.get("file_size")
            if isinstance(size, int) and not 0 < size <= limit:
                raise ValueError("invalid WhatsApp media size")
            mime = str(info.get("mime_type", "")).split(";", maxsplit=1)[0].strip().lower()
            suffix = MEDIA_SUFFIXES[kind].get(mime)
            if suffix is None:
                raise ValueError("unsupported WhatsApp media type")
            url = httpx.URL(str(info.get("url", "")))
            if (url.scheme != "https" or url.host != "lookaside.fbsbx.com" or url.port not in (443, None)
                    or url.userinfo):
                raise ValueError("unexpected WhatsApp media URL")
            data = bytearray()
            with client.stream("GET", url, follow_redirects=False) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes(chunk_size=64 * 1024):
                    if len(data) + len(chunk) > limit:
                        raise ValueError("WhatsApp media is too large")
                    data.extend(chunk)
            if not data or (isinstance(size, int) and len(data) != size):
                raise ValueError("incomplete WhatsApp media")
        return f"whatsapp-{media_id}{suffix}", bytes(data)

    def reply(self, sender: str, message: str) -> None:
        with httpx.Client(headers=self.headers, transport=self.transport, timeout=10, trust_env=False) as client:
            response = client.post(f"{self.graph}/{self.phone_number_id}/messages", json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": sender,
                "type": "text",
                "text": {"body": message, "preview_url": False},
            })
            response.raise_for_status()


def whatsapp_router(settings: Settings, store: WhatsAppStore, process: Callable[[str], str], *,
                    transport: httpx.BaseTransport | None = None) -> APIRouter:
    router = APIRouter()
    meta = MetaWhatsApp(settings, transport)

    def reply(sender: str, text: str) -> None:
        try:
            meta.reply(sender, text)
        except httpx.HTTPError as error:
            # Meta's own error code and message say why (for example 131030: recipient not in the
            # test number's allowed list). They never contain the token or the message text.
            detail = ""
            if isinstance(error, httpx.HTTPStatusError):
                try:
                    meta_error = error.response.json().get("error", {})
                    detail = f": Meta error {meta_error.get('code')} {meta_error.get('message', '')}".rstrip()
                except ValueError:
                    detail = f": HTTP {error.response.status_code}"
            log.warning("WhatsApp reply failed (%s)%s", type(error).__name__, detail)

    def fail(submission_id: str, reason: str) -> None:
        try:
            store.fail(submission_id, reason)
        except (OSError, sqlite3.Error) as error:
            log.warning("WhatsApp failure status could not be saved (%s)", type(error).__name__)

    def process_submission(message: IncomingMessage, submission_id: str) -> None:
        if message.media_id is not None:
            try:
                filename, data = meta.download(message.media_id, message.kind)
                store.save_media(submission_id, filename, data)
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, OSError, sqlite3.Error) as error:
                log.warning("WhatsApp media could not be saved (%s)", type(error).__name__)
                fail(submission_id, "WhatsApp media could not be downloaded or opened.")
                reply(message.sender, MEDIA_DOWNLOAD_ERROR)
                return
        try:
            message_text = process(submission_id)
        except Exception as error:  # noqa: BLE001 - prevent a worker failure from skipping later messages in the batch
            log.warning("WhatsApp analysis failed (%s)", type(error).__name__)
            fail(submission_id, "Automatic analysis failed.")
            message_text = ANALYSIS_ERROR
        reply(message.sender, message_text)

    @router.get(WEBHOOK_PATH, response_class=PlainTextResponse)
    def verify(mode: Annotated[str | None, Query(alias="hub.mode")] = None,
               challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
               verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None) -> str:
        if not whatsapp_enabled(settings):
            raise HTTPException(503, "WhatsApp is unavailable")
        if (mode != "subscribe" or challenge is None or not re.fullmatch(r"[0-9]{1,64}", challenge)
                or verify_token is None
                or not hmac.compare_digest(verify_token.encode(), settings.whatsapp_verify_token.encode())):
            raise HTTPException(403, "webhook verification failed")
        return challenge

    @router.post(WEBHOOK_PATH)
    async def receive(request: Request, background_tasks: BackgroundTasks,
                      signature: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None) -> Response:
        if not whatsapp_enabled(settings):
            raise HTTPException(503, "WhatsApp is unavailable")
        body = await _signed_body(request, signature, settings.whatsapp_app_secret)
        try:
            payload = json.loads(body)
        except (ValueError, RecursionError):
            raise HTTPException(400, "invalid webhook JSON") from None
        if not isinstance(payload, dict):
            raise HTTPException(400, "invalid webhook object")

        for message in _messages(payload, settings.whatsapp_phone_number_id):
            try:
                submission_id, prompt = await run_in_threadpool(
                    store.receive_whatsapp, message.message_id, message.sender, message.kind,
                    text=message.text, media_id=message.media_id,
                )
            except (OSError, sqlite3.Error) as error:
                # Let Meta retry this batch. Already recorded messages remain deduplicated.
                log.warning("WhatsApp webhook could not store a message (%s)", type(error).__name__)
                return Response(status_code=503, background=background_tasks)
            if submission_id is not None:
                background_tasks.add_task(process_submission, message, submission_id)
            elif prompt is not None:
                background_tasks.add_task(reply, message.sender, prompt)
        return Response(status_code=200, background=background_tasks)

    return router
