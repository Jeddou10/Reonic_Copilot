"""Request models and the JSON the API returns around a run: `run_summary` (what the UI polls) and `cost_safety`
(what a run spent, and what it did NOT analyse: spending off, a spend cap or the budget guard ran out). Built from `run.json` only, so a rebuilt
visit reports the same way as a fresh one."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from copilot.config import REPO_ROOT, settings, spend_limit


class RunIn(BaseModel):
    """Body of `POST /api/visits/{id}/run`. Both fields are optional; an empty body runs with the server's allowance."""
    model_config = ConfigDict(extra="forbid")

    maxUsd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """New spend this run may make; 0 = cached model answers only; omitted = the server's allowance
    (COPILOT_API_MAX_USD: open when unset, its cap when set, 0 when off)."""
    mode: Literal["offline", "model", "cascade"] | None = None
    """Default: the server's mode (cascade). An offline server ignores it."""


class EditIn(BaseModel):
    """Body of `PATCH /api/visits/{id}/items/{itemId}`: copilot.refine's Edit (the item id comes from the path).
    `value`: Radio `{"partIds": [one option id]}`, Checkbox `{"partIds": [...]}`, Freetext `{"text": ...}`, Image
    `{"slots": {partId: [file names of this visit]}}` (only the named slots change, `[]` empties one). `status`
    "not_applicable" needs no value. refine checks everything against the checklist and rejects with a reason."""
    model_config = ConfigDict(extra="forbid")

    author: str = Field(default="", max_length=80)
    value: dict | None = None
    status: str = "filled"
    note: str | None = Field(default=None, max_length=2000)
    maxUsd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """New spend this edit may make (a declined product reruns slot assignment); 0 = cached answers only; omitted =
    the server's allowance."""

    def edit_dict(self, item_id: str) -> dict:
        """The `Edit.from_dict` shape, as logged in edits.jsonl."""
        return {"itemId": item_id, "author": self.author, "value": self.value, "status": self.status,
                "note": self.note}


class NoteSpendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    maxUsd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """Omitted = the server's note allowance (no limit by default); 0 = cached answers only."""


class NoteDelta(BaseModel):
    changedItemIds: list[str]
    addedFlagIds: list[str]
    removedFlagIds: list[str]


class NoteStatus(BaseModel):
    noteId: str
    visitId: str
    file: str
    createdAt: str
    durationS: float
    status: Literal["queued", "transcribing", "analysing", "applied", "not_analysed", "failed"]
    reason: str | None = None
    delta: NoteDelta | None = None
    resultRevision: str | None = None
    newSpendUsd: float = 0.0
    hasTranscript: bool = False
    channel: Literal["whatsapp", "email"] | None = None
    """Set for a written note (a WhatsApp or email message); None for a recording."""


class TextNoteIn(BaseModel):
    """Body of `POST /api/visits/{id}/text-notes`: one WhatsApp or email message's text."""
    model_config = ConfigDict(extra="forbid")
    channel: Literal["whatsapp", "email"]
    text: str = Field(min_length=1, max_length=8000)
    submissionId: str | None = Field(default=None, max_length=200)
    """The intake submission it came from (website, WhatsApp or email inbox); informational."""
    maxUsd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """Most this note may spend; omitted = the server's note allowance, like a voice note."""


def budget() -> dict[str, float | None]:
    """This machine's spend so far (the LLM cost log) and the global cap every uncached call checks."""
    from copilot.llm import CostLog

    spent = CostLog(settings.copilot_cache_dir / "cost_log.jsonl").total_usd()
    return {"spentUsd": round(spent, 4),
            "limitUsd": spend_limit(settings)}  # None = no limit


def _stage(run: dict, name: str) -> dict:
    return next((s for s in run.get("stages", []) if s.get("stage") == name), {})


def cost_safety(run: dict, *, rebuilt: bool = False) -> dict[str, Any]:
    """New spend, calls, cache hits and what was refused (photos whose model call failed, photo facts not read, the
    transcript analysis incomplete, voice notes not transcribed), with `complete` and one human sentence. `rebuilt`:
    the result is the cache-only rebuild after a restart (its maxUsd 0 is not the server's spend switch)."""
    llm = run.get("llm") or {}
    photos = list((run.get("photos") or {}).get("modelFailed", []))
    facts = list((run.get("photoFacts") or {}).get("failed", []))
    talk = _stage(run, "transcript_facts")
    if talk.get("status") == "reused":  # a refined result: the transcript state of the pipeline run underneath
        talk = run.get("baseTranscriptStage") or {}
    transcript = (f"{talk.get('status')}: {talk.get('errors')} error(s)"
                  if talk.get("status") in ("partial", "skipped") and talk.get("errors") else None)
    notes = [r.get("file") for r in run.get("voiceNotes", []) if r.get("status") != "ready"]
    offline = run.get("mode") == "offline"
    max_usd = run.get("maxUsd")  # None: an open run (no per-run cap, only the budget guards)
    new_spend = llm.get("newSpendUsd", 0.0) or 0.0
    complete = not (offline or photos or facts or transcript or notes)
    if offline:
        message = "Offline run: no model was used, so photos were checked by code only and the talk was not analysed."
    elif complete:
        message = f"Complete: {llm.get('calls', 0)} model calls, {llm.get('cacheHits', 0)} from the cache, " \
                  f"new spend ${new_spend:.2f}."
    else:
        parts = [f"{len(photos)} photo(s)" if photos else "", f"facts of {len(facts)} photo(s)" if facts else "",
                 "the transcript" if transcript else "", f"{len(notes)} voice note(s)" if notes else ""]
        missing = run.get("modelNamesMissing") or []
        if missing:  # no model answer can be read, not even a cached one: spending is not the cause
            why = (f"the model names are not set ({', '.join(missing)} empty in .env), so no model answer could be "
                   "read, not even from the cache")
        elif max_usd == 0 and rebuilt:
            why = ("this is the cache-only rebuild after a restart (answers not in the cache are not asked again; "
                   "run the visit to fill them)")
        elif max_usd == 0:
            why = "spending is off (maxUsd 0)"
        elif (b := budget())["limitUsd"] is not None and b["spentUsd"] >= b["limitUsd"]:
            why = (f"the budget ran out (${b['spentUsd']:.2f} of ${b['limitUsd']:.2f} spent on this machine; "
                   "COPILOT_BUDGET_USD / COPILOT_MACHINE_BUDGET_USD)")
        elif max_usd is not None and new_spend >= max_usd:
            why = f"this run's spend cap ran out (maxUsd ${max_usd:.2f}, new spend ${new_spend:.2f})"
        else:
            why = "a model call failed" + (f" (maxUsd ${max_usd:.2f})" if max_usd is not None else "")
        message = f"Partial: {', '.join(p for p in parts if p)} not analysed because {why}."
    return {"maxUsd": max_usd, "newSpendUsd": new_spend, "calls": llm.get("calls", 0),
            "cacheHits": llm.get("cacheHits", 0), "complete": complete,
            "refused": {"photos": photos, "photoFacts": facts, "transcript": transcript, "voiceNotes": notes},
            "budget": budget(), "message": message}


def rel(path: Path | str | None) -> str | None:
    """A path relative to the repo when it is inside it (the UI shows it), else as is. A relative path is already
    repo-relative (a manifest's runDir) and is returned unchanged."""
    if path is None:
        return None
    p = Path(path)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def run_summary(filled: dict, run: dict, run_dir: Path | str | None, *, rebuilt: bool = False) -> dict[str, Any]:
    """What the UI shows about a finished run (the full FilledChecklist comes from GET /result)."""
    return {"runDir": rel(run_dir), "rebuilt": rebuilt, "mode": run.get("mode"), "maxUsd": run.get("maxUsd"),
            "startedAt": run.get("startedAt"), "durationS": (filled.get("stats") or {}).get("durationS"),
            "answeredItems": run.get("answeredItems"), "checklistItems": run.get("checklistItems"),
            "photos": run.get("photos"), "llm": run.get("llm"), "warnings": run.get("warnings", []),
            "contractErrors": run.get("contractErrors", []), "costSafety": cost_safety(run, rebuilt=rebuilt)}
