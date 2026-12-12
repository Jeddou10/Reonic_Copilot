"""Website intake and analysis for both submission channels."""
from __future__ import annotations

import json
import logging
import re
import secrets
from pathlib import Path
from threading import Lock
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Cookie, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from copilot.api.submissions import ANALYSIS_FAILED, InvalidSubmission, Submissions
from copilot.api.whatsapp import whatsapp_enabled
from copilot.config import Settings
from copilot.llm import LLM, CostLog, load_prompt
from copilot.transcript.voice_notes import transcribe_voice_note

LOG = logging.getLogger(__name__)
COOKIE = "reonic_input"
COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
PAGE_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,80}")
OwnerCookie = Annotated[str | None, Cookie(alias=COOKIE)]


class ExtractedInformation(BaseModel):
    label: str
    value: str
    evidence: str


class SubmissionAnalysis(BaseModel):
    summary: str | None
    extracted_information: list[ExtractedInformation]
    follow_up_message: str | None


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
            "copilot_machine_budget_usd": min(cfg.copilot_machine_budget_usd, spent + cfg.copilot_input_max_usd),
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
                                     schema=SubmissionAnalysis, strong=True, long_side=1024, max_output_tokens=900)
        else:
            result = llm.text_json(stage="submission", prompt=prompt, payload={"submission": text},
                                   schema=SubmissionAnalysis, max_output_tokens=900)
        analysis = result.parsed
        if row["type"] != "image":
            analysis.extracted_information = [
                entry for entry in analysis.extracted_information
                if entry.value and entry.evidence and entry.value in entry.evidence and entry.evidence in text
            ]
            quotes = list(dict.fromkeys(entry.evidence for entry in analysis.extracted_information))
            analysis.summary = " ".join(f"“{quote}”" for quote in quotes[:2]) or None
        self.store.finish(submission, analysis.model_dump_json())
        fallback = {"text": "Note received.", "image": "Photo received.", "voice": "Voice note received."}[row["type"]]
        reply = " ".join(part for part in (analysis.summary or fallback, analysis.follow_up_message) if part)
        return reply[:700]


def input_router(store: Submissions, config: Settings, process) -> APIRouter:
    router = APIRouter(prefix="/api/input")

    def owner(page: str, token: str | None) -> str:
        if not PAGE_PATTERN.fullmatch(page):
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

    return router
