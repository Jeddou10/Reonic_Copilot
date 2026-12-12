"""Website intake and analysis for both submission channels."""
from __future__ import annotations

import json
import logging
import re
import secrets
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Cookie, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from copilot.api.submissions import ANALYSIS_FAILED, UNASSIGNED, InvalidSubmission, Submissions
from copilot.api.whatsapp import whatsapp_enabled
from copilot.config import Settings, lowered
from copilot.llm import LLM, CostLog, load_prompt
from copilot.transcript.voice_notes import transcribe_voice_note

LOG = logging.getLogger(__name__)
COOKIE = "reonic_input"
COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
PAGE_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,80}")
OwnerCookie = Annotated[str | None, Cookie(alias=COOKIE)]
FOLLOW_UPS = {
    "equipment_photo": "Please send a photo of the equipment.",
    "label_photo": "Please send a closer photo of the equipment label.",
    "closer_photo": "Please send a closer photo.",
}


class ExtractedInformation(BaseModel):
    label: str
    value: str
    evidence: str


class ProfileIn(BaseModel):
    """What the website knows about a visit, so an email can be matched to it."""
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(default="", max_length=300)


class AssignIn(BaseModel):
    # Same visit ids as the website proxy and the board (email-inbox.js): lowercase, digits, hyphens.
    page: str = Field(pattern=r"^[a-z0-9-]{1,80}$")


class SubmissionDraft(BaseModel):
    extracted_information: list[ExtractedInformation]
    follow_up: Literal["equipment_photo", "label_photo", "closer_photo"] | None


def text_observations(text: str, entries: list[ExtractedInformation]) -> list[ExtractedInformation]:
    # Retain surrounding text, including hedges, negation, and corrections after the cited substring.
    return [entry.model_copy(update={"evidence": text}) for entry in entries[:5]
            if entry.value and entry.evidence and entry.value in entry.evidence and entry.evidence in text]


class SubmissionProcessor:
    def __init__(self, store: Submissions, settings: Settings, *, offline: bool = False):
        self.store = store
        self.settings = settings
        self.offline = offline
        self.lock = Lock()

    def llm(self) -> LLM:
        cfg = self.settings
        spent = CostLog(cfg.copilot_cache_dir / "cost_log.jsonl").total_usd()
        overrides = {
            "copilot_stt_model": cfg.openai_transcription_model or cfg.copilot_stt_model,
            "copilot_machine_budget_usd": cfg.copilot_machine_budget_usd if cfg.copilot_input_max_usd is None
            else lowered(cfg.copilot_machine_budget_usd, spent + cfg.copilot_input_max_usd),
            "copilot_tracing": False,
        }
        if cfg.openai_model:
            for setting in ("copilot_text", "copilot_vision_strong"):
                overrides[f"{setting}_model"] = cfg.openai_model
                overrides[f"{setting}_price_in_per_m"] = cfg.copilot_input_price_in_per_m
                overrides[f"{setting}_price_out_per_m"] = cfg.copilot_input_price_out_per_m
            overrides["copilot_vision_strong_reasoning_effort"] = None
        return LLM(cfg.model_copy(update=overrides))

    def __call__(self, submission: str) -> str:
        with self.lock:
            if not self.store.start(submission):
                return ANALYSIS_FAILED
            try:
                return self.analyze(submission)
            except Exception as exc:  # noqa: BLE001 - a provider or decoder failure must leave the original available
                # Provider exception text can contain private payload details.
                LOG.warning("Submission analysis failed (%s): %s", submission, type(exc).__name__)
                self.store.fail(submission, "Automatic analysis failed. The original is available.")
                return ANALYSIS_FAILED

    def analyze(self, submission: str) -> str:
        if self.offline:
            raise RuntimeError("Submission model calls are disabled in offline mode")
        row = self.store.get(submission)
        path = self.store.media_path(row)
        llm = self.llm()
        prompt = load_prompt(Path(__file__).with_name("prompts") / "submission.md")
        text = row["text"]
        if row["type"] == "voice":
            transcript = transcribe_voice_note(path, llm=llm)
            text = transcript.segments[0].text
            self.store.save_transcript(submission, text)
        if row["type"] == "image":
            result = llm.vision_json(stage="submission", prompt=prompt, image_path=path,
                                     schema=SubmissionDraft, strong=True, long_side=1024, max_output_tokens=900)
        else:
            result = llm.text_json(stage="submission", prompt=prompt, payload={"submission": text},
                                   schema=SubmissionDraft, max_output_tokens=900)
        draft = result.parsed
        if row["type"] == "image":
            entries = [entry for entry in draft.extracted_information[:5] if entry.value.strip() and entry.evidence.strip()]
            summary = f"Unverified photo observation: {entries[0].value}. Visible cue: {entries[0].evidence}" if entries else None
        else:
            entries = text_observations(text, draft.extracted_information)
            # Long notes are visible in full on the website. A short reply should not quote a fragment as a fact.
            summary = f"Submitted: “{text}”" if entries and len(text) <= 400 else None
        follow_up = FOLLOW_UPS.get(draft.follow_up)
        self.store.finish(submission, json.dumps({
            "summary": summary, "extracted_information": [entry.model_dump() for entry in entries],
            "follow_up_message": follow_up,
        }, ensure_ascii=False))
        fallback = {"text": "Note received.", "image": "Photo received.", "voice": "Voice note received."}[row["type"]]
        reply = summary if summary and len(summary) <= 550 else fallback
        return " ".join(part for part in (reply, follow_up) if part)


def input_router(store: Submissions, config: Settings, process: Callable[[str], str]) -> APIRouter:
    router = APIRouter(prefix="/api/input")

    def owner(page: str, token: str | None) -> str:
        # The unassigned emails are listed only through /email/unassigned, never as a visit page.
        if not PAGE_PATTERN.fullmatch(page) or page == UNASSIGNED:
            raise HTTPException(404, "Visit not found.")
        if not token or not COOKIE_PATTERN.fullmatch(token):
            raise HTTPException(401, "Start a website session to access visit submissions.")
        return token

    @router.post("/session", status_code=204)
    def start_session(response: Response, token: OwnerCookie = None) -> None:
        if not token or not COOKIE_PATTERN.fullmatch(token):
            response.set_cookie(COOKIE, secrets.token_urlsafe(32), httponly=True, samesite="strict",
                                path="/api/input", max_age=365 * 24 * 3600)
        response.headers["Cache-Control"] = "no-store"

    @router.get("/visits/{page_id}/submissions")
    def list_submissions(page_id: str, response: Response, token: OwnerCookie = None) -> dict:
        response.headers["Cache-Control"] = "no-store"
        submissions = []
        for row in store.list(owner(page_id, token), page_id):
            analysis = json.loads(row["analysis"]) if row["analysis"] else {}
            item = {key: row[key] for key in ("id", "channel", "type", "text", "filename", "transcript",
                                              "status", "created_at", "error")}
            item["summary"] = analysis.get("summary")
            item["extracted_information"] = analysis.get("extracted_information", [])
            item["follow_up_message"] = analysis.get("follow_up_message")
            item["media_url"] = (
                f"/api/input/visits/{page_id}/submissions/{row['id']}/media" if row["extension"] else None
            )
            submissions.append(item)
        return {"submissions": submissions, "whatsapp_enabled": whatsapp_enabled(config)}

    @router.post("/visits/{page_id}/submissions", status_code=202)
    def add_submission(page_id: str, tasks: BackgroundTasks, token: OwnerCookie = None,
                       text: Annotated[str | None, Form()] = None,
                       file: Annotated[UploadFile | None, File()] = None) -> dict:
        session = owner(page_id, token)
        if (file is None) == (text is None):
            raise HTTPException(422, "Send one note or one file at a time.")
        data = file.file.read(store.max_bytes + 1) if file else None
        if data is not None and len(data) > store.max_bytes:
            raise HTTPException(413, "File exceeds the upload limit.")
        try:
            submission = store.add_website(session, page_id, text=text, filename=file.filename if file else None,
                                           data=data)
        except InvalidSubmission as exc:
            raise HTTPException(422, str(exc)) from exc
        tasks.add_task(process, submission)
        return {"id": submission, "status": "uploaded"}

    @router.post("/visits/{page_id}/link")
    def link_visit(page_id: str, response: Response, token: OwnerCookie = None) -> dict:
        session = owner(page_id, token)
        if not whatsapp_enabled(config):
            raise HTTPException(503, "WhatsApp is not configured.")
        link, expires = store.issue_link(session, page_id)
        number = config.whatsapp_business_number.lstrip("+")
        response.headers["Cache-Control"] = "no-store"
        return {"url": f"https://wa.me/{number}?text={quote(f'Start visit {link}')}",
                "expires_at": expires}

    @router.api_route("/visits/{page_id}/submissions/{submission}/media", methods=["GET", "HEAD"])
    def original_media(page_id: str, submission: str, token: OwnerCookie = None) -> FileResponse:
        row = store.private_media(owner(page_id, token), page_id, submission)
        path = store.media_path(row) if row else None
        if not path or not path.is_file():
            raise HTTPException(404, "File not found.")
        return FileResponse(path, media_type=row["mime"],
                            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @router.post("/visits/{page_id}/profile", status_code=204)
    def save_profile(page_id: str, profile: ProfileIn, token: OwnerCookie = None) -> None:
        owner(page_id, token)
        store.save_profile(page_id, profile.name.strip(), profile.address.strip())

    @router.get("/email/unassigned")
    def unassigned_emails(response: Response, token: OwnerCookie = None) -> dict:
        if not token or not COOKIE_PATTERN.fullmatch(token):
            raise HTTPException(401, "Start a website session first.")
        response.headers["Cache-Control"] = "no-store"
        enabled = bool(config.email_imap_user and config.email_imap_password)
        return {"enabled": enabled, "emails": store.unassigned_emails() if enabled else []}

    @router.post("/email/{email_id}/assign")
    def assign_email(email_id: str, body: AssignIn, token: OwnerCookie = None) -> dict:
        owner(body.page, token)
        if not re.fullmatch(r"[0-9a-f]{32}", email_id) or not (moved := store.assign_email(email_id, body.page)):
            raise HTTPException(404, "That email is no longer waiting for a visit.")
        return {"moved": moved, "page": body.page}

    return router
